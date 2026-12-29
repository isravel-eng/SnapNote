import cv2
import numpy as np

from app.core.config import settings
from app.core.exceptions import SnapNoteError


def validate_rgb_image(
    image_array: np.ndarray,
    *,
    require_contiguous: bool = False,
    check_limits: bool = False,
) -> np.ndarray:
    """Validate a non-empty C-contiguous 3-channel RGB uint8 NumPy array."""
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

    if require_contiguous and not image_array.flags["C_CONTIGUOUS"]:
        raise SnapNoteError(
            "Expected a C-contiguous RGB uint8 image array.",
            status_code=400
        )

    if check_limits:
        height, width = image_array.shape[:2]
        if (
            width > settings.MAX_IMAGE_WIDTH
            or height > settings.MAX_IMAGE_HEIGHT
            or width * height > settings.MAX_IMAGE_PIXELS
        ):
            raise SnapNoteError(
                "Image dimensions exceed the allowed limits.",
                status_code=413
            )

    return np.ascontiguousarray(image_array)


def validate_grayscale_mask(
    mask_array: np.ndarray,
    *,
    require_contiguous: bool = False,
) -> np.ndarray:
    """Validate a non-empty single-channel uint8 mask array of shape (height, width)."""
    if not isinstance(mask_array, np.ndarray):
        raise SnapNoteError(
            "Expected a NumPy mask array.",
            status_code=400
        )

    if (
        mask_array.dtype != np.uint8
        or mask_array.ndim != 2
        or mask_array.shape[0] == 0
        or mask_array.shape[1] == 0
    ):
        raise SnapNoteError(
            "Expected a non-empty single-channel uint8 mask array.",
            status_code=400
        )

    if require_contiguous and not mask_array.flags["C_CONTIGUOUS"]:
        raise SnapNoteError(
            "Expected a C-contiguous single-channel uint8 mask array.",
            status_code=400
        )

    return np.ascontiguousarray(mask_array)


def rgb_to_bgr(image_rgb: np.ndarray) -> np.ndarray:
    """Validate an RGB image and convert it explicitly to BGR for OpenCV."""
    contiguous_rgb = validate_rgb_image(image_rgb)
    return np.ascontiguousarray(cv2.cvtColor(contiguous_rgb, cv2.COLOR_RGB2BGR))


def bgr_to_rgb(image_bgr: np.ndarray) -> np.ndarray:
    """Convert an OpenCV BGR uint8 image back to C-contiguous RGB."""
    validated_bgr = validate_rgb_image(image_bgr)
    return np.ascontiguousarray(cv2.cvtColor(validated_bgr, cv2.COLOR_BGR2RGB))
