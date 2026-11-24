
import logging
import uuid
from pathlib import Path

from app.core.exceptions import SnapNoteError
from app.processing.io.image_loader import decode_image
from app.schemas.processing import (
    ImageUploadMetadata,
    ImageUploadResponse
)
from app.storage.local_storage import (
    save_original,
    save_metadata,
    delete_original
)
from app.utils.validators import validate_upload_size


logger = logging.getLogger(__name__)


FORMAT_EXTENSIONS = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp"
}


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
