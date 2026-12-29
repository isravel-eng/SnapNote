import json
import logging
import uuid
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.core.config import settings
from app.core.constants import (
    ALLOWED_VARIANTS,
    EXTENSION_MEDIA_TYPES,
    FORMAT_EXTENSIONS,
    FORMAT_MEDIA_TYPES,
)
from app.core.exceptions import SnapNoteError
from app.pipeline.config import PipelineConfig
from app.pipeline.orchestrator import run_pipeline
from app.schemas.processing import (
    ImageMetadataResponse,
    ImageUploadMetadata,
    ImageUploadResponse,
    OriginalImageMetadataSchema,
    OutputUrlsSchema,
    PersistedImageMetadata,
    PipelineTimelineSchema,
    ProcessingMetricsSchema,
)
from app.storage.local_storage import (
    delete_metadata,
    delete_original,
    delete_processed,
    get_metadata,
    get_original_path,
    get_variant_path,
    save_metadata,
)
from app.utils.validators import validate_image_id


logger = logging.getLogger(__name__)


def build_output_urls(
    image_id: str,
    variants: dict[str, Any]
) -> OutputUrlsSchema:
    """Build relative API download URLs for all stored variants."""
    base = f"{settings.API_V1_PREFIX}/processing/{image_id}"
    return OutputUrlsSchema(
        original=f"{base}/original" if "original" in variants else None,
        rectified=f"{base}/rectified" if "rectified" in variants else None,
        enhanced=f"{base}/enhanced" if "enhanced" in variants else None,
        segmented=f"{base}/segmented" if "segmented" in variants else None,
        compressed=f"{base}/compressed" if "compressed" in variants else None,
    )


def build_pipeline_config(
    *,
    manual_corners: str | list[Any] | None = None,
    enable_segmentation: bool | None = None,
    output_format: str | None = None,
    compression_quality: int | None = None,
) -> PipelineConfig:
    """Parse and validate optional request options into an immutable PipelineConfig."""
    parsed_corners = None
    if manual_corners is not None and manual_corners != "":
        if isinstance(manual_corners, str):
            try:
                parsed_corners = json.loads(manual_corners)
            except json.JSONDecodeError as exc:
                raise SnapNoteError(
                    "Invalid JSON format for manual_corners.",
                    status_code=400
                ) from exc
        else:
            parsed_corners = manual_corners

    resolved_format = (
        output_format.strip().upper()
        if isinstance(output_format, str) and output_format.strip()
        else settings.DEFAULT_OUTPUT_FORMAT.upper()
    )

    resolved_quality = (
        compression_quality
        if compression_quality is not None
        else settings.DEFAULT_COMPRESSION_QUALITY
    )

    resolved_segmentation = (
        enable_segmentation
        if enable_segmentation is not None
        else settings.DEFAULT_ENABLE_SEGMENTATION
    )

    try:
        return PipelineConfig(
            image_format=resolved_format,
            quality=resolved_quality,
            enable_segmentation=resolved_segmentation,
            manual_corners=parsed_corners,
        )
    except ValidationError as exc:
        raise SnapNoteError(
            f"Invalid processing configuration: {exc.errors()[0]['msg']}",
            status_code=400
        ) from exc


def process_upload(
    content: bytes,
    filename: str,
    config: PipelineConfig | None = None,
) -> ImageUploadResponse:
    """Generate a request image_id and execute the full processing pipeline."""
    image_id = uuid.uuid4().hex
    active_config = config if config is not None else build_pipeline_config()

    result = run_pipeline(
        content=content,
        filename=filename,
        image_id=image_id,
        config=active_config,
        metadata_saver=save_metadata,
    )

    core_image = ImageUploadMetadata(
        image_id=result.image_id,
        original_filename=result.original.original_filename,
        format=result.original.format,
        width=result.original.width,
        height=result.original.height,
        channels=result.original.channels,
        size_bytes=result.original.size_bytes,
    )

    original_schema = OriginalImageMetadataSchema.model_validate(
        result.original.to_dict()
    )
    timeline_schema = PipelineTimelineSchema.model_validate(
        result.timeline.to_dict()
    )
    metrics_schema = ProcessingMetricsSchema.model_validate(
        result.metrics.to_dict()
    )
    outputs_schema = build_output_urls(result.image_id, result.variants)

    logger.info("Image uploaded and processed successfully: %s", result.image_id)

    return ImageUploadResponse(
        success=True,
        status="uploaded",
        processing_status=result.status,
        image_id=result.image_id,
        image=core_image,
        original=original_schema,
        outputs=outputs_schema,
        timeline=timeline_schema,
        metrics=metrics_schema,
        stages=result.stage_metadata,
        warnings=list(result.warnings),
    )


