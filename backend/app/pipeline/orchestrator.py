import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import numpy as np

from app.core.constants import (
    FORMAT_EXTENSIONS,
    FORMAT_MEDIA_TYPES,
)
from app.core.exceptions import SnapNoteError
from app.pipeline.config import PipelineConfig
from app.pipeline.result import (
    OriginalImageMetadata,
    PipelineMetrics,
    PipelineResult,
    VariantArtifact,
)
from app.pipeline.timeline import PipelineTimeline, TimelineTracker
from app.processing._validation import (
    validate_grayscale_mask,
    validate_rgb_image,
)
from app.processing.compression import (
    CompressionResult,
    compress_jpeg,
    compress_png,
    compress_webp,
)
from app.processing.enhancement import enhance_image
from app.processing.geometry import rectify_board
from app.processing.io.image_encoder import encode_grayscale_png, encode_image
from app.processing.io.image_loader import decode_image
from app.processing.segmentation import segment_and_clean
from app.storage.local_storage import (
    delete_original,
    delete_processed,
    get_relative_storage_path,
    save_metadata,
    save_original,
    save_processed,
)
from app.utils.validators import validate_image_id, validate_upload_size


logger = logging.getLogger(__name__)


def _sanitize_filename(filename: str) -> str:
    cleaned = Path(filename.replace("\\", "/")).name[:255]
    return cleaned or "uploaded_image"


def _compress_enhanced_image(
    enhanced_rgb: np.ndarray,
    config: PipelineConfig
) -> tuple[CompressionResult, dict[str, Any]]:
    if config.image_format == "JPEG":
        result = compress_jpeg(enhanced_rgb, quality=config.quality)
        meta = {
            "format": "JPEG",
            "quality": result.quality,
        }
    elif config.image_format == "PNG":
        result = compress_png(
            enhanced_rgb,
            compression_level=config.png_compression_level,
        )
        meta = {
            "format": "PNG",
            "compression_level": result.compression_level,
        }
    elif config.image_format == "WEBP":
        result = compress_webp(
            enhanced_rgb,
            quality=config.quality,
            lossless=config.webp_lossless,
            method=config.webp_method,
        )
        meta = {
            "format": "WEBP",
            "quality": result.quality,
            "lossless": result.lossless,
            "method": result.method,
        }
    else:
        raise SnapNoteError("Unsupported output image format.", status_code=400)

    meta.update({
        "enhanced_raw_size_bytes": result.original_size_bytes,
        "compressed_size_bytes": result.compressed_size_bytes,
        "compression_ratio": round(result.compression_ratio, 4),
        "space_savings_percent": round(result.space_savings_percent, 2),
    })
    return result, meta


def _build_stage_metadata(timeline: PipelineTimeline) -> dict[str, dict[str, Any]]:
    stage_map: dict[str, dict[str, Any]] = {}
    for record in timeline.stages:
        entry: dict[str, Any] = {
            "sequence": record.sequence,
            "status": record.status,
            "duration_ms": record.duration_ms,
        }
        if record.error is not None:
            entry["error"] = record.error
        if record.warning is not None:
            entry["warning"] = record.warning
        if record.metadata:
            entry.update(record.metadata)
        stage_map[record.stage] = entry
    return stage_map


