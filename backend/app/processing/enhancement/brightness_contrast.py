
import math

import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing.enhancement._validation import validate_image_array


def adjust_brightness_contrast(
    image_array: np.ndarray,
    brightness: float = 0.0,
    contrast: float = 1.0
) -> np.ndarray:
    """Adjust brightness and contrast of an RGB image."""

    validate_image_array(image_array)

    if (
        isinstance(brightness, bool)
        or not isinstance(brightness, (int, float, np.integer, np.floating))
        or not math.isfinite(brightness)
        or not -255 <= brightness <= 255
    ):
        raise SnapNoteError(
            "Brightness must be a finite number between -255 and 255.",
            status_code=400
        )

    if (
        isinstance(contrast, bool)
        or not isinstance(contrast, (int, float, np.integer, np.floating))
        or not math.isfinite(contrast)
        or not 0 <= contrast <= 5
    ):
        raise SnapNoteError(
            "Contrast must be a finite number between 0 and 5.",
            status_code=400
        )

    adjusted = (
        image_array.astype(np.float32) * float(contrast)
        + float(brightness)
    )

    return np.ascontiguousarray(
        np.clip(adjusted, 0, 255).astype(np.uint8)
    )
