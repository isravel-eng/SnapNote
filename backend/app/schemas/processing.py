from typing import Any

from pydantic import BaseModel, Field


class ImageUploadMetadata(BaseModel):
    """Canonical core image properties preserved across API and metadata contracts."""

    image_id: str
    original_filename: str
    format: str
    width: int
    height: int
    channels: int = 3
    size_bytes: int = Field(ge=0)


class OriginalImageMetadataSchema(BaseModel):
    """Detailed original upload properties."""

    image_id: str
    original_filename: str
    format: str
    extension: str
    width: int
    height: int
    channels: int = 3
    size_bytes: int = Field(ge=0)
    raw_image_size_bytes: int = Field(ge=0)


class OutputUrlsSchema(BaseModel):
    """API retrieval URLs for available image variants."""

    original: str | None = None
    rectified: str | None = None
    enhanced: str | None = None
    segmented: str | None = None
    compressed: str | None = None


class StageTimelineSchema(BaseModel):
    """Per-stage execution timeline entry."""

    sequence: int
    stage: str
    status: str
    started_at: str | None = None
    completed_at: str | None = None
    duration_ms: float | None = None
    error: str | None = None
    warning: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class PipelineTimelineSchema(BaseModel):
    """Request-level processing timeline."""

    uploaded_at: str
    processing_started_at: str
    processing_completed_at: str | None = None
    total_duration_ms: float
    stages: list[StageTimelineSchema] = Field(default_factory=list)


class ProcessingMetricsSchema(BaseModel):
    """Explicit image size, duration, geometry, and compression metrics."""

    input_size_bytes: int = Field(ge=0)
    raw_image_size_bytes: int = Field(ge=0)
    enhanced_raw_size_bytes: int = Field(ge=0)
    compressed_size_bytes: int = Field(ge=0)
    compression_ratio: float = Field(ge=0.0)
    space_savings_percent: float
    compression_ratio_vs_raw: float = Field(ge=0.0)
    compression_ratio_vs_input: float = Field(ge=0.0)
    space_savings_vs_raw_percent: float
    space_savings_vs_input_percent: float
    total_duration_ms: float = Field(ge=0.0)
    stage_durations_ms: dict[str, float] = Field(default_factory=dict)
    board_detected: bool
    rectification_applied: bool
    manual_correction: bool = False
    original_width: int = Field(ge=0)
    original_height: int = Field(ge=0)
    processed_width: int = Field(ge=0)
    processed_height: int = Field(ge=0)


class VariantMetadataSchema(BaseModel):
    """Persisted storage metadata for one image variant."""

    variant: str
    format: str
    media_type: str
    relative_path: str
    size_bytes: int = Field(ge=0)
    width: int = Field(ge=0)
    height: int = Field(ge=0)
    channels: int = Field(ge=1)


class PersistedImageMetadata(ImageUploadMetadata):
    """Validated structure stored inside metadata/{image_id}.json."""

    status: str = "completed"
    original: OriginalImageMetadataSchema | None = None
    variants: dict[str, VariantMetadataSchema] = Field(default_factory=dict)
    timeline: PipelineTimelineSchema | None = None
    metrics: ProcessingMetricsSchema | None = None
    stages: dict[str, dict[str, Any]] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    error: dict[str, Any] | None = None


class ImageUploadResponse(BaseModel):
    """Response returned after uploading and processing an image."""

    success: bool
    status: str
    processing_status: str
    image_id: str
    image: ImageUploadMetadata
    original: OriginalImageMetadataSchema
    outputs: OutputUrlsSchema
    timeline: PipelineTimelineSchema
    metrics: ProcessingMetricsSchema
    stages: dict[str, dict[str, Any]] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class ImageMetadataResponse(BaseModel):
    """Response returned when retrieving stored processing metadata."""

    success: bool
    status: str
    processing_status: str
    image_id: str
    image: ImageUploadMetadata
    original: OriginalImageMetadataSchema | None = None
    outputs: OutputUrlsSchema | None = None
    timeline: PipelineTimelineSchema | None = None
    metrics: ProcessingMetricsSchema | None = None
    stages: dict[str, dict[str, Any]] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    error: dict[str, Any] | None = None


class ImageDeleteResponse(BaseModel):
    """Response returned after deleting an image and all its artifacts."""

    success: bool
    status: str
    image_id: str
    message: str
