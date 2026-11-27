
import numpy as np

from app.core.exceptions import SnapNoteError


def validate_image_array(image_array: np.ndarray) -> None:
    """Validate a non-empty RGB uint8 image."""

    if not isinstance(image_array, np.ndarray):
        raise SnapNoteError(
            "Expected a NumPy image array.",
            status_code=400
        )

    if (
        image_array.dtype != np.uint8
        or image_array.ndim != 3
        or image_array.shape[2] != 3
        or image_array.shape[0] == 0
        or image_array.shape[1] == 0
    ):
        raise SnapNoteError(
            "Expected a non-empty RGB uint8 image array.",
            status_code=400
        )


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
