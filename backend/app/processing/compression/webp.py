
import numpy as np

from app.core.exceptions import SnapNoteError
from app.processing.compression._validation import (
    validate_image_array,
    validate_quality,
    validate_webp_method,
)
from app.processing.compression.result import CompressionResult
from app.processing.io.image_encoder import encode_image


def compress_webp(
    image_array: np.ndarray,
    quality: int = 90,
    lossless: bool = False,
    method: int = 4
) -> CompressionResult:
    """Compress an RGB image using lossy or lossless WebP."""

    validate_image_array(image_array)
    validate_quality(quality)
    validate_webp_method(method)

    if not isinstance(lossless, bool):
        raise SnapNoteError(
            "WebP lossless must be a boolean.",
            status_code=400
        )

    content = encode_image(
        image_array,
        image_format="WEBP",
        quality=int(quality),
        lossless=lossless,
        method=int(method)
    )

    original_size = int(image_array.nbytes)
    compressed_size = len(content)

    return CompressionResult(
        content=content,
        image_format="WEBP",
        original_size_bytes=original_size,
        compressed_size_bytes=compressed_size,
        compression_ratio=original_size / compressed_size,
        space_savings_percent=(
            (1 - compressed_size / original_size) * 100
        ),
        quality=int(quality),
        lossless=lossless,
        method=int(method)
    )
