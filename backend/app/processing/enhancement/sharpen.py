
import math

import cv2
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing._validation import bgr_to_rgb, rgb_to_bgr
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


def unsharp_mask(
    image_array: np.ndarray,
    sigma: float = 1.5,
    alpha: float = 1.4,
    beta: float = -0.4
) -> np.ndarray:
    """Sharpen text and diagram strokes using gentle Gaussian unsharp masking."""
    validate_image_array(image_array)

    if (
        isinstance(sigma, bool)
        or not isinstance(sigma, (int, float, np.integer, np.floating))
        or not math.isfinite(float(sigma))
        or float(sigma) <= 0.0
    ):
        raise SnapNoteError(
            "Gaussian sigma must be a positive finite number.",
            status_code=400
        )

    for value, label in ((alpha, "Alpha"), (beta, "Beta")):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float, np.integer, np.floating))
            or not math.isfinite(float(value))
        ):
            raise SnapNoteError(
                f"{label} must be a finite number.",
                status_code=400
            )

    try:
        image_bgr = rgb_to_bgr(image_array)
        blurred = cv2.GaussianBlur(image_bgr, (0, 0), sigmaX=float(sigma))
        sharpened_bgr = cv2.addWeighted(
            image_bgr,
            float(alpha),
            blurred,
            float(beta),
            0
        )
        return bgr_to_rgb(sharpened_bgr)
    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to apply unsharp masking.",
            status_code=400
        ) from exc
