
import numpy as np

from app.core.exceptions import SnapNoteError


def crop_image(
    image_array: np.ndarray,
    x: int,
    y: int,
    width: int,
    height: int
) -> np.ndarray:
    """Crop an RGB uint8 image using x, y, width and height."""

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

    coordinates = (x, y, width, height)

    if any(
        isinstance(value, bool) or not isinstance(value, int)
        for value in coordinates
    ):
        raise SnapNoteError(
            "Crop coordinates and dimensions must be integers.",
            status_code=400
        )

    if x < 0 or y < 0 or width <= 0 or height <= 0:
        raise SnapNoteError(
            "Crop coordinates must be non-negative and dimensions positive.",
            status_code=400
        )

    image_height, image_width = image_array.shape[:2]

    if x + width > image_width or y + height > image_height:
        raise SnapNoteError(
            "Crop region exceeds image boundaries.",
            status_code=400
        )

    cropped_image = image_array[y:y + height, x:x + width]

    return np.ascontiguousarray(cropped_image)
