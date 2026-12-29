
import cv2
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing.segmentation._validation import (
    convert_to_grayscale,
)


OTSU_TYPES = {
    "binary": cv2.THRESH_BINARY,
    "binary_inv": cv2.THRESH_BINARY_INV,
}


def otsu_threshold(
    image_array: np.ndarray,
    threshold_type: str = "binary"
) -> tuple[float, np.ndarray]:
    """Apply Otsu's automatic global thresholding."""

    grayscale = convert_to_grayscale(image_array)

    if threshold_type not in OTSU_TYPES:
        raise SnapNoteError(
            "Unsupported threshold type. Use 'binary' or 'binary_inv'.",
            status_code=400
        )

    try:
        selected_threshold, binary_image = cv2.threshold(
            grayscale,
            0,
            255,
            OTSU_TYPES[threshold_type] | cv2.THRESH_OTSU
        )

        return (
            float(selected_threshold),
            np.ascontiguousarray(binary_image)
        )

    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to apply Otsu thresholding.",
            status_code=400
        ) from exc