def _persist_failure_state(
    *,
    image_id: str,
    content: bytes,
    original_meta: OriginalImageMetadata,
    tracker: TimelineTracker,
    stage_name: str,
    exc: Exception,
    warnings: list[str],
    metadata_writer: Callable[[str, dict[str, Any]], Any],
    board_detected: bool = False,
    rectification_applied: bool = False,
    manual_correction: bool = False,
    processed_width: int = 0,
    processed_height: int = 0,
) -> None:
    """Retain original upload bytes and persist failure metadata when a stage fails."""
    error_message = exc.message if isinstance(exc, SnapNoteError) else str(exc)

    original_saved = False
    original_relative_path: str | None = None

    try:
        delete_processed(image_id)
    except OSError:
        logger.exception("Failed cleaning partial processed outputs for %s", image_id)

    try:
        original_path = save_original(image_id, original_meta.extension, content)
        original_saved = True
        original_relative_path = get_relative_storage_path(original_path)
    except Exception:
        logger.exception("Failed retaining original upload for failed image %s", image_id)

    if tracker._get_record("storage").status == "pending":
        if original_saved:
            tracker.complete_stage(
                "storage",
                warning="Processed outputs omitted due to pipeline failure.",
                metadata={"original_retained": True},
            )
        else:
            tracker.fail_stage("storage", "Unable to retain original image.")

    timeline = tracker.finalize()
    stage_metadata = _build_stage_metadata(timeline)

    variants: dict[str, Any] = {}
    if original_relative_path is not None:
        variants["original"] = VariantArtifact(
            variant="original",
            format=original_meta.format,
            media_type=FORMAT_MEDIA_TYPES[original_meta.format],
            relative_path=original_relative_path,
            size_bytes=original_meta.size_bytes,
            width=original_meta.width,
            height=original_meta.height,
            channels=original_meta.channels,
        ).to_dict()

    metrics = PipelineMetrics(
        input_size_bytes=original_meta.size_bytes,
        raw_image_size_bytes=original_meta.raw_image_size_bytes,
        enhanced_raw_size_bytes=0,
        compressed_size_bytes=0,
        compression_ratio=0.0,
        space_savings_percent=0.0,
        compression_ratio_vs_raw=0.0,
        compression_ratio_vs_input=0.0,
        space_savings_vs_raw_percent=0.0,
        space_savings_vs_input_percent=0.0,
        total_duration_ms=timeline.total_duration_ms,
        stage_durations_ms=timeline.stage_durations_ms,
        board_detected=board_detected,
        rectification_applied=rectification_applied,
        manual_correction=manual_correction,
        original_width=original_meta.width,
        original_height=original_meta.height,
        processed_width=processed_width or original_meta.width,
        processed_height=processed_height or original_meta.height,
    )

    failure_metadata: dict[str, Any] = {
        "image_id": image_id,
        "original_filename": original_meta.original_filename,
        "format": original_meta.format,
        "width": original_meta.width,
        "height": original_meta.height,
        "channels": original_meta.channels,
        "size_bytes": original_meta.size_bytes,
        "status": "failed",
        "original": original_meta.to_dict(),
        "variants": variants,
        "timeline": timeline.to_dict(),
        "metrics": metrics.to_dict(),
        "stages": stage_metadata,
        "warnings": list(warnings),
        "error": {
            "stage": stage_name,
            "message": error_message,
        },
    }

    if original_saved:
        try:
            metadata_writer(image_id, failure_metadata)
        except Exception:
            logger.exception("Failed persisting failure metadata for %s; cleaning original.", image_id)
            try:
                delete_original(image_id, original_meta.extension)
            except OSError:
                logger.exception("Failed cleaning original image %s", image_id)


