
import numpy as np

from app.processing.compression._validation import (
    validate_image_array,
    validate_quality,
)
from app.processing.compression.result import CompressionResult
from app.processing.io.image_encoder import encode_image


def compress_jpeg(
    image_array: np.ndarray,
    quality: int = 90
) -> CompressionResult:
    """Compress an RGB image using JPEG."""

    validate_image_array(image_array)
    validate_quality(quality)

    content = encode_image(
        image_array,
        image_format="JPEG",
        quality=int(quality)
    )

    original_size = int(image_array.nbytes)
    compressed_size = len(content)

    return CompressionResult(
        content=content,
        image_format="JPEG",
        original_size_bytes=original_size,
        compressed_size_bytes=compressed_size,
        compression_ratio=original_size / compressed_size,
        space_savings_percent=(
            (1 - compressed_size / original_size) * 100
        ),
        quality=int(quality)
    )
