
import logging
import re
import uuid

from pathlib import Path

from pydantic import ValidationError

from app.core.exceptions import SnapNoteError

from app.processing.io.image_loader import decode_image

from app.schemas.processing import (
    ImageUploadMetadata,
    ImageUploadResponse
)

from app.storage.local_storage import (
    save_original,
    save_metadata,
    delete_original,
    delete_metadata,
    get_metadata,
    get_original_path
)

from app.utils.validators import validate_upload_size


logger = logging.getLogger(__name__)


FORMAT_EXTENSIONS = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp"
}

FORMAT_MEDIA_TYPES = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp"
}


def validate_image_id(image_id: str):
    if not isinstance(image_id, str) or not re.fullmatch(
        r"[0-9a-f]{32}",
        image_id
    ):
        raise SnapNoteError(
            "Invalid image ID.",
            status_code=400
        )


def process_upload(
    content: bytes,
    filename: str
) -> ImageUploadResponse:

    validate_upload_size(content)

    image_array, image_format = decode_image(content)

    image_id = uuid.uuid4().hex

    extension = FORMAT_EXTENSIONS[image_format]

    original_filename = (
        Path(filename.replace("\\", "/")).name[:255]
        or "uploaded_image"
    )

    height, width, channels = image_array.shape

    metadata = ImageUploadMetadata(
        image_id=image_id,
        original_filename=original_filename,
        format=image_format,
        width=width,
        height=height,
        channels=channels,
        size_bytes=len(content)
    )

    original_saved = False

    try:
        save_original(
            image_id,
            extension,
            content
        )

        original_saved = True

        save_metadata(
            image_id,
            metadata.model_dump()
        )

    except Exception as exc:

        if original_saved:
            try:
                delete_original(image_id, extension)
            except OSError:
                logger.exception(
                    "Failed to clean up original image %s",
                    image_id
                )

        logger.exception(
            "Failed to store uploaded image %s",
            image_id
        )

        raise SnapNoteError(
            "Unable to store uploaded image.",
            status_code=500
        ) from exc

    logger.info(
        "Image uploaded successfully: %s",
        image_id
    )

    return ImageUploadResponse(
        success=True,
        status="uploaded",
        image=metadata
    )


def _load_image_metadata(image_id: str):
    validate_image_id(image_id)

    try:
        metadata_data = get_metadata(image_id)

    except Exception as exc:
        logger.exception(
            "Unable to read metadata for image %s",
            image_id
        )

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
        metadata = ImageUploadMetadata.model_validate(
            metadata_data
        )

    except ValidationError as exc:
        logger.exception(
            "Invalid metadata for image %s",
            image_id
        )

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


def get_image_metadata(image_id: str):
    metadata = _load_image_metadata(image_id)

    return metadata


def get_original_image(image_id: str):
    metadata = _load_image_metadata(image_id)

    extension = FORMAT_EXTENSIONS[metadata.format]

    original_path = get_original_path(
        image_id,
        extension
    )

    if original_path is None:
        raise SnapNoteError(
            "Original image file not found.",
            status_code=404
        )

    return original_path, metadata


def delete_image(image_id: str):
    metadata = _load_image_metadata(image_id)

    extension = FORMAT_EXTENSIONS[metadata.format]

    try:
        delete_original(
            image_id,
            extension
        )

        delete_metadata(image_id)

    except OSError as exc:
        logger.exception(
            "Failed to delete image %s",
            image_id
        )

        raise SnapNoteError(
            "Unable to delete image.",
            status_code=500
        ) from exc

    logger.info(
        "Image deleted successfully: %s",
        image_id
    )

    return True
