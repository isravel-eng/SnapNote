from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ProcessedImageMetadata(BaseModel):
    image_id: str
    format: Literal["JPEG", "PNG", "WEBP"]
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    channels: int = Field(default=3, ge=1)
    size_bytes: int = Field(ge=0)
    original_size_bytes: int = Field(ge=0)
    size_reduction_percent: float
    config: dict[str, Any]
    processed_at: datetime
    download_url: str


class ImageProcessingResponse(BaseModel):
    success: bool
    status: str
    image: ProcessedImageMetadata
