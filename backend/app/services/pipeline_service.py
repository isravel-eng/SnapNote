import logging
from datetime import datetime, timezone

from pydantic import ValidationError

from app.core.exceptions import SnapNoteError
from app.pipeline.config import PipelineConfig
from app.pipeline.executor import run_pipeline
from app.processing.io.image_loader import decode_image
from app.schemas.pipeline import ProcessedImageMetadata
from app.services.processing_service import (
    FORMAT_EXTENSIONS,
    _load_image_metadata,
    validate_image_id,
)
from app.storage.local_storage import (
    get_original_path,
    get_processed_path,
    get_processing_metadata,
    save_processed,
    save_processing_metadata,
)


logger = logging.getLogger(__name__)


def process_image(
    image_id: str,
    config: PipelineConfig,
) -> ProcessedImageMetadata:
    validate_image_id(image_id)

    if not isinstance(config, PipelineConfig):
        raise SnapNoteError(
            "Invalid pipeline configuration.",
            status_code=400,
        )

    upload_metadata = _load_image_metadata(image_id)
    original_extension = FORMAT_EXTENSIONS[upload_metadata.format]
    original_path = get_original_path(image_id, original_extension)

    if original_path is None:
        raise SnapNoteError(
            "Original image file not found.",
            status_code=404,
        )

    try:
        original_content = original_path.read_bytes()
        image_array, decoded_format = decode_image(original_content)

        if decoded_format != upload_metadata.format:
            raise SnapNoteError(
                "Original image format does not match its metadata.",
                status_code=500,
            )

        previous_metadata = None
        previous_data = get_processing_metadata(image_id)

        if previous_data is not None:
            try:
                previous_metadata = ProcessedImageMetadata.model_validate(
                    previous_data
                )
            except ValidationError as exc:
                raise SnapNoteError(
                    "Existing processing metadata is invalid.",
                    status_code=500,
                ) from exc

            if previous_metadata.image_id != image_id:
                raise SnapNoteError(
                    "Existing processing metadata is invalid.",
                    status_code=500,
                )

        pipeline_result = run_pipeline(image_array, config)
        output_extension = FORMAT_EXTENSIONS[pipeline_result.image_format]

        output_metadata = ProcessedImageMetadata(
            image_id=image_id,
            format=pipeline_result.image_format,
            width=pipeline_result.width,
            height=pipeline_result.height,
            channels=pipeline_result.channels,
            size_bytes=pipeline_result.size_bytes,
            original_size_bytes=len(original_content),
            size_reduction_percent=round(
                (
                    len(original_content) - pipeline_result.size_bytes
                ) / len(original_content) * 100,
                2,
            ),
            config=config.model_dump(mode="json"),
            processed_at=datetime.now(timezone.utc),
            download_url=f"/api/v1/processing/{image_id}/processed",
        )

        save_processed(
            image_id,
            output_extension,
            pipeline_result.encoded_content,
        )

        save_processing_metadata(
            image_id,
            output_metadata.model_dump(mode="json"),
        )

        if (
            previous_metadata is not None
            and previous_metadata.format != pipeline_result.image_format
        ):
            old_extension = FORMAT_EXTENSIONS[previous_metadata.format]

            try:
                old_path = get_processed_path(image_id, old_extension)

                if old_path is not None:
                    old_path.unlink()

            except OSError:
                logger.exception(
                    "Unable to remove previous processed image %s",
                    image_id,
                )

        logger.info("Image processed successfully: %s", image_id)

        return output_metadata

    except SnapNoteError:
        raise

    except Exception as exc:
        logger.exception("Failed to process image %s", image_id)

        raise SnapNoteError(
            "Unable to process image.",
            status_code=500,
        ) from exc


def get_processing_result(image_id: str) -> ProcessedImageMetadata:
    validate_image_id(image_id)

    try:
        metadata_data = get_processing_metadata(image_id)

    except Exception as exc:
        logger.exception(
            "Unable to read processing metadata for image %s",
            image_id,
        )

        raise SnapNoteError(
            "Unable to read processing metadata.",
            status_code=500,
        ) from exc

    if metadata_data is None:
        raise SnapNoteError(
            "Processing result not found.",
            status_code=404,
        )

    try:
        metadata = ProcessedImageMetadata.model_validate(metadata_data)

    except ValidationError as exc:
        logger.exception(
            "Invalid processing metadata for image %s",
            image_id,
        )

        raise SnapNoteError(
            "Processing metadata is invalid.",
            status_code=500,
        ) from exc

    if metadata.image_id != image_id:
        raise SnapNoteError(
            "Processing metadata is invalid.",
            status_code=500,
        )

    return metadata


def get_processed_image(image_id: str):
    metadata = get_processing_result(image_id)
    extension = FORMAT_EXTENSIONS[metadata.format]

    processed_path = get_processed_path(image_id, extension)

    if processed_path is None:
        raise SnapNoteError(
            "Processed image file not found.",
            status_code=404,
        )

    return processed_path, metadata
