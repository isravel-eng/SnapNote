from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.pipeline.timeline import PipelineTimeline


@dataclass(frozen=True, slots=True)
class OriginalImageMetadata:
    """Metadata describing the uploaded original image."""

    image_id: str
    original_filename: str
    format: str
    extension: str
    width: int
    height: int
    channels: int
    size_bytes: int
    raw_image_size_bytes: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "image_id": self.image_id,
            "original_filename": self.original_filename,
            "format": self.format,
            "extension": self.extension,
            "width": self.width,
            "height": self.height,
            "channels": self.channels,
            "size_bytes": self.size_bytes,
            "raw_image_size_bytes": self.raw_image_size_bytes,
        }


@dataclass(frozen=True, slots=True)
class VariantArtifact:
    """Metadata describing a stored image variant."""

    variant: str
    format: str
    media_type: str
    relative_path: str
    size_bytes: int
    width: int
    height: int
    channels: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "variant": self.variant,
            "format": self.format,
            "media_type": self.media_type,
            "relative_path": self.relative_path,
            "size_bytes": self.size_bytes,
            "width": self.width,
            "height": self.height,
            "channels": self.channels,
        }


@dataclass(frozen=True, slots=True)
class PipelineMetrics:
    """Explicit processing and compression metrics."""

    input_size_bytes: int
    raw_image_size_bytes: int
    enhanced_raw_size_bytes: int
    compressed_size_bytes: int
    compression_ratio: float
    space_savings_percent: float
    compression_ratio_vs_raw: float
    compression_ratio_vs_input: float
    space_savings_vs_raw_percent: float
    space_savings_vs_input_percent: float
    total_duration_ms: float
    stage_durations_ms: dict[str, float]
    board_detected: bool
    rectification_applied: bool
    manual_correction: bool
    original_width: int
    original_height: int
    processed_width: int
    processed_height: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_size_bytes": self.input_size_bytes,
            "raw_image_size_bytes": self.raw_image_size_bytes,
            "enhanced_raw_size_bytes": self.enhanced_raw_size_bytes,
            "compressed_size_bytes": self.compressed_size_bytes,
            "compression_ratio": self.compression_ratio,
            "space_savings_percent": self.space_savings_percent,
            "compression_ratio_vs_raw": self.compression_ratio_vs_raw,
            "compression_ratio_vs_input": self.compression_ratio_vs_input,
            "space_savings_vs_raw_percent": self.space_savings_vs_raw_percent,
            "space_savings_vs_input_percent": self.space_savings_vs_input_percent,
            "total_duration_ms": self.total_duration_ms,
            "stage_durations_ms": self.stage_durations_ms,
            "board_detected": self.board_detected,
            "rectification_applied": self.rectification_applied,
            "manual_correction": self.manual_correction,
            "original_width": self.original_width,
            "original_height": self.original_height,
            "processed_width": self.processed_width,
            "processed_height": self.processed_height,
        }


@dataclass(frozen=True, slots=True)
class PipelineResult:
    """Structured output returned by run_pipeline()."""

    image_id: str
    status: str
    original: OriginalImageMetadata
    variants: dict[str, VariantArtifact]
    timeline: PipelineTimeline
    stage_metadata: dict[str, dict[str, Any]]
    metrics: PipelineMetrics
    warnings: list[str] = field(default_factory=list)
    rectified_image: np.ndarray | None = None
    enhanced_image: np.ndarray | None = None
    segmented_image: np.ndarray | None = None
    compressed_bytes: bytes = b""
    compressed_format: str = "JPEG"

    @property
    def image_array(self) -> np.ndarray | None:
        return self.enhanced_image

    @property
    def encoded_content(self) -> bytes:
        return self.compressed_bytes

    @property
    def image_format(self) -> str:
        return self.compressed_format

    @property
    def width(self) -> int:
        if self.enhanced_image is not None:
            return int(self.enhanced_image.shape[1])
        return self.original.width

    @property
    def height(self) -> int:
        if self.enhanced_image is not None:
            return int(self.enhanced_image.shape[0])
        return self.original.height

    @property
    def channels(self) -> int:
        if self.enhanced_image is not None:
            return int(self.enhanced_image.shape[2])
        return self.original.channels

    @property
    def size_bytes(self) -> int:
        return len(self.compressed_bytes)

    def to_metadata_dict(self) -> dict[str, Any]:
        """Serialize complete persisted metadata without absolute host paths."""
        return {
            "image_id": self.image_id,
            "original_filename": self.original.original_filename,
            "format": self.original.format,
            "width": self.original.width,
            "height": self.original.height,
            "channels": self.original.channels,
            "size_bytes": self.original.size_bytes,
            "status": self.status,
            "original": self.original.to_dict(),
            "variants": {
                name: artifact.to_dict()
                for name, artifact in self.variants.items()
            },
            "timeline": self.timeline.to_dict(),
            "metrics": self.metrics.to_dict(),
            "stages": self.stage_metadata,
            "warnings": list(self.warnings),
            "error": None,
        }
