
import numpy as np

from app.processing.compression._validation import (
    validate_image_array,
    validate_png_compression_level,
)
from app.processing.compression.result import CompressionResult
from app.processing.io.image_encoder import encode_image


def compress_png(
    image_array: np.ndarray,
    compression_level: int = 6
) -> CompressionResult:
    """Compress an RGB image using lossless PNG encoding."""

    validate_image_array(image_array)
    validate_png_compression_level(compression_level)

    content = encode_image(
        image_array,
        image_format="PNG",
        compression_level=int(compression_level)
    )

    original_size = int(image_array.nbytes)
    compressed_size = len(content)

    return CompressionResult(
        content=content,
        image_format="PNG",
        original_size_bytes=original_size,
        compressed_size_bytes=compressed_size,
        compression_ratio=original_size / compressed_size,
        space_savings_percent=(
            (1 - compressed_size / original_size) * 100
        ),
        compression_level=int(compression_level)
    )
