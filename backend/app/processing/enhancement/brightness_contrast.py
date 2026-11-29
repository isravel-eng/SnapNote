
import math

import cv2
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing._validation import bgr_to_rgb, rgb_to_bgr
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


def apply_clahe_lab(
    image_array: np.ndarray,
    clip_limit: float = 2.0,
    tile_grid_size: tuple[int, int] = (8, 8)
) -> np.ndarray:
    """Apply CLAHE contrast enhancement on the LAB luminance channel."""
    validate_image_array(image_array)

    if (
        isinstance(clip_limit, bool)
        or not isinstance(clip_limit, (int, float, np.integer, np.floating))
        or not math.isfinite(float(clip_limit))
        or float(clip_limit) <= 0.0
    ):
        raise SnapNoteError(
            "CLAHE clip limit must be a positive finite number.",
            status_code=400
        )

    if (
        not isinstance(tile_grid_size, tuple)
        or len(tile_grid_size) != 2
        or any(
            isinstance(value, bool) or not isinstance(value, int) or value <= 0
            for value in tile_grid_size
        )
    ):
        raise SnapNoteError(
            "CLAHE tile grid size must be a tuple of two positive integers.",
            status_code=400
        )

    try:
        image_bgr = rgb_to_bgr(image_array)
        lab = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2LAB)
        l_channel, a_channel, b_channel = cv2.split(lab)

        clahe = cv2.createCLAHE(
            clipLimit=float(clip_limit),
            tileGridSize=tile_grid_size
        )
        l_enhanced = clahe.apply(l_channel)

        merged_lab = cv2.merge([l_enhanced, a_channel, b_channel])
        bgr_enhanced = cv2.cvtColor(merged_lab, cv2.COLOR_LAB2BGR)
        return bgr_to_rgb(bgr_enhanced)
    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to apply CLAHE contrast enhancement.",
            status_code=400
        ) from exc


def boost_saturation(
    image_array: np.ndarray,
    scale: float = 1.15
) -> np.ndarray:
    """Scale HSV colour saturation while keeping hue and value intact."""
    validate_image_array(image_array)

    if (
        isinstance(scale, bool)
        or not isinstance(scale, (int, float, np.integer, np.floating))
        or not math.isfinite(float(scale))
        or not 0.0 <= float(scale) <= 3.0
    ):
        raise SnapNoteError(
            "Saturation scale must be a finite number between 0 and 3.",
            status_code=400
        )

    if float(scale) == 1.0:
        return np.ascontiguousarray(image_array.copy())

    try:
        image_bgr = rgb_to_bgr(image_array)
        hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
        hsv[:, :, 1] = np.clip(hsv[:, :, 1] * float(scale), 0, 255)
        bgr_boosted = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
        return bgr_to_rgb(bgr_boosted)
    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to boost image colour saturation.",
            status_code=400
        ) from exc
