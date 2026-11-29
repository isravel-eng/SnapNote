
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing._validation import validate_rgb_image


def validate_image_array(image_array: np.ndarray) -> None:
    """Validate a non-empty RGB uint8 image."""
    validate_rgb_image(image_array)


def validate_quality(quality: int) -> None:
    """Validate JPEG/WebP quality."""

    if (
        isinstance(quality, bool)
        or not isinstance(quality, (int, np.integer))
        or not 1 <= quality <= 100
    ):
        raise SnapNoteError(
            "Quality must be an integer between 1 and 100.",
            status_code=400
        )


def validate_png_compression_level(level: int) -> None:
    """Validate PNG compression level."""

    if (
        isinstance(level, bool)
        or not isinstance(level, (int, np.integer))
        or not 0 <= level <= 9
    ):
        raise SnapNoteError(
            "PNG compression level must be an integer between 0 and 9.",
            status_code=400
        )


def validate_webp_method(method: int) -> None:
    """Validate WebP encoder method."""

    if (
        isinstance(method, bool)
        or not isinstance(method, (int, np.integer))
        or not 0 <= method <= 6
    ):
        raise SnapNoteError(
            "WebP method must be an integer between 0 and 6.",
            status_code=400
        )
