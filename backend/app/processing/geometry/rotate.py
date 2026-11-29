import math

import cv2
import numpy as np

from app.core.exceptions import SnapNoteError


INTERPOLATION_METHODS = {
    "nearest": cv2.INTER_NEAREST,
    "linear": cv2.INTER_LINEAR,
    "cubic": cv2.INTER_CUBIC,
    "lanczos": cv2.INTER_LANCZOS4,
}


def rotate_image(
    image_array: np.ndarray,
    angle: float,
    expand: bool = True,
    interpolation: str = "linear",
    fill_color: tuple[int, int, int] = (0, 0, 0)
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
        isinstance(angle, bool)
        or not isinstance(angle, (int, float, np.integer, np.floating))
        or not math.isfinite(angle)
    ):
        raise SnapNoteError(
            "Rotation angle must be a finite number.",
            status_code=400
        )

    if not isinstance(expand, bool):
        raise SnapNoteError(
            "Expand must be a boolean.",
            status_code=400
        )

    if interpolation not in INTERPOLATION_METHODS:
        raise SnapNoteError(
            "Unsupported interpolation method.",
            status_code=400
        )

    if (
        not isinstance(fill_color, tuple)
        or len(fill_color) != 3
        or any(
            isinstance(value, bool)
            or not isinstance(value, int)
            or not 0 <= value <= 255
            for value in fill_color
        )
    ):
        raise SnapNoteError(
            "Fill color must be a tuple of three integers between 0 and 255.",
            status_code=400
        )

    height, width = image_array.shape[:2]

    center = (width / 2.0, height / 2.0)

    try:
        rotation_matrix = cv2.getRotationMatrix2D(
            center,
            float(angle),
            1.0
        )

        if expand:
            radians = math.radians(float(angle))
            cosine = abs(math.cos(radians))
            sine = abs(math.sin(radians))

            new_width = max(
                1,
                int(math.ceil(height * sine + width * cosine - 1e-10))
            )

            new_height = max(
                1,
                int(math.ceil(height * cosine + width * sine - 1e-10))
            )

            rotation_matrix[0, 2] += (
                new_width / 2.0 - center[0]
            )

            rotation_matrix[1, 2] += (
                new_height / 2.0 - center[1]
            )

        else:
            new_width = width
            new_height = height

        rotated_image = cv2.warpAffine(
            image_array,
            rotation_matrix,
            (new_width, new_height),
            flags=INTERPOLATION_METHODS[interpolation],
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=fill_color
        )

        return np.ascontiguousarray(rotated_image)

    except cv2.error as exc:
        raise SnapNoteError(
            "Unable to rotate image.",
            status_code=400
        ) from exc