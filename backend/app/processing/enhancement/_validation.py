
import numpy as np

from app.core.exceptions import SnapNoteError


def validate_image_array(image_array: np.ndarray) -> None:
    """Validate an RGB uint8 image array."""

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
