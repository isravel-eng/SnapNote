from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PipelineConfig(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True
    )

    image_format: Literal["JPEG", "PNG", "WEBP"] = "JPEG"

    quality: int = Field(
        default=90,
        ge=1,
        le=100
    )