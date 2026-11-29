
import cv2
import numpy as np

from app.core.exceptions import SnapNoteError


def validate_rgb_image(image_array: np.ndarray) -> None:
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


def convert_to_grayscale(image_array: np.ndarray) -> np.ndarray:
    """Convert an RGB image to grayscale."""

    validate_rgb_image(image_array)

    try:
        return cv2.cvtColor(
            image_array,
            cv2.COLOR_RGB2GRAY
        )

    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to convert image to grayscale.",
            status_code=400
        ) from exc


def validate_threshold(value: int, name: str = "Threshold") -> None:
    """Validate a threshold value between 0 and 255."""

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, np.integer))
        or not 0 <= value <= 255
    ):
        raise SnapNoteError(
            f"{name} must be an integer between 0 and 255.",
            status_code=400
        )


def validate_max_value(value: int) -> None:
    """Validate the binary output maximum value."""

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, np.integer))
        or not 1 <= value <= 255
    ):
        raise SnapNoteError(
            "Maximum value must be an integer between 1 and 255.",
            status_code=400
        )