def run_pipeline(
    content: bytes,
    filename: str,
    image_id: str,
    config: PipelineConfig | None = None,
    *,
    metadata_saver: Callable[[str, dict[str, Any]], Any] | None = None,
    uploaded_at: datetime | None = None,
) -> PipelineResult:
    """Execute the full deterministic SnapNote processing pipeline.

    Execution order:
    1. decode
    2. geometry (rectification with no-board fallback)
    3. enhancement
    4. segmentation (optional diagnostic mask)
    5. compression (on enhanced RGB image)
    6. storage (original + processed variants + metadata JSON)
    """
    validated_id = validate_image_id(image_id)
    active_config = config if config is not None else PipelineConfig()
    metadata_writer = metadata_saver if metadata_saver is not None else save_metadata

    validate_upload_size(content)

    tracker = TimelineTracker(uploaded_at=uploaded_at)
    warnings: list[str] = []

    # 1. Decode uploaded bytes to C-contiguous RGB uint8
    tracker.start_stage("decode")
    try:
        decoded_rgb, image_format = decode_image(content)
        decoded_rgb = validate_rgb_image(
            decoded_rgb,
            require_contiguous=True,
            check_limits=True,
        )
    except SnapNoteError as exc:
        tracker.fail_stage("decode", exc.message)
        raise
    except Exception as exc:
        tracker.fail_stage("decode", str(exc))
        raise SnapNoteError("Unable to decode image.", status_code=400) from exc

    orig_height, orig_width, orig_channels = decoded_rgb.shape
    orig_ext = FORMAT_EXTENSIONS[image_format]
    original_filename = _sanitize_filename(filename)

    original_meta = OriginalImageMetadata(
        image_id=validated_id,
        original_filename=original_filename,
        format=image_format,
        extension=orig_ext,
        width=int(orig_width),
        height=int(orig_height),
        channels=int(orig_channels),
        size_bytes=len(content),
        raw_image_size_bytes=int(decoded_rgb.nbytes),
    )

    tracker.complete_stage(
        "decode",
        metadata={
            "format": image_format,
            "width": original_meta.width,
            "height": original_meta.height,
            "channels": original_meta.channels,
            "input_size_bytes": original_meta.size_bytes,
            "raw_image_size_bytes": original_meta.raw_image_size_bytes,
        },
    )

    board_detected = False
    rectification_applied = False
    manual_correction = False
    processed_width = original_meta.width
    processed_height = original_meta.height

    # 2. Geometry / Board detection & perspective rectification
    tracker.start_stage("geometry")
    try:
        rectify_kwargs: dict[str, Any] = {}
        if active_config.strict_corners:
            rectify_kwargs["strict"] = True
        rectified_rgb, geo_meta = rectify_board(
            decoded_rgb,
            manual_corners=active_config.manual_corners,
            **rectify_kwargs,
        )
        rectified_rgb = validate_rgb_image(rectified_rgb, require_contiguous=True)
        if (
            active_config.manual_corners is not None
            and not active_config.corners_user_adjusted
        ):
            geo_meta["manual_correction"] = False
    except SnapNoteError as exc:
        tracker.fail_stage("geometry", exc.message)
        _persist_failure_state(
            image_id=validated_id,
            content=content,
            original_meta=original_meta,
            tracker=tracker,
            stage_name="geometry",
            exc=exc,
            warnings=warnings,
            metadata_writer=metadata_writer,
        )
        raise
    except Exception as exc:
        tracker.fail_stage("geometry", str(exc))
        _persist_failure_state(
            image_id=validated_id,
            content=content,
            original_meta=original_meta,
            tracker=tracker,
            stage_name="geometry",
            exc=exc,
            warnings=warnings,
            metadata_writer=metadata_writer,
        )
        raise SnapNoteError("Unexpected geometry processing failure.", status_code=500) from exc

    board_detected = bool(geo_meta.get("board_detected", False))
    rectification_applied = bool(geo_meta.get("rectification_applied", False))
    manual_correction = bool(geo_meta.get("manual_correction", False))
    processed_height, processed_width = rectified_rgb.shape[:2]
    geo_warning = geo_meta.get("warning")
    if geo_warning:
        warnings.append(str(geo_warning))
    tracker.complete_stage("geometry", warning=geo_warning, metadata=geo_meta)

    # 3. Image enhancement
    tracker.start_stage("enhancement")
    try:
        enhanced_rgb, enh_meta = enhance_image(rectified_rgb)
        enhanced_rgb = validate_rgb_image(enhanced_rgb, require_contiguous=True)
    except SnapNoteError as exc:
        tracker.fail_stage("enhancement", exc.message)
        _persist_failure_state(
            image_id=validated_id,
            content=content,
            original_meta=original_meta,
            tracker=tracker,
            stage_name="enhancement",
            exc=exc,
            warnings=warnings,
            metadata_writer=metadata_writer,
            board_detected=board_detected,
            rectification_applied=rectification_applied,
            manual_correction=manual_correction,
            processed_width=int(processed_width),
            processed_height=int(processed_height),
        )
        raise
    except Exception as exc:
        tracker.fail_stage("enhancement", str(exc))
        _persist_failure_state(
            image_id=validated_id,
            content=content,
            original_meta=original_meta,
            tracker=tracker,
            stage_name="enhancement",
            exc=exc,
            warnings=warnings,
            metadata_writer=metadata_writer,
            board_detected=board_detected,
            rectification_applied=rectification_applied,
            manual_correction=manual_correction,
            processed_width=int(processed_width),
            processed_height=int(processed_height),
        )
        raise SnapNoteError("Image enhancement failed.", status_code=500) from exc

    enh_warning = enh_meta.get("warning")
    if enh_warning:
        warnings.append(str(enh_warning))
    tracker.complete_stage("enhancement", warning=enh_warning, metadata=enh_meta)

    # 4. Optional segmentation & morphology diagnostics
    segmented_mask: np.ndarray | None = None
    if not active_config.enable_segmentation:
        tracker.skip_stage(
            "segmentation",
            warning="Segmentation disabled by configuration.",
            metadata={"enabled": False},
        )
    else:
        tracker.start_stage("segmentation")
        try:
            segmented_mask, seg_meta = segment_and_clean(
                enhanced_rgb,
                method=active_config.segmentation_method,
            )
            segmented_mask = validate_grayscale_mask(
                segmented_mask,
                require_contiguous=True,
            )
            tracker.complete_stage(
                "segmentation",
                metadata={"enabled": True, **seg_meta},
            )
        except Exception as exc:
            segmented_mask = None
            seg_warning = f"Segmentation failed and was skipped: {exc}"
            warnings.append(seg_warning)
            tracker.fail_stage(
                "segmentation",
                str(exc),
                warning=seg_warning,
                metadata={"enabled": True},
            )
            logger.warning("Segmentation failed for %s: %s", validated_id, exc)

    # 5. Compression of the enhanced RGB image
    tracker.start_stage("compression")
    try:
        compression_result, comp_meta = _compress_enhanced_image(
            enhanced_rgb,
            active_config,
        )
    except SnapNoteError as exc:
        tracker.fail_stage("compression", exc.message)
        _persist_failure_state(
            image_id=validated_id,
            content=content,
            original_meta=original_meta,
            tracker=tracker,
            stage_name="compression",
            exc=exc,
            warnings=warnings,
            metadata_writer=metadata_writer,
            board_detected=board_detected,
            rectification_applied=rectification_applied,
            manual_correction=manual_correction,
            processed_width=int(processed_width),
            processed_height=int(processed_height),
        )
        raise
    except Exception as exc:
        tracker.fail_stage("compression", str(exc))
        _persist_failure_state(
            image_id=validated_id,
            content=content,
            original_meta=original_meta,
            tracker=tracker,
            stage_name="compression",
            exc=exc,
            warnings=warnings,
            metadata_writer=metadata_writer,
            board_detected=board_detected,
            rectification_applied=rectification_applied,
            manual_correction=manual_correction,
            processed_width=int(processed_width),
            processed_height=int(processed_height),
        )
        raise SnapNoteError("Image compression failed.", status_code=500) from exc

    tracker.complete_stage("compression", metadata=comp_meta)

    # 6. Storage of generated variants and metadata
    tracker.start_stage("storage")

    original_saved = False
    try:
        rectified_png_bytes = encode_image(
            rectified_rgb,
            image_format="PNG",
            compression_level=active_config.png_compression_level,
        )
        enhanced_png_bytes = encode_image(
            enhanced_rgb,
            image_format="PNG",
            compression_level=active_config.png_compression_level,
        )
        segmented_png_bytes: bytes | None = None
        if segmented_mask is not None:
            segmented_png_bytes = encode_grayscale_png(
                segmented_mask,
                compression_level=active_config.png_compression_level,
            )

        original_path = save_original(validated_id, orig_ext, content)
        original_saved = True

        comp_ext = FORMAT_EXTENSIONS[compression_result.image_format]
        rectified_path = save_processed(validated_id, "rectified", rectified_png_bytes)
        enhanced_path = save_processed(validated_id, "enhanced", enhanced_png_bytes)
        segmented_path: Path | None = None
        if segmented_png_bytes is not None:
            segmented_path = save_processed(
                validated_id,
                "segmented",
                segmented_png_bytes,
            )
        compressed_path = save_processed(
            validated_id,
            "compressed",
            compression_result.content,
            extension=comp_ext,
        )

        variants: dict[str, VariantArtifact] = {
            "original": VariantArtifact(
                variant="original",
                format=image_format,
                media_type=FORMAT_MEDIA_TYPES[image_format],
                relative_path=get_relative_storage_path(original_path),
                size_bytes=len(content),
                width=original_meta.width,
                height=original_meta.height,
                channels=original_meta.channels,
            ),
            "rectified": VariantArtifact(
                variant="rectified",
                format="PNG",
                media_type=FORMAT_MEDIA_TYPES["PNG"],
                relative_path=get_relative_storage_path(rectified_path),
                size_bytes=len(rectified_png_bytes),
                width=int(rectified_rgb.shape[1]),
                height=int(rectified_rgb.shape[0]),
                channels=int(rectified_rgb.shape[2]),
            ),
            "enhanced": VariantArtifact(
                variant="enhanced",
                format="PNG",
                media_type=FORMAT_MEDIA_TYPES["PNG"],
                relative_path=get_relative_storage_path(enhanced_path),
                size_bytes=len(enhanced_png_bytes),
                width=int(enhanced_rgb.shape[1]),
                height=int(enhanced_rgb.shape[0]),
                channels=int(enhanced_rgb.shape[2]),
            ),
            "compressed": VariantArtifact(
                variant="compressed",
                format=compression_result.image_format,
                media_type=FORMAT_MEDIA_TYPES[compression_result.image_format],
                relative_path=get_relative_storage_path(compressed_path),
                size_bytes=compression_result.compressed_size_bytes,
                width=int(enhanced_rgb.shape[1]),
                height=int(enhanced_rgb.shape[0]),
                channels=int(enhanced_rgb.shape[2]),
            ),
        }

        if segmented_path is not None and segmented_mask is not None and segmented_png_bytes is not None:
            variants["segmented"] = VariantArtifact(
                variant="segmented",
                format="PNG",
                media_type=FORMAT_MEDIA_TYPES["PNG"],
                relative_path=get_relative_storage_path(segmented_path),
                size_bytes=len(segmented_png_bytes),
                width=int(segmented_mask.shape[1]),
                height=int(segmented_mask.shape[0]),
                channels=1,
            )

        tracker.complete_stage(
            "storage",
            metadata={
                "stored_variants": list(variants.keys()),
                "relative_paths": {
                    key: artifact.relative_path
                    for key, artifact in variants.items()
                },
            },
        )
    except Exception as exc:
        tracker.fail_stage("storage", str(exc))
        try:
            delete_processed(validated_id)
        except OSError:
            logger.exception("Failed cleaning partial processed outputs for %s", validated_id)

        if original_saved:
            _persist_failure_state(
                image_id=validated_id,
                content=content,
                original_meta=original_meta,
                tracker=tracker,
                stage_name="storage",
                exc=exc,
                warnings=warnings,
                metadata_writer=metadata_writer,
                board_detected=board_detected,
                rectification_applied=rectification_applied,
                manual_correction=manual_correction,
                processed_width=int(processed_width),
                processed_height=int(processed_height),
            )
        raise SnapNoteError("Unable to store processed image variants.", status_code=500) from exc

    timeline = tracker.finalize()
    stage_metadata = _build_stage_metadata(timeline)

    input_size_bytes = len(content)
    raw_image_size_bytes = int(decoded_rgb.nbytes)
    enhanced_raw_size_bytes = int(enhanced_rgb.nbytes)
    compressed_size_bytes = compression_result.compressed_size_bytes

    ratio_vs_raw = (
        round(enhanced_raw_size_bytes / compressed_size_bytes, 4)
        if compressed_size_bytes > 0
        else 0.0
    )
    ratio_vs_input = (
        round(input_size_bytes / compressed_size_bytes, 4)
        if compressed_size_bytes > 0
        else 0.0
    )
    savings_vs_raw = (
        round((1.0 - compressed_size_bytes / enhanced_raw_size_bytes) * 100.0, 2)
        if enhanced_raw_size_bytes > 0
        else 0.0
    )
    savings_vs_input = (
        round((1.0 - compressed_size_bytes / input_size_bytes) * 100.0, 2)
        if input_size_bytes > 0
        else 0.0
    )

    metrics = PipelineMetrics(
        input_size_bytes=input_size_bytes,
        raw_image_size_bytes=raw_image_size_bytes,
        enhanced_raw_size_bytes=enhanced_raw_size_bytes,
        compressed_size_bytes=compressed_size_bytes,
        compression_ratio=ratio_vs_raw,
        space_savings_percent=savings_vs_raw,
        compression_ratio_vs_raw=ratio_vs_raw,
        compression_ratio_vs_input=ratio_vs_input,
        space_savings_vs_raw_percent=savings_vs_raw,
        space_savings_vs_input_percent=savings_vs_input,
        total_duration_ms=timeline.total_duration_ms,
        stage_durations_ms=timeline.stage_durations_ms,
        board_detected=board_detected,
        rectification_applied=rectification_applied,
        manual_correction=manual_correction,
        original_width=original_meta.width,
        original_height=original_meta.height,
        processed_width=int(enhanced_rgb.shape[1]),
        processed_height=int(enhanced_rgb.shape[0]),
    )

    result = PipelineResult(
        image_id=validated_id,
        status="completed",
        original=original_meta,
        variants=variants,
        timeline=timeline,
        stage_metadata=stage_metadata,
        metrics=metrics,
        warnings=warnings,
        rectified_image=rectified_rgb,
        enhanced_image=enhanced_rgb,
        segmented_image=segmented_mask,
        compressed_bytes=compression_result.content,
        compressed_format=compression_result.image_format,
    )

    try:
        metadata_writer(validated_id, result.to_metadata_dict())
    except Exception as exc:
        logger.exception("Failed saving metadata JSON for %s; cleaning up.", validated_id)
        try:
            delete_processed(validated_id)
        except OSError:
            logger.exception("Failed cleaning processed outputs for %s", validated_id)
        try:
            delete_original(validated_id, orig_ext)
        except OSError:
            logger.exception("Failed cleaning original image %s", validated_id)
        raise SnapNoteError("Unable to store uploaded image.", status_code=500) from exc

    return result
