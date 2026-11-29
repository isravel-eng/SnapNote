import numpy as np

from app.processing._validation import validate_rgb_image


def validate_image_array(image_array: np.ndarray) -> None:
    """Validate an RGB uint8 image array."""
    validate_rgb_image(image_array)
