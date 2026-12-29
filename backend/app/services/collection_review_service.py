"""Image review service: uploads, review assets, preview, approval and rejection.

Approval stores corners and review metadata only. No perspective transform,
enhancement, segmentation or compression runs here; the single final
rectification happens later inside the batch pipeline.
"""

import logging
import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from app.core.config import settings
from app.core.constants import FORMAT_MEDIA_TYPES
from app.core.exceptions import SnapNoteError
from app.pipeline.review import ANALYSIS_REVISION, analyze_image, render_rectified_preview
from app.processing.geometry.rectify import validate_corner_quad
from app.schemas.collections import ApprovalRequest, PreviewRequest
from app.services import collection_state as state
from app.services.collection_service import (
    build_image_view,
    check_image_id,
    conflict,
    effective_records,
    require_collection,
    require_record,
    snapshot,
    summary_parts,
)
from app.storage.collection_storage import (
    collection_lock,
    delete_review_image,
    delete_thumbnails,
    get_review_image_file,
    get_thumbnail_file,
    list_review_records,
    now_iso,
    save_review_image,
    save_thumbnail,
    write_manifest,
    write_review_record,
)
from app.storage.local_storage import (
    delete_original,
    get_original_path,
    get_variant_path,
    save_original,
)
from app.utils.validators import validate_collection_id


logger = logging.getLogger(__name__)

THUMBNAIL_JPEG_QUALITY = 80
CORNER_MATCH_TOLERANCE_PX = 1.0

_DEFAULT_UPLOAD_ERROR_CODES = {
    400: "INVALID_IMAGE",
    404: "NOT_FOUND",
    413: "PAYLOAD_TOO_LARGE",
    415: "UNSUPPORTED_FORMAT",
}


# ------------------------------------------------------------------ helpers


def _upload_error(exc: SnapNoteError) -> dict[str, Any]:
    return {
        "code": exc.code or _DEFAULT_UPLOAD_ERROR_CODES.get(exc.status_code, "UPLOAD_FAILED"),
        "message": exc.message,
        "status_code": exc.status_code,
    }


def _require_reviewable(manifest: dict[str, Any]) -> None:
    if manifest["status"] not in state.REVIEWABLE_STATUSES:
        raise conflict(
            "Collection is not accepting changes.",
            "COLLECTION_NOT_REVIEWABLE",
            {"status": manifest["status"]},
        )


def _max_difference(first: list[list[float]], second: list[list[float]]) -> float:
    return max(
        max(abs(a[0] - b[0]), abs(a[1] - b[1])) for a, b in zip(first, second)
    )


def _full_frame(width: int, height: int) -> list[list[float]]:
    return [[0.0, 0.0], [float(width), 0.0], [float(width), float(height)], [0.0, float(height)]]


def _image_views(collection_id: str, image_ids: list[str]) -> dict[str, dict[str, Any]]:
    _, raw_records = snapshot(collection_id)
    records, metadata_map = effective_records(raw_records)
    positions = state.display_positions(records)
    wanted = set(image_ids)
    return {
        record["image_id"]: build_image_view(
            collection_id,
            record,
            positions[record["image_id"]],
            metadata_map.get(record["image_id"]),
        )
        for record in records
        if record["image_id"] in wanted
    }


def _find_duplicate(manifest: dict[str, Any], client_id: str | None, collection_id: str) -> str | None:
    if not client_id:
        return None
    image_id = manifest.get("client_upload_index", {}).get(client_id)
    if image_id is None:
        return None
    return image_id


# ------------------------------------------------------------------ uploads