def _load_image_metadata(image_id: str) -> PersistedImageMetadata:
    validate_image_id(image_id)

    try:
        metadata_data = get_metadata(image_id)
    except SnapNoteError:
        raise
    except Exception as exc:
        logger.exception("Unable to read metadata for image %s", image_id)
        raise SnapNoteError(
            "Unable to read image metadata.",
            status_code=500
        ) from exc

    if metadata_data is None:
        raise SnapNoteError(
            "Image not found.",
            status_code=404
        )

    try:
        metadata = PersistedImageMetadata.model_validate(metadata_data)
    except ValidationError as exc:
        logger.exception("Invalid metadata for image %s", image_id)
        raise SnapNoteError(
            "Image metadata is invalid.",
            status_code=500
        ) from exc

    if metadata.image_id != image_id:
        raise SnapNoteError(
            "Image metadata is invalid.",
            status_code=500
        )

    if metadata.format not in FORMAT_EXTENSIONS:
        raise SnapNoteError(
            "Image metadata contains an unsupported format.",
            status_code=500
        )

    return metadata


def get_image_metadata(image_id: str) -> PersistedImageMetadata:
    """Load persisted metadata for an image ID."""
    return _load_image_metadata(image_id)


def get_image_metadata_response(image_id: str) -> ImageMetadataResponse:
    """Build the API response for persisted processing metadata."""
    metadata = _load_image_metadata(image_id)

    core_image = ImageUploadMetadata(
        image_id=metadata.image_id,
        original_filename=metadata.original_filename,
        format=metadata.format,
        width=metadata.width,
        height=metadata.height,
        channels=metadata.channels,
        size_bytes=metadata.size_bytes,
    )

    if metadata.variants:
        outputs = build_output_urls(image_id, metadata.variants)
    else:
        # Backward compatibility for legacy upload-only metadata records
        outputs = OutputUrlsSchema(
            original=f"{settings.API_V1_PREFIX}/processing/{image_id}/original"
        )

    return ImageMetadataResponse(
        success=True,
        status="retrieved",
        processing_status=metadata.status,
        image_id=metadata.image_id,
        image=core_image,
        original=metadata.original,
        outputs=outputs,
        timeline=metadata.timeline,
        metrics=metadata.metrics,
        stages=metadata.stages,
        warnings=metadata.warnings,
        error=metadata.error,
    )


def get_original_image(image_id: str) -> tuple[Path, PersistedImageMetadata]:
    """Return path and metadata for the original uploaded image."""
    metadata = _load_image_metadata(image_id)
    extension = FORMAT_EXTENSIONS[metadata.format]
    original_path = get_original_path(image_id, extension)

    if original_path is None:
        raise SnapNoteError(
            "Original image file not found.",
            status_code=404
        )

    return original_path, metadata


def get_processed_variant(
    image_id: str,
    variant: str
) -> tuple[Path, str, str]:
    """Return (file_path, media_type, download_filename) for a processed variant."""
    validate_image_id(image_id)

    if not isinstance(variant, str) or variant not in ALLOWED_VARIANTS:
        raise SnapNoteError(
            "Unsupported image variant. Use 'original', 'rectified', 'enhanced', 'segmented', or 'compressed'.",
            status_code=400
        )

    metadata = _load_image_metadata(image_id)

    expected_ext: str | None = None
    variant_meta = metadata.variants.get(variant)
    if variant_meta is not None and variant_meta.format in FORMAT_EXTENSIONS:
        expected_ext = FORMAT_EXTENSIONS[variant_meta.format]

    variant_path = get_variant_path(image_id, variant, extension=expected_ext)
    if variant_path is None:
        if variant == "segmented":
            raise SnapNoteError(
                "Segmented image variant is not available for this image.",
                status_code=404
            )
        raise SnapNoteError(
            f"Processed '{variant}' image not found.",
            status_code=404
        )

    suffix_ext = variant_path.suffix.lower().lstrip(".")
    media_type = EXTENSION_MEDIA_TYPES.get(suffix_ext, "application/octet-stream")
    download_filename = f"{image_id}_{variant}.{suffix_ext}"
    return variant_path, media_type, download_filename


def delete_image(image_id: str) -> bool:
    """Delete the original image, all processed variants, and metadata JSON."""
    metadata = _load_image_metadata(image_id)
    raw_metadata = get_metadata(image_id)
    if isinstance(raw_metadata, dict) and raw_metadata.get("collection"):
        raise SnapNoteError(
            "Image belongs to a collection; delete it through the collection.",
            status_code=409,
            code="IMAGE_IN_COLLECTION",
        )
    extension = FORMAT_EXTENSIONS[metadata.format]

    try:
        delete_original(image_id, extension)
        delete_processed(image_id)
        delete_metadata(image_id)
    except OSError as exc:
        logger.exception("Failed to delete image %s", image_id)
        raise SnapNoteError(
            "Unable to delete image.",
            status_code=500
        ) from exc

    logger.info("Image deleted successfully: %s", image_id)
    return True
