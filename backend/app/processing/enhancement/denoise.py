
import math

import cv2
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing._validation import bgr_to_rgb, rgb_to_bgr
from app.processing.enhancement._validation import validate_image_array


def denoise_image(
    image_array: np.ndarray,
    strength: float = 10.0,
    color_strength: float | None = None,
    template_window_size: int = 7,
    search_window_size: int = 21
) -> np.ndarray:
    """Denoise an RGB image using Non-Local Means."""

    validate_image_array(image_array)

    if (
        isinstance(strength, bool)
        or not isinstance(strength, (int, float, np.integer, np.floating))
        or not math.isfinite(strength)
        or not 0 <= strength <= 100
    ):
        raise SnapNoteError(
            "Denoising strength must be between 0 and 100.",
            status_code=400
        )

    if color_strength is None:
        color_strength = strength

    if (
        isinstance(color_strength, bool)
        or not isinstance(
            color_strength,
            (int, float, np.integer, np.floating)
        )
        or not math.isfinite(color_strength)
        or not 0 <= color_strength <= 100
    ):
        raise SnapNoteError(
            "Color strength must be between 0 and 100.",
            status_code=400
        )

    if (
        isinstance(template_window_size, bool)
        or not isinstance(template_window_size, int)
        or template_window_size < 3
        or template_window_size % 2 == 0
    ):
        raise SnapNoteError(
            "Template window size must be an odd integer of at least 3.",
            status_code=400
        )

    if (
        isinstance(search_window_size, bool)
        or not isinstance(search_window_size, int)
        or search_window_size % 2 == 0
        or search_window_size <= template_window_size
    ):
        raise SnapNoteError(
            "Search window size must be odd and greater than template window size.",
            status_code=400
        )

    if strength == 0 and color_strength == 0:
        return image_array.copy()

    try:
        image_bgr = rgb_to_bgr(image_array)
        denoised_bgr = cv2.fastNlMeansDenoisingColored(
            image_bgr,
            None,
            float(strength),
            float(color_strength),
            template_window_size,
            search_window_size
        )

        return bgr_to_rgb(denoised_bgr)

    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to denoise image.",
            status_code=400
        ) from exc


def bilateral_denoise(
    image_array: np.ndarray,
    diameter: int = 5,
    sigma_color: float = 50.0,
    sigma_space: float = 50.0
) -> np.ndarray:
    """Edge-preserving bilateral filter extracted from enhancement experiments."""
    validate_image_array(image_array)

    if (
        isinstance(diameter, bool)
        or not isinstance(diameter, int)
        or diameter <= 0
    ):
        raise SnapNoteError(
            "Bilateral filter diameter must be a positive integer.",
            status_code=400
        )

    for value, label in (
        (sigma_color, "Sigma color"),
        (sigma_space, "Sigma space"),
    ):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float, np.integer, np.floating))
            or not math.isfinite(float(value))
            or float(value) < 0.0
        ):
            raise SnapNoteError(
                f"{label} must be a non-negative finite number.",
                status_code=400
            )

    try:
        image_bgr = rgb_to_bgr(image_array)
        filtered_bgr = cv2.bilateralFilter(
            image_bgr,
            int(diameter),
            float(sigma_color),
            float(sigma_space)
        )
        return bgr_to_rgb(filtered_bgr)
    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to apply bilateral denoising.",
            status_code=400
        ) from exc