def _register_one(
    collection_id: str,
    filename: str,
    content: bytes,
    client_id: str | None,
) -> tuple[str, str]:
    """Register one file. Returns (status, image_id) with status accepted|duplicate."""
    with collection_lock(collection_id):
        manifest = require_collection(collection_id)
        _require_reviewable(manifest)
        existing = _find_duplicate(manifest, client_id, collection_id)
        if existing is not None:
            return "duplicate", existing
        active = [
            r for r in list_review_records(collection_id)
            if r["review_status"] != "rejected"
        ]
        if len(active) >= int(settings.COLLECTION_MAX_IMAGES):
            raise conflict(
                "Collection already contains the maximum number of images.",
                "COLLECTION_FULL",
                {"max_images": int(settings.COLLECTION_MAX_IMAGES)},
            )

    image_id = uuid.uuid4().hex
    analysis = analyze_image(content, filename, image_id)  # CPU work outside the lock

    with collection_lock(collection_id):
        manifest = require_collection(collection_id)
        _require_reviewable(manifest)
        existing = _find_duplicate(manifest, client_id, collection_id)
        if existing is not None:
            return "duplicate", existing

        records = list_review_records(collection_id)
        active = [r for r in records if r["review_status"] != "rejected"]
        if len(active) >= int(settings.COLLECTION_MAX_IMAGES):
            raise conflict(
                "Collection already contains the maximum number of images.",
                "COLLECTION_FULL",
                {"max_images": int(settings.COLLECTION_MAX_IMAGES)},
            )
        used_bytes = sum(int((r.get("original") or {}).get("size_bytes", 0)) for r in active)
        if used_bytes + len(content) > int(settings.COLLECTION_MAX_TOTAL_BYTES):
            raise SnapNoteError(
                "Collection size limit exceeded.",
                status_code=413,
                code="COLLECTION_SIZE_LIMIT",
                details={"max_total_bytes": int(settings.COLLECTION_MAX_TOTAL_BYTES)},
            )

        upload_index = int(manifest["next_upload_index"])
        manifest["next_upload_index"] = upload_index + 1
        write_manifest(collection_id, manifest, bump=False)

        original = analysis.original
        try:
            save_original(image_id, original.extension, content)
            save_review_image(collection_id, image_id, analysis.review_jpeg)
            record = {
                "schema_version": 1,
                "image_id": image_id,
                "collection_id": collection_id,
                "upload_index": upload_index,
                "client_upload_id": client_id,
                "original_filename": original.original_filename,
                "original": original.to_dict(),
                "uploaded_at": now_iso(),
                "review_status": "in_review",
                "processing_status": "not_started",
                "review_revision": 1,
                "analysis": {
                    "analysis_revision": ANALYSIS_REVISION,
                    "detector_version": analysis.detection.get("detector_version"),
                    "analyzed_at": analysis.analyzed_at,
                    "decoded": {"width": original.width, "height": original.height},
                    "review_image": {
                        "width": analysis.review_width,
                        "height": analysis.review_height,
                        "scale": round(analysis.scale, 6),
                        "size_bytes": len(analysis.review_jpeg),
                    },
                    "detection": analysis.detection,
                    "timings_ms": analysis.timings_ms,
                },
                "approved_corners": None,
                "corners_source": None,
                "corners_user_adjusted": False,
                "reviewed_at": None,
                "rejected_at": None,
                "processing": {
                    "attempt": 0,
                    "queued_at": None,
                    "started_at": None,
                    "completed_at": None,
                    "error": None,
                    "recovered": False,
                },
            }
            write_review_record(collection_id, record)
        except Exception as exc:
            logger.exception("Failed storing uploaded image %s", image_id)
            try:
                delete_original(image_id, original.extension)
                delete_review_image(collection_id, image_id)
            except OSError:
                logger.exception("Cleanup after failed upload failed for %s", image_id)
            raise SnapNoteError(
                "Unable to store uploaded image.",
                status_code=500,
                code="STORAGE_FAILED",
            ) from exc

        if client_id:
            manifest.setdefault("client_upload_index", {})[client_id] = image_id
        if manifest["status"] == "created":
            manifest["status"] = "reviewing"
        write_manifest(collection_id, manifest)

    return "accepted", image_id


def register_uploads(
    collection_id: str,
    files: list[tuple[str, bytes]],
    client_upload_ids: list[str | None],
) -> tuple[dict[str, Any], int]:
    """Register files sequentially so indices follow request order. Returns (payload, http_status)."""
    validate_collection_id(collection_id)
    with collection_lock(collection_id):
        _require_reviewable(require_collection(collection_id))

    results: list[dict[str, Any]] = []
    for index, ((filename, content), client_id) in enumerate(zip(files, client_upload_ids)):
        result: dict[str, Any] = {
            "index": index,
            "client_upload_id": client_id,
            "filename": filename,
            "status": "rejected",
            "image_id": None,
            "error": None,
        }
        try:
            status, image_id = _register_one(collection_id, filename, content, client_id)
            result["status"] = status
            result["image_id"] = image_id
        except SnapNoteError as exc:
            result["error"] = _upload_error(exc)
        except Exception:
            logger.exception("Unexpected error registering upload %s", filename)
            result["error"] = {
                "code": "UPLOAD_FAILED",
                "message": "Unable to process uploaded image.",
                "status_code": 500,
            }
        results.append(result)

    accepted = [r for r in results if r["status"] == "accepted"]
    duplicates = [r for r in results if r["status"] == "duplicate"]
    rejected = [r for r in results if r["status"] == "rejected"]

    if not accepted and not duplicates:
        first = rejected[0]["error"]
        public_results = [
            {
                "index": r["index"],
                "filename": r["filename"],
                "status": r["status"],
                "error": r["error"],
            }
            for r in results
        ]
        raise SnapNoteError(
            first["message"],
            status_code=first["status_code"],
            code=first["code"],
            details={"results": public_results},
        )

    views = _image_views(
        collection_id,
        [r["image_id"] for r in results if r["image_id"] is not None],
    )
    manifest, raw_records = snapshot(collection_id)
    records, _ = effective_records(raw_records)
    payload = {
        "success": True,
        "collection_id": collection_id,
        "revision": manifest["revision"],
        "results": [
            {
                "index": r["index"],
                "client_upload_id": r["client_upload_id"],
                "filename": r["filename"],
                "status": r["status"],
                "image": views.get(r["image_id"]) if r["image_id"] else None,
                "error": r["error"],
            }
            for r in results
        ],
        **summary_parts(records),
    }
    return payload, 201 if accepted else 200


