import cv2
import numpy as np

from app.core.exceptions import SnapNoteError


INTERPOLATION_METHODS = {
    "nearest": cv2.INTER_NEAREST,
    "linear": cv2.INTER_LINEAR,
    "cubic": cv2.INTER_CUBIC,
    "area": cv2.INTER_AREA,
    "lanczos": cv2.INTER_LANCZOS4,
}


def resize_image(
    image_array: np.ndarray,
    width: int,
    height: int,
    interpolation: str = "area"
) -> np.ndarray:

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

    if (
        isinstance(width, bool)
        or not isinstance(width, int)
        or width <= 0
        or isinstance(height, bool)
        or not isinstance(height, int)
        or height <= 0
    ):
        raise SnapNoteError(
            "Width and height must be positive integers.",
            status_code=400
        )

    if interpolation not in INTERPOLATION_METHODS:
        raise SnapNoteError(
            "Unsupported interpolation method.",
            status_code=400
        )

    try:
        resized_image = cv2.resize(
            image_array,
            (width, height),
            interpolation=INTERPOLATION_METHODS[interpolation]
        )

        return np.ascontiguousarray(resized_image)

    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to resize image.",
            status_code=400
        ) from exc