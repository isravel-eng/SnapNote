import re

from app.core.config import settings
from app.core.exceptions import SnapNoteError


IMAGE_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


def validate_upload_size(content: bytes) -> None:
    """Validate that uploaded bytes are non-empty and within size limits."""
    max_size = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    if not content:
        raise SnapNoteError(
            "Uploaded file is empty.",
            status_code=400
        )

    if len(content) > max_size:
        raise SnapNoteError(
            f"Maximum upload size is {settings.MAX_UPLOAD_SIZE_MB} MB.",
            status_code=413
        )


def validate_image_id(image_id: str) -> str:
    """Validate that an image ID is a canonical 32-char lowercase hex UUID."""
    if not isinstance(image_id, str) or not IMAGE_ID_PATTERN.fullmatch(image_id):
        raise SnapNoteError(
            "Invalid image ID.",
            status_code=400
        )

    return image_id


def validate_collection_id(collection_id: str) -> str:
    """Validate that a collection ID is a canonical 32-char lowercase hex UUID."""
    if not isinstance(collection_id, str) or not IMAGE_ID_PATTERN.fullmatch(collection_id):
        raise SnapNoteError(
            "Invalid collection ID.",
            status_code=400,
            code="INVALID_COLLECTION_ID"
        )

    return collection_id


def validate_image_dimensions(width: int, height: int) -> None:
    """Validate image dimensions against configured width, height, and pixel caps."""
    if (
        width <= 0
        or height <= 0
        or width > settings.MAX_IMAGE_WIDTH
        or height > settings.MAX_IMAGE_HEIGHT
        or width * height > settings.MAX_IMAGE_PIXELS
    ):
        raise SnapNoteError(
            "Image dimensions exceed the allowed limits.",
            status_code=413 if width > 0 and height > 0 else 400
        )
