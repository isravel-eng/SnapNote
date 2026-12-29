"""Collection lifecycle service: create/get/delete, finalize, process, views, recovery.

Handlers stay thin; image review operations live in collection_review_service and
the background work in batch_runner (which this module only submits work to).
"""

import copy
import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.exceptions import SnapNoteError
from app.processing.geometry.rectify import CORNER_ORDER_NAMES
from app.schemas.collections import (
    CreateCollectionRequest,
    FinalizeRequest,
    ProcessRequest,
)
from app.services import collection_state as state
from app.services.batch_runner import get_runner
from app.services.processing_service import build_output_urls, build_pipeline_config
from app.storage.collection_storage import (
    active_exports,
    collection_lock,
    create_manifest,
    delete_collection_dir,
    delete_thumbnails,
    list_collection_ids,
    list_review_records,
    new_manifest,
    now_iso,
    read_manifest,
    read_review_record,
    write_manifest,
    write_review_record,
)
from app.storage.local_storage import (
    delete_metadata,
    delete_original,
    delete_processed,
    get_metadata,
    get_variant_path,
)
from app.utils.validators import validate_collection_id, validate_image_id


logger = logging.getLogger(__name__)


# ------------------------------------------------------------------ lookups


def collection_base_url(collection_id: str) -> str:
    return f"{settings.API_V1_PREFIX}/collections/{collection_id}"


def check_image_id(image_id: str) -> str:
    try:
        return validate_image_id(image_id)
    except SnapNoteError as exc:
        raise SnapNoteError(exc.message, status_code=400, code="INVALID_IMAGE_ID") from exc


def require_collection(collection_id: str) -> dict[str, Any]:
    validate_collection_id(collection_id)
    manifest = read_manifest(collection_id)
    if manifest is None or manifest.get("deleting"):
        raise SnapNoteError(
            "Collection not found.",
            status_code=404,
            code="COLLECTION_NOT_FOUND",
        )
    return manifest


def require_record(collection_id: str, image_id: str) -> dict[str, Any]:
    check_image_id(image_id)
    record = read_review_record(collection_id, image_id)
    if record is None:
        raise SnapNoteError(
            "Image not found in this collection.",
            status_code=404,
            code="IMAGE_NOT_FOUND",
        )
    return record


def conflict(message: str, code: str, details: dict[str, Any] | None = None) -> SnapNoteError:
    return SnapNoteError(message, status_code=409, code=code, details=details)


def check_revision(expected: int | None, current: int) -> None:
    if expected is not None and expected != current:
        raise conflict(
            "The collection changed since it was loaded.",
            "REVISION_CONFLICT",
            {"current_revision": current, "expected_revision": expected},
        )


# -------------------------------------------------------------------- views


def _read_metadata(image_id: str) -> dict[str, Any] | None:
    try:
        return get_metadata(image_id)
    except Exception:
        logger.warning("Unreadable metadata for image %s", image_id)
        return None