# ------------------------------------------------------------------ approval


def _approval_response(
    collection_id: str,
    image_id: str,
    *,
    replay: bool,
) -> dict[str, Any]:
    manifest, raw_records = snapshot(collection_id)
    records, _ = effective_records(raw_records)
    return {
        "success": True,
        "idempotent_replay": replay,
        "collection_revision": manifest["revision"],
        "image": _image_views(collection_id, [image_id])[image_id],
        **summary_parts(records),
    }


def approve_image(collection_id: str, image_id: str, request: ApprovalRequest) -> dict[str, Any]:
    with collection_lock(collection_id):
        manifest = require_collection(collection_id)
        record = require_record(collection_id, image_id)

        if record["review_status"] == "rejected":
            raise conflict("Image was deleted.", "IMAGE_REJECTED")
        _require_reviewable(manifest)

        analysis = record["analysis"]
        width = int(analysis["decoded"]["width"])
        height = int(analysis["decoded"]["height"])
        detection = analysis["detection"]

        if request.use_detected_corners:
            if detection["status"] != "detected" or not detection.get("detected_corners"):
                raise conflict(
                    "No corners were detected for this image.",
                    "NO_DETECTED_CORNERS",
                )
            corners = [[round(float(x), 2), round(float(y), 2)] for x, y in detection["detected_corners"]]
        else:
            validated = validate_corner_quad(
                request.corners,
                width,
                height,
                coordinate_space=request.coordinate_space,
            )
            corners = [[round(float(x), 2), round(float(y), 2)] for x, y in validated]

        already_approved = (
            record["review_status"] == "approved"
            and record.get("approved_corners") == corners
        )
        if already_approved:
            return _approval_response(collection_id, image_id, replay=True)

        expected = request.expected_review_revision
        current = int(record.get("review_revision", 1))
        if expected is not None and expected != current:
            raise conflict(
                "The image changed since it was loaded.",
                "REVISION_CONFLICT",
                {"current_revision": current, "expected_revision": expected},
            )

        detected = detection.get("detected_corners")
        if detected and _max_difference(corners, detected) <= CORNER_MATCH_TOLERANCE_PX:
            source, adjusted = "auto_detected", False
        elif not detected and _max_difference(corners, _full_frame(width, height)) <= CORNER_MATCH_TOLERANCE_PX:
            source, adjusted = "full_frame_default", False
        else:
            source, adjusted = "user_adjusted", True

        record["review_status"] = "approved"
        record["approved_corners"] = corners
        record["corners_source"] = source
        record["corners_user_adjusted"] = adjusted
        record["reviewed_at"] = now_iso()
        record["review_revision"] = current + 1
        write_review_record(collection_id, record)
        write_manifest(collection_id, manifest)

        return _approval_response(collection_id, image_id, replay=False)


def reject_image(collection_id: str, image_id: str) -> dict[str, Any]:
    with collection_lock(collection_id):
        manifest = require_collection(collection_id)
        if manifest["status"] == "processing":
            raise conflict("Collection is being processed.", "COLLECTION_PROCESSING")
        _require_reviewable(manifest)
        record = require_record(collection_id, image_id)

        if record["review_status"] != "rejected":
            extension = record["original"]["extension"]
            try:
                delete_original(image_id, extension)
                delete_review_image(collection_id, image_id)
                delete_thumbnails(collection_id, image_id)
            except OSError as exc:
                logger.exception("Failed purging rejected image %s", image_id)
                raise SnapNoteError(
                    "Unable to delete image.",
                    status_code=500,
                    code="STORAGE_FAILED",
                ) from exc

            record["review_status"] = "rejected"
            record["processing_status"] = "skipped"
            record["approved_corners"] = None
            record["corners_source"] = None
            record["corners_user_adjusted"] = False
            record["rejected_at"] = now_iso()
            record["review_revision"] = int(record.get("review_revision", 1)) + 1
            write_review_record(collection_id, record)
            write_manifest(collection_id, manifest)

        manifest, raw_records = snapshot(collection_id)
        records, _ = effective_records(raw_records)
        return {
            "success": True,
            "image_id": image_id,
            "review_status": "rejected",
            "collection_revision": manifest["revision"],
            **summary_parts(records),
        }


