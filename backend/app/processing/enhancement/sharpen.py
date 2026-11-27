
import math

import cv2
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing.enhancement._validation import validate_image_array


def sharpen_image(
    image_array: np.ndarray,
    strength: float = 1.0
) -> np.ndarray:
    """Sharpen an RGB image using a 3x3 convolution kernel."""

    validate_image_array(image_array)

    if (
        isinstance(strength, bool)
        or not isinstance(strength, (int, float, np.integer, np.floating))
        or not math.isfinite(strength)
        or not 0 <= strength <= 5
    ):
        raise SnapNoteError(
            "Sharpening strength must be between 0 and 5.",
            status_code=400
        )

    if strength == 0:
        return image_array.copy()

    value = float(strength)

    kernel = np.array(
        [
            [0, -value, 0],
            [-value, 1 + 4 * value, -value],
            [0, -value, 0]
        ],
        dtype=np.float32
    )

    try:
        sharpened = cv2.filter2D(
            image_array,
            ddepth=-1,
            kernel=kernel,
            borderType=cv2.BORDER_REFLECT101
        )

        return np.ascontiguousarray(sharpened)

    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to sharpen image.",
            status_code=400
        ) from exc
