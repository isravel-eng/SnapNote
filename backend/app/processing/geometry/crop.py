
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing._validation import validate_rgb_image


def crop_image(
    image_array: np.ndarray,
    x: int,
    y: int,
    width: int,
    height: int
) -> np.ndarray:
    """Crop an RGB uint8 image using x, y, width and height."""

    image_array = validate_rgb_image(image_array)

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
