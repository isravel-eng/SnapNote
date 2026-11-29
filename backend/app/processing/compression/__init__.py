
from app.processing.compression.jpeg import compress_jpeg
from app.processing.compression.png import compress_png
from app.processing.compression.result import CompressionResult
from app.processing.compression.webp import compress_webp

__all__ = [
    "CompressionResult",
    "compress_jpeg",
    "compress_png",
    "compress_webp",
]
