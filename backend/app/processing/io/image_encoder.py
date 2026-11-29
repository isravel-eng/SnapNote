
from io import BytesIO

import numpy as np
from PIL import Image

from app.core.exceptions import SnapNoteError
from app.processing._validation import (
    validate_grayscale_mask,
    validate_rgb_image,
)


def encode_image(
    image_array: np.ndarray,
    image_format: str = "JPEG",
    quality: int = 90,
    compression_level: int = 6,
    lossless: bool = False,
    method: int = 4
) -> bytes:
    """Encode an RGB uint8 image into JPEG, PNG, or WebP."""

    image_array = validate_rgb_image(image_array)

    if (
        not isinstance(image_format, str)
        or image_format not in {"JPEG", "PNG", "WEBP"}
    ):
        raise SnapNoteError(
            "Unsupported output image format.",
            status_code=400
        )

    if (
        isinstance(quality, bool)
        or not isinstance(quality, (int, np.integer))
        or not 1 <= quality <= 100
    ):
        raise SnapNoteError(
            "Image quality must be an integer between 1 and 100.",
            status_code=400
        )

    if (
        isinstance(compression_level, bool)
        or not isinstance(compression_level, (int, np.integer))
        or not 0 <= compression_level <= 9
    ):
        raise SnapNoteError(
            "PNG compression level must be an integer between 0 and 9.",
            status_code=400
        )

    if not isinstance(lossless, bool):
        raise SnapNoteError(
            "WebP lossless must be a boolean.",
            status_code=400
        )

    if (
        isinstance(method, bool)
        or not isinstance(method, (int, np.integer))
        or not 0 <= method <= 6
    ):
        raise SnapNoteError(
            "WebP method must be an integer between 0 and 6.",
            status_code=400
        )

    try:
        image = Image.fromarray(image_array, mode="RGB")
        buffer = BytesIO()

        save_options = {}

        if image_format == "JPEG":
            save_options.update(
                quality=int(quality),
                optimize=True
            )

        elif image_format == "PNG":
            save_options["compress_level"] = int(compression_level)

        elif image_format == "WEBP":
            save_options.update(
                quality=int(quality),
                lossless=lossless,
                method=int(method)
            )

        image.save(
            buffer,
            format=image_format,
            **save_options
        )

        return buffer.getvalue()

    except (OSError, ValueError) as exc:
        raise SnapNoteError(
            f"Unable to encode image as {image_format}.",
            status_code=400
        ) from exc


def encode_grayscale_png(
    mask_array: np.ndarray,
    compression_level: int = 6
) -> bytes:
    """Encode a single-channel uint8 mask array (height, width) as lossless PNG."""
    mask_array = validate_grayscale_mask(mask_array)

    if (
        isinstance(compression_level, bool)
        or not isinstance(compression_level, (int, np.integer))
        or not 0 <= compression_level <= 9
    ):
        raise SnapNoteError(
            "PNG compression level must be an integer between 0 and 9.",
            status_code=400
        )

    try:
        image = Image.fromarray(mask_array, mode="L")
        buffer = BytesIO()
        image.save(
            buffer,
            format="PNG",
            compress_level=int(compression_level)
        )
        return buffer.getvalue()
    except (OSError, ValueError) as exc:
        raise SnapNoteError(
            "Unable to encode segmentation mask as PNG.",
            status_code=400
        ) from exc