def effective_records(
    records: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Copy records and downgrade 'completed' images whose artifacts vanished.

    Returns (records, metadata_by_image_id). Never raises for a missing artifact.
    """
    effective: list[dict[str, Any]] = []
    metadata_map: dict[str, dict[str, Any]] = {}
    for original in records:
        record = copy.deepcopy(original)
        image_id = record["image_id"]
        if (
            record.get("review_status") == "approved"
            and record.get("processing_status") == "completed"
        ):
            metadata = _read_metadata(image_id)
            if metadata is None or metadata.get("status") != "completed":
                record["processing_status"] = "failed"
                record.setdefault("processing", {})["error"] = {
                    "stage": "storage",
                    "message": "Processed artifacts are missing.",
                    "code": "ARTIFACTS_MISSING",
                }
            else:
                metadata_map[image_id] = metadata
        effective.append(record)
    return effective, metadata_map


def snapshot(collection_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    with collection_lock(collection_id):
        manifest = require_collection(collection_id)
        records = list_review_records(collection_id)
        if manifest.get("status") == "created" and records:
            manifest = dict(manifest)
            manifest["status"] = "reviewing"
        return manifest, records


def _review_block(collection_id: str, record: dict[str, Any]) -> dict[str, Any]:
    analysis = record["analysis"]
    detection = analysis["detection"]
    base = f"{collection_base_url(collection_id)}/images/{record['image_id']}"
    return {
        "coordinate_space": "decoded_pixels",
        "corner_order": list(CORNER_ORDER_NAMES),
        "decoded": analysis["decoded"],
        "review_image": {
            "url": f"{base}/review-image",
            "width": analysis["review_image"]["width"],
            "height": analysis["review_image"]["height"],
            "scale": analysis["review_image"]["scale"],
        },
        "detection": {
            "status": detection["status"],
            "score": detection["score"],
            "area_ratio": detection["area_ratio"],
            "confidence": detection["confidence"],
            "method": detection["method"],
            "detector_version": detection["detector_version"],
            "warning": detection["warning"],
        },
        "detected_corners": detection["detected_corners"],
        "suggested_corners": detection["suggested_corners"],
        "suggested_corners_source": detection["suggested_corners_source"],
        "requires_manual_adjustment": detection["requires_manual_adjustment"],
        "approved_corners": record.get("approved_corners"),
        "corners_source": record.get("corners_source"),
        "corners_user_adjusted": bool(record.get("corners_user_adjusted", False)),
        "reviewed_at": record.get("reviewed_at"),
        "preview_url": f"{base}/preview",
    }


def build_image_view(
    collection_id: str,
    record: dict[str, Any],
    position: int | None,
    metadata: dict[str, Any] | None,
    *,
    full: bool = False,
) -> dict[str, Any]:
    image_id = record["image_id"]
    rejected = record.get("review_status") == "rejected"
    base = f"{collection_base_url(collection_id)}/images/{image_id}"
    completed = (
        record.get("review_status") == "approved"
        and record.get("processing_status") == "completed"
        and metadata is not None
    )

    variants: list[str] = []
    outputs: dict[str, str | None] = {
        "original": None,
        "rectified": None,
        "enhanced": None,
        "segmented": None,
        "compressed": None,
    }
    if not rejected:
        variants.append("original")
        outputs["original"] = f"{base}/original"
    if completed and metadata is not None:
        variant_meta = metadata.get("variants") or {}
        legacy_urls = build_output_urls(image_id, variant_meta).model_dump()
        for variant in ("rectified", "enhanced", "segmented", "compressed"):
            if variant in variant_meta:
                variants.append(variant)
                outputs[variant] = legacy_urls[variant]

    processing = record.get("processing") or {}
    error = processing.get("error") if record.get("processing_status") == "failed" else None

    warnings: list[str] = []
    if not rejected:
        detection_warning = ((record.get("analysis") or {}).get("detection") or {}).get("warning")
        if detection_warning:
            warnings.append(str(detection_warning))
    if completed and metadata:
        for item in metadata.get("warnings") or []:
            text = str(item)
            if text not in warnings:
                warnings.append(text)

    return {
        "image_id": image_id,
        "upload_index": record["upload_index"],
        "display_position": position,
        "client_upload_id": record.get("client_upload_id"),
        "original_filename": record["original_filename"],
        "review_status": record["review_status"],
        "processing_status": record["processing_status"],
        "review_revision": record.get("review_revision", 1),
        "manual_corners_used": bool(record.get("corners_user_adjusted", False)),
        "original": record.get("original"),
        "review": None if rejected else _review_block(collection_id, record),
        "variants": variants,
        "outputs": outputs,
        "thumbnail_url": None if rejected else f"{base}/thumbnail",
        "metrics": metadata.get("metrics") if completed and metadata else None,
        "warnings": warnings,
        "error": error,
        "timeline": metadata.get("timeline") if full and completed and metadata else None,
        "stages": metadata.get("stages") if full and completed and metadata else None,
    }


def select_exportable(
    records: list[dict[str, Any]]
) -> tuple[list[tuple[dict[str, Any], Path]], list[dict[str, Any]]]:
    """Split approved images into exportable (with compressed file) and excluded."""
    exportable: list[tuple[dict[str, Any], Path]] = []
    excluded: list[dict[str, Any]] = []
    for record in records:
        if record.get("review_status") != "approved":
            continue
        status = record.get("processing_status")
        reason: str | None = None
        if status == "completed":
            path = get_variant_path(record["image_id"], "compressed")
            if path is None:
                reason = "compressed_missing"
            else:
                exportable.append((record, path))
        elif status == "failed":
            reason = "processing_failed"
        else:
            reason = "not_processed"
        if reason is not None:
            excluded.append({
                "image_id": record["image_id"],
                "upload_index": record["upload_index"],
                "original_filename": record["original_filename"],
                "reason": reason,
            })
    return exportable, excluded


def _export_info(
    collection_id: str,
    manifest: dict[str, Any],
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    if manifest["status"] not in ("completed", "partially_completed"):
        return {
            "pptx_available": False,
            "pptx_url": None,
            "slide_count": 0,
            "partial": False,
            "excluded": [],
        }
    exportable, excluded = select_exportable(records)
    available = len(exportable) > 0
    return {
        "pptx_available": available,
        "pptx_url": f"{collection_base_url(collection_id)}/download/pptx" if available else None,
        "slide_count": len(exportable),
        "partial": bool(excluded),
        "excluded": excluded,
    }


def summary_parts(records: list[dict[str, Any]]) -> dict[str, Any]:
    """counts + review_progress for embedding into mutation responses."""
    counts = state.compute_counts(records)
    return {"counts": counts, "review_progress": state.review_progress(counts)}


def get_collection_view(collection_id: str, view: str = "summary") -> dict[str, Any]:
    manifest, raw_records = snapshot(collection_id)
    records, metadata_map = effective_records(raw_records)
    counts = state.compute_counts(records)
    positions = state.display_positions(records)
    full = view == "full"

    return {
        "success": True,
        "collection_id": collection_id,
        "name": manifest.get("name"),
        "status": manifest["status"],
        "revision": manifest["revision"],
        "created_at": manifest["created_at"],
        "updated_at": manifest["updated_at"],
        "finalized_at": manifest.get("finalized_at"),
        "processing_started_at": manifest.get("processing_started_at"),
        "processing_completed_at": manifest.get("processing_completed_at"),
        "options": manifest["options"],
        "counts": counts,
        "review_progress": state.review_progress(counts),
        "processing_progress": state.processing_progress(counts),
        "export": _export_info(collection_id, manifest, records),
        "images": [
            build_image_view(
                collection_id,
                record,
                positions[record["image_id"]],
                metadata_map.get(record["image_id"]),
                full=full,
            )
            for record in records
        ],
    }


def get_progress(collection_id: str) -> dict[str, Any]:
    manifest, raw_records = snapshot(collection_id)
    records, _ = effective_records(raw_records)
    counts = state.compute_counts(records)
    return {
        "success": True,
        "collection_id": collection_id,
        "status": manifest["status"],
        "revision": manifest["revision"],
        "review_progress": state.review_progress(counts),
        "processing_progress": state.processing_progress(counts),
        "counts": counts,
        "images": [
            {
                "image_id": record["image_id"],
                "upload_index": record["upload_index"],
                "review_status": record["review_status"],
                "processing_status": record["processing_status"],
                "error": (
                    (record.get("processing") or {}).get("error")
                    if record["processing_status"] == "failed"
                    else None
                ),
            }
            for record in records
        ],
    }


def get_image_detail(collection_id: str, image_id: str) -> dict[str, Any]:
    manifest, raw_records = snapshot(collection_id)
    check_image_id(image_id)
    if not any(record["image_id"] == image_id for record in raw_records):
        raise SnapNoteError(
            "Image not found in this collection.",
            status_code=404,
            code="IMAGE_NOT_FOUND",
        )
    records, metadata_map = effective_records(raw_records)
    positions = state.display_positions(records)
    record = next(item for item in records if item["image_id"] == image_id)
    return {
        "success": True,
        "image": build_image_view(
            collection_id,
            record,
            positions[image_id],
            metadata_map.get(image_id),
            full=True,
        ),
    }


# ----------------------------------------------------------------- lifecycle


def create_collection(request: CreateCollectionRequest | None) -> dict[str, Any]:
    options_in = request.options if request and request.options else None
    try:
        config = build_pipeline_config(
            enable_segmentation=options_in.enable_segmentation if options_in else None,
            output_format=options_in.output_format if options_in else None,
            compression_quality=options_in.compression_quality if options_in else None,
        )
    except SnapNoteError as exc:
        raise SnapNoteError(exc.message, status_code=400, code="INVALID_OPTIONS") from exc

    options = {
        "enable_segmentation": config.enable_segmentation,
        "output_format": config.image_format,
        "compression_quality": config.quality,
    }

    try:
        cleanup_expired_collections()
    except Exception:
        logger.exception("Expired collection cleanup failed")

    collection_id = uuid.uuid4().hex
    create_manifest(new_manifest(collection_id, request.name if request else None, options))
    logger.info("Collection created: %s", collection_id)
    return get_collection_view(collection_id)


def finalize_collection(collection_id: str, request: FinalizeRequest) -> dict[str, Any]:
    replay = False
    with collection_lock(collection_id):
        manifest = require_collection(collection_id)
        if manifest["status"] in state.POST_REVIEW_STATUSES:
            replay = True
        else:
            records = list_review_records(collection_id)
            if manifest["status"] == "created" or not records:
                raise conflict(
                    "Collection has no images to finalize.",
                    "COLLECTION_NOT_REVIEWABLE",
                )
            check_revision(request.expected_revision, manifest["revision"])
            undecided = [r["image_id"] for r in records if r["review_status"] == "in_review"]
            if undecided:
                raise conflict(
                    "Some images have not been approved or deleted.",
                    "UNREVIEWED_IMAGES",
                    {"image_ids": undecided},
                )
            if not any(r["review_status"] == "approved" for r in records):
                raise conflict("No approved images to process.", "NO_APPROVED_IMAGES")
            manifest["status"] = "ready_for_processing"
            manifest["finalized_at"] = now_iso()
            write_manifest(collection_id, manifest)

    view = get_collection_view(collection_id)
    view["idempotent_replay"] = replay
    return view


def _processing_payload(collection_id: str) -> dict[str, Any]:
    manifest, raw_records = snapshot(collection_id)
    records, _ = effective_records(raw_records)
    counts = state.compute_counts(records)
    return {
        "success": True,
        "collection_id": collection_id,
        "status": manifest["status"],
        "revision": manifest["revision"],
        "processing_progress": state.processing_progress(counts),
        "counts": counts,
        "progress_url": f"{collection_base_url(collection_id)}/progress",
    }


def _requeue(collection_id: str, record: dict[str, Any], *, first_attempt: bool) -> None:
    processing = record.get("processing") or {}
    attempt = 1 if first_attempt else int(processing.get("attempt", 1)) + 1
    record["processing_status"] = "queued"
    record["processing"] = {
        "attempt": attempt,
        "queued_at": now_iso(),
        "started_at": None,
        "completed_at": None,
        "error": None,
        "recovered": False,
    }
    write_review_record(collection_id, record)
    delete_thumbnails(collection_id, record["image_id"])


def start_processing(collection_id: str, request: ProcessRequest) -> tuple[dict[str, Any], int]:
    """Queue approved images. Returns (payload, http_status). Never starts a second run."""
    http_status = 202
    submit = False

    with collection_lock(collection_id):
        manifest = require_collection(collection_id)
        status = manifest["status"]
        records = list_review_records(collection_id)

        if status in state.REVIEWABLE_STATUSES:
            raise conflict("Collection has not been finalized.", "COLLECTION_NOT_FINALIZED")

        if status == "processing":
            pass  # idempotent replay: nothing is started twice
        elif status == "ready_for_processing":
            if request.retry_failed:
                raise conflict("There are no failed images to retry.", "NOTHING_TO_RETRY")
            check_revision(request.expected_revision, manifest["revision"])
            approved = [r for r in records if r["review_status"] == "approved"]
            if not approved:
                raise conflict("No approved images to process.", "NO_APPROVED_IMAGES")
            for record in approved:
                _requeue(collection_id, record, first_attempt=True)
            manifest["status"] = "processing"
            manifest["processing_started_at"] = now_iso()
            manifest["processing_completed_at"] = None
            write_manifest(collection_id, manifest)
            submit = True
        else:  # completed, partially_completed, failed
            if not request.retry_failed:
                http_status = 200
            else:
                failed = [
                    r for r in records
                    if r["review_status"] == "approved" and r["processing_status"] == "failed"
                ]
                if not failed:
                    raise conflict("There are no failed images to retry.", "NOTHING_TO_RETRY")
                check_revision(request.expected_revision, manifest["revision"])
                for record in failed:
                    _requeue(collection_id, record, first_attempt=False)
                manifest["status"] = "processing"
                manifest["processing_completed_at"] = None
                write_manifest(collection_id, manifest)
                submit = True

    if submit:
        get_runner().submit_collection(collection_id)

    return _processing_payload(collection_id), http_status


# ----------------------------------------------------------- delete / cleanup


def _purge_collection(collection_id: str, manifest: dict[str, Any]) -> int:
    """Delete every artifact of a collection. Caller holds the lock. Returns image count."""
    manifest["deleting"] = True
    write_manifest(collection_id, manifest)

    deleted_images = 0
    try:
        for record in list_review_records(collection_id):
            if record.get("review_status") != "rejected":
                deleted_images += 1
            extension = (record.get("original") or {}).get("extension")
            if extension:
                delete_original(record["image_id"], extension)
            delete_processed(record["image_id"])
            delete_metadata(record["image_id"])
        delete_collection_dir(collection_id)
    except OSError as exc:
        logger.exception("Failed deleting collection %s", collection_id)
        raise SnapNoteError(
            "Unable to delete collection.",
            status_code=500,
            code="COLLECTION_DELETE_FAILED",
        ) from exc
    return deleted_images


def delete_collection(collection_id: str) -> dict[str, Any]:
    with collection_lock(collection_id):
        manifest = require_collection(collection_id)
        if manifest["status"] == "processing":
            raise conflict("Collection is being processed.", "COLLECTION_PROCESSING")
        if active_exports(collection_id) > 0:
            raise conflict("Collection is busy.", "COLLECTION_BUSY")
        deleted_images = _purge_collection(collection_id, manifest)

    logger.info("Collection deleted: %s", collection_id)
    return {
        "success": True,
        "status": "deleted",
        "collection_id": collection_id,
        "deleted_images": deleted_images,
        "message": "Collection and all associated files deleted.",
    }


def cleanup_expired_collections(now: datetime | None = None) -> list[str]:
    """Delete collections idle longer than COLLECTION_IDLE_TTL_HOURS (never while processing)."""
    current = now or datetime.now(timezone.utc)
    ttl = timedelta(hours=int(settings.COLLECTION_IDLE_TTL_HOURS))
    removed: list[str] = []

    for collection_id in list_collection_ids():
        try:
            with collection_lock(collection_id):
                manifest = read_manifest(collection_id)
                if manifest is None or manifest.get("status") == "processing":
                    continue
                if active_exports(collection_id) > 0:
                    continue
                updated_at = datetime.fromisoformat(manifest["updated_at"])
                if current - updated_at > ttl:
                    _purge_collection(collection_id, manifest)
                    removed.append(collection_id)
        except Exception:
            logger.exception("Skipping cleanup of collection %s", collection_id)
    return removed


def run_startup_recovery() -> None:
    """Finish interrupted deletes, expire idle collections and resume unfinished batches."""
    for collection_id in list_collection_ids():
        try:
            with collection_lock(collection_id):
                manifest = read_manifest(collection_id)
                if manifest is not None and manifest.get("deleting"):
                    _purge_collection(collection_id, manifest)
        except Exception:
            logger.exception("Could not finish deleting collection %s", collection_id)

    try:
        cleanup_expired_collections()
    except Exception:
        logger.exception("Expired collection cleanup failed")

    get_runner().recover()
