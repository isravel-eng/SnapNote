
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CompressionResult:
    """Metadata and encoded content produced by image compression."""

    content: bytes
    image_format: str
    original_size_bytes: int
    compressed_size_bytes: int
    compression_ratio: float
    space_savings_percent: float
    quality: int | None = None
    compression_level: int | None = None
    lossless: bool | None = None
    method: int | None = None
