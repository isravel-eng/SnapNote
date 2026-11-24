
from io import BytesIO

import numpy as np
from PIL import Image

from app.core.exceptions import SnapNoteError


def encode_image(
    image_array: np.ndarray,
    image_format: str = "JPEG",
    quality: int = 90
) -> bytes:

    if not isinstance(image_array, np.ndarray):
        raise SnapNoteError("Expected a NumPy image array.")

    if (
        image_array.dtype != np.uint8
        or image_array.ndim != 3
        or image_array.shape[2] != 3
    ):
        raise SnapNoteError(
            "Expected an RGB uint8 image array."
        )

    if image_format not in {"JPEG", "PNG", "WEBP"}:
        raise SnapNoteError("Unsupported output image format.")

    if not 1 <= quality <= 100:
        raise SnapNoteError("Image quality must be between 1 and 100.")

    image = Image.fromarray(image_array, mode="RGB")

    buffer = BytesIO()

    save_options = {}

    if image_format in {"JPEG", "WEBP"}:
        save_options["quality"] = quality

    if image_format == "JPEG":
        save_options["optimize"] = True

    image.save(
        buffer,
        format=image_format,
        **save_options
    )

    return buffer.getvalue()
