from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.processing import (
    OriginalImageMetadataSchema,
    OutputUrlsSchema,
    PipelineTimelineSchema,
    ProcessingMetricsSchema,
)


CoordinateSpace = Literal["decoded_pixels", "normalized"]


# ------------------------------------------------------------------ requests


class CollectionOptionsRequest(BaseModel):
    """Processing options fixed for a whole collection (validated by build_pipeline_config)."""

    model_config = ConfigDict(extra="forbid")

    enable_segmentation: bool | None = None
    output_format: str | None = None
    compression_quality: int | None = None


class CreateCollectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=100)
    options: CollectionOptionsRequest | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    coordinate_space: CoordinateSpace = "decoded_pixels"
    # Raw values are validated by validate_corner_quad() so it can return
    # precise machine-readable CORNER_* error codes.
    corners: list[Any]


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    coordinate_space: CoordinateSpace = "decoded_pixels"
    corners: list[Any] | None = None
    use_detected_corners: bool = False
    expected_review_revision: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _exactly_one_corner_source(self) -> "ApprovalRequest":
        has_corners = self.corners is not None
        if has_corners == self.use_detected_corners:
            raise ValueError(
                "Provide either 'corners' or 'use_detected_corners': true, not both or neither."
            )
        return self


class FinalizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int | None = Field(default=None, ge=0)
    # v1 supports only "error": undecided images are never auto-approved or auto-rejected.
    unreviewed_policy: Literal["error"] = "error"


class ProcessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    retry_failed: bool = False
    expected_revision: int | None = Field(default=None, ge=0)


# ----------------------------------------------------------------- responses


class CountsSchema(BaseModel):
    uploaded: int
    in_review: int
    approved: int
    rejected: int
    queued: int
    processing: int
    completed: int
    failed: int


class ReviewProgressSchema(BaseModel):
    reviewed: int
    total: int
    label: str
    all_reviewed: bool


class ProcessingProgressSchema(BaseModel):
    """in_flight is always queued + processing; both are also exposed separately."""

    total: int
    queued: int
    processing: int
    in_flight: int
    completed: int
    failed: int
    percent: float
    finished: bool


class ExportExclusionSchema(BaseModel):
    image_id: str
    upload_index: int
    original_filename: str
    reason: str


class ExportInfoSchema(BaseModel):
    pptx_available: bool
    pptx_url: str | None = None
    slide_count: int
    partial: bool
    excluded: list[ExportExclusionSchema] = Field(default_factory=list)


class ImageErrorSchema(BaseModel):
    stage: str
    message: str
    code: str | None = None


class ImageViewSchema(BaseModel):
    image_id: str
    upload_index: int
    display_position: int | None = None
    client_upload_id: str | None = None
    original_filename: str
    review_status: str
    processing_status: str
    review_revision: int
    manual_corners_used: bool
    original: OriginalImageMetadataSchema | None = None
    review: dict[str, Any] | None = None
    variants: list[str] = Field(default_factory=list)
    outputs: OutputUrlsSchema
    thumbnail_url: str | None = None
    metrics: ProcessingMetricsSchema | None = None
    warnings: list[str] = Field(default_factory=list)
    error: ImageErrorSchema | None = None
    timeline: PipelineTimelineSchema | None = None
    stages: dict[str, dict[str, Any]] | None = None


class CollectionViewSchema(BaseModel):
    success: bool = True
    collection_id: str
    name: str | None = None
    status: str
    revision: int
    created_at: str
    updated_at: str
    finalized_at: str | None = None
    processing_started_at: str | None = None
    processing_completed_at: str | None = None
    options: dict[str, Any]
    counts: CountsSchema
    review_progress: ReviewProgressSchema
    processing_progress: ProcessingProgressSchema
    export: ExportInfoSchema
    images: list[ImageViewSchema]
    idempotent_replay: bool | None = None


class ImageProgressSchema(BaseModel):
    image_id: str
    upload_index: int
    review_status: str
    processing_status: str
    error: ImageErrorSchema | None = None


class ProgressResponseSchema(BaseModel):
    success: bool = True
    collection_id: str
    status: str
    revision: int
    review_progress: ReviewProgressSchema
    processing_progress: ProcessingProgressSchema
    counts: CountsSchema
    images: list[ImageProgressSchema]


class UploadErrorSchema(BaseModel):
    code: str
    message: str
    status_code: int


class UploadResultSchema(BaseModel):
    index: int
    client_upload_id: str | None = None
    filename: str
    status: Literal["accepted", "duplicate", "rejected"]
    image: ImageViewSchema | None = None
    error: UploadErrorSchema | None = None


class UploadResponseSchema(BaseModel):
    success: bool = True
    collection_id: str
    revision: int
    results: list[UploadResultSchema]
    counts: CountsSchema
    review_progress: ReviewProgressSchema


class ImageDetailResponseSchema(BaseModel):
    success: bool = True
    image: ImageViewSchema


class ApprovalResponseSchema(BaseModel):
    success: bool = True
    idempotent_replay: bool
    collection_revision: int
    image: ImageViewSchema
    counts: CountsSchema
    review_progress: ReviewProgressSchema


class RejectResponseSchema(BaseModel):
    success: bool = True
    image_id: str
    review_status: str
    collection_revision: int
    counts: CountsSchema
    review_progress: ReviewProgressSchema


class ProcessResponseSchema(BaseModel):
    success: bool = True
    collection_id: str
    status: str
    revision: int
    processing_progress: ProcessingProgressSchema
    counts: CountsSchema
    progress_url: str


class CollectionDeleteResponseSchema(BaseModel):
    success: bool = True
    status: str
    collection_id: str
    deleted_images: int
    message: str
