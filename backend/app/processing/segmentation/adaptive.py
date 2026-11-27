
import math

import cv2
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing.segmentation._validation import (
    convert_to_grayscale,
    validate_max_value,
)


ADAPTIVE_METHODS = {
    "mean": cv2.ADAPTIVE_THRESH_MEAN_C,
    "gaussian": cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
}


def adaptive_threshold(
    image_array: np.ndarray,
    max_value: int = 255,
    method: str = "gaussian",
    block_size: int = 11,
    c: float = 2.0
) -> np.ndarray:
    """Apply adaptive local thresholding to an RGB image."""

    grayscale = convert_to_grayscale(image_array)

    validate_max_value(max_value)

    if (
        isinstance(block_size, bool)
        or not isinstance(block_size, int)
        or block_size < 3
        or block_size % 2 == 0
    ):
        raise SnapNoteError(
            "Block size must be an odd integer of at least 3.",
            status_code=400
        )

    if method not in ADAPTIVE_METHODS:
        raise SnapNoteError(
            "Unsupported adaptive method. Use 'mean' or 'gaussian'.",
            status_code=400
        )

    if (
        isinstance(c, bool)
        or not isinstance(c, (int, float, np.integer, np.floating))
        or not math.isfinite(c)
    ):
        raise SnapNoteError(
            "C must be a finite number.",
            status_code=400
        )

    try:
        binary_image = cv2.adaptiveThreshold(
            grayscale,
            int(max_value),
            ADAPTIVE_METHODS[method],
            cv2.THRESH_BINARY,
            block_size,
            float(c)
        )

        return np.ascontiguousarray(binary_image)

    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to apply adaptive thresholding.",
            status_code=400
        ) from exc
