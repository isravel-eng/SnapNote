from typing import Any

import cv2
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing._validation import validate_grayscale_mask, validate_rgb_image
from app.processing.segmentation.adaptive import adaptive_threshold
from app.processing.segmentation.otsu import otsu_threshold
from app.processing.segmentation.threshold import threshold_image


MORPHOLOGY_OPERATIONS: dict[str, int | None] = {
    "none": None,
    "open": cv2.MORPH_OPEN,
    "close": cv2.MORPH_CLOSE,
    "erode": cv2.MORPH_ERODE,
    "dilate": cv2.MORPH_DILATE,
}


def apply_morphology(
    mask: np.ndarray,
    operation: str = "close",
    kernel_size: int = 3,
    iterations: int = 1
) -> np.ndarray:
    """Apply morphological filtering to a single-channel uint8 binary mask."""
    validated_mask = validate_grayscale_mask(mask)

    if operation not in MORPHOLOGY_OPERATIONS:
        raise SnapNoteError(
            "Unsupported morphology operation. Use 'none', 'open', 'close', 'erode', or 'dilate'.",
            status_code=400
        )

    if (
        isinstance(kernel_size, bool)
        or not isinstance(kernel_size, int)
        or kernel_size < 3
        or kernel_size % 2 == 0
    ):
        raise SnapNoteError(
            "Morphology kernel size must be an odd integer of at least 3.",
            status_code=400
        )

    if (
        isinstance(iterations, bool)
        or not isinstance(iterations, int)
        or iterations < 1
    ):
        raise SnapNoteError(
            "Morphology iterations must be a positive integer.",
            status_code=400
        )

    if operation == "none":
        return np.ascontiguousarray(validated_mask.copy())

    kernel = np.ones((kernel_size, kernel_size), np.uint8)
    op_code = MORPHOLOGY_OPERATIONS[operation]

    try:
        cleaned = cv2.morphologyEx(
            validated_mask,
            op_code,
            kernel,
            iterations=iterations
        )
        return np.ascontiguousarray(cleaned)
    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to apply morphology operation.",
            status_code=400
        ) from exc


def segment_and_clean(
    image_rgb: np.ndarray,
    *,
    method: str = "adaptive",
    adaptive_method: str = "gaussian",
    block_size: int = 15,
    c: float = 5.0,
    global_threshold: int = 127,
    morphology_operation: str = "close",
    kernel_size: int = 3,
    iterations: int = 1,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Generate an optional single-channel diagnostic segmentation mask and metadata."""
    validated_rgb = validate_rgb_image(image_rgb)

    threshold_details: dict[str, Any]
    if method == "adaptive":
        raw_mask = adaptive_threshold(
            validated_rgb,
            max_value=255,
            method=adaptive_method,
            block_size=block_size,
            c=c,
        )
        threshold_details = {
            "adaptive_method": adaptive_method,
            "block_size": block_size,
            "c": float(c),
        }
    elif method == "otsu":
        selected_threshold, raw_mask = otsu_threshold(
            validated_rgb,
            threshold_type="binary",
        )
        threshold_details = {
            "otsu_threshold": round(float(selected_threshold), 2),
            "threshold_type": "binary",
        }
    elif method == "global":
        raw_mask = threshold_image(
            validated_rgb,
            threshold=global_threshold,
            max_value=255,
            threshold_type="binary",
        )
        threshold_details = {
            "threshold": int(global_threshold),
            "threshold_type": "binary",
        }
    else:
        raise SnapNoteError(
            "Unsupported segmentation method. Use 'adaptive', 'otsu', or 'global'.",
            status_code=400
        )

    cleaned_mask = apply_morphology(
        raw_mask,
        operation=morphology_operation,
        kernel_size=kernel_size,
        iterations=iterations,
    )

    cleaned_mask = validate_grayscale_mask(cleaned_mask)
    total_pixels = int(cleaned_mask.size)
    dark_pixels = int(np.count_nonzero(cleaned_mask == 0))
    bright_pixels = total_pixels - dark_pixels

    metadata: dict[str, Any] = {
        "method": method,
        "threshold_parameters": threshold_details,
        "morphology": {
            "operation": morphology_operation,
            "kernel_size": kernel_size,
            "iterations": iterations,
        },
        "channel_format": "single_channel_uint8",
        "width": int(cleaned_mask.shape[1]),
        "height": int(cleaned_mask.shape[0]),
        "dark_pixel_ratio": round(dark_pixels / total_pixels, 4),
        "bright_pixel_ratio": round(bright_pixels / total_pixels, 4),
    }

    return cleaned_mask, metadata