# ------------------------------------------------------------------- preview


def render_preview(
    collection_id: str,
    image_id: str,
    request: PreviewRequest,
    max_edge: int,
) -> tuple[bytes, dict[str, str]]:
    """Stateless rectified preview; nothing is written and no state changes."""
    with collection_lock(collection_id):
        require_collection(collection_id)
        record = require_record(collection_id, image_id)
        if record["review_status"] == "rejected":
            raise SnapNoteError("Image asset not found.", status_code=404, code="ASSET_NOT_FOUND")
        review_path = get_review_image_file(collection_id, image_id)
        if review_path is None:
            raise SnapNoteError("Image asset not found.", status_code=404, code="ASSET_NOT_FOUND")
        review_bytes = review_path.read_bytes()
        decoded = record["analysis"]["decoded"]

    width, height = int(decoded["width"]), int(decoded["height"])
    corners = validate_corner_quad(
        request.corners,
        width,
        height,
        coordinate_space=request.coordinate_space,
    )
    jpeg, dims = render_rectified_preview(review_bytes, corners, (width, height), max_edge)

    corners_text = "[" + ",".join(
        f"[{round(float(x), 2)},{round(float(y), 2)}]" for x, y in corners
    ) + "]"
    headers = {
        "X-Preview-Width": str(dims["preview_width"]),
        "X-Preview-Height": str(dims["preview_height"]),
        "X-Final-Width": str(dims["final_width"]),
        "X-Final-Height": str(dims["final_height"]),
        "X-Corners-Pixels": corners_text,
        "Cache-Control": "no-store",
    }
    return jpeg, headers


# -------------------------------------------------------------------- assets


def _not_found_asset() -> SnapNoteError:
    return SnapNoteError("Image asset not found.", status_code=404, code="ASSET_NOT_FOUND")


def get_original_asset(collection_id: str, image_id: str) -> tuple[Path, str, str]:
    require_collection(collection_id)
    record = require_record(collection_id, image_id)
    if record["review_status"] == "rejected":
        raise _not_found_asset()
    original = record["original"]
    path = get_original_path(image_id, original["extension"])
    if path is None:
        raise _not_found_asset()
    return path, FORMAT_MEDIA_TYPES[original["format"]], record["original_filename"]


def get_review_image_asset(collection_id: str, image_id: str) -> tuple[Path, dict[str, str]]:
    require_collection(collection_id)
    record = require_record(collection_id, image_id)
    if record["review_status"] == "rejected":
        raise _not_found_asset()
    path = get_review_image_file(collection_id, image_id)
    if path is None:
        raise _not_found_asset()
    analysis = record["analysis"]
    headers = {
        "X-Review-Width": str(analysis["review_image"]["width"]),
        "X-Review-Height": str(analysis["review_image"]["height"]),
        "X-Decoded-Width": str(analysis["decoded"]["width"]),
        "X-Decoded-Height": str(analysis["decoded"]["height"]),
        "ETag": f'"{image_id}-{analysis.get("analysis_revision", ANALYSIS_REVISION)}"',
        "Cache-Control": "private, max-age=86400, immutable",
    }
    return path, headers


def get_thumbnail_asset(collection_id: str, image_id: str, max_edge: int) -> Path:
    require_collection(collection_id)
    record = require_record(collection_id, image_id)
    if record["review_status"] == "rejected":
        raise _not_found_asset()

    cached = get_thumbnail_file(collection_id, image_id, max_edge)
    if cached is not None:
        return cached

    source: Path | None = None
    if record["review_status"] == "approved" and record["processing_status"] == "completed":
        source = get_variant_path(image_id, "compressed")
    if source is None:
        source = get_review_image_file(collection_id, image_id)
    if source is None:
        raise _not_found_asset()

    try:
        with Image.open(source) as image:
            thumbnail = image.convert("RGB")
            thumbnail.thumbnail((max_edge, max_edge))
            buffer = BytesIO()
            thumbnail.save(buffer, format="JPEG", quality=THUMBNAIL_JPEG_QUALITY)
    except Exception as exc:
        logger.exception("Thumbnail generation failed for %s", image_id)
        raise SnapNoteError(
            "Unable to generate thumbnail.",
            status_code=500,
            code="THUMBNAIL_FAILED",
        ) from exc

    return save_thumbnail(collection_id, image_id, max_edge, buffer.getvalue())
