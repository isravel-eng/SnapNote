
import cv2
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing.segmentation._validation import (
    convert_to_grayscale,
    validate_max_value,
    validate_threshold,
)


THRESHOLD_TYPES = {
    "binary": cv2.THRESH_BINARY,
    "binary_inv": cv2.THRESH_BINARY_INV,
}


def threshold_image(
    image_array: np.ndarray,
    threshold: int = 127,
    max_value: int = 255,
    threshold_type: str = "binary"
) -> np.ndarray:
    """Apply global binary thresholding to an RGB image."""

    grayscale = convert_to_grayscale(image_array)

    validate_threshold(threshold)
    validate_max_value(max_value)

    if threshold_type not in THRESHOLD_TYPES:
        raise SnapNoteError(
            "Unsupported threshold type. Use 'binary' or 'binary_inv'.",
            status_code=400
        )

    try:
        _, binary_image = cv2.threshold(
            grayscale,
            int(threshold),
            int(max_value),
            THRESHOLD_TYPES[threshold_type]
        )

        return np.ascontiguousarray(binary_image)

    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to apply binary thresholding.",
            status_code=400
        ) from exc
