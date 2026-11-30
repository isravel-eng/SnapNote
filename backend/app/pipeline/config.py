
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class OperationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ResizeConfig(OperationConfig):
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    interpolation: Literal[
        "nearest", "linear", "cubic", "area", "lanczos"
    ] = "area"


class RotateConfig(OperationConfig):
    angle: float
    expand: bool = True
    interpolation: Literal[
        "nearest", "linear", "cubic", "lanczos"
    ] = "linear"
    fill_color: tuple[int, int, int] = (0, 0, 0)


class CropConfig(OperationConfig):
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(ge=1)
    height: int = Field(ge=1)


class BrightnessContrastConfig(OperationConfig):
    brightness: float = Field(default=0.0, ge=-255, le=255)
    contrast: float = Field(default=1.0, ge=0, le=5)


class SharpenConfig(OperationConfig):
    strength: float = Field(default=1.0, ge=0, le=5)


class DenoiseConfig(OperationConfig):
    strength: float = Field(default=10.0, ge=0, le=100)
    color_strength: float | None = Field(default=None, ge=0, le=100)
    template_window_size: int = Field(default=7, ge=3)
    search_window_size: int = Field(default=21, ge=5)

    @model_validator(mode="after")
    def validate_windows(self):
        if self.template_window_size % 2 == 0:
            raise ValueError(
                "template_window_size must be odd."
            )

        if self.search_window_size % 2 == 0:
            raise ValueError(
                "search_window_size must be odd."
            )

        if self.search_window_size <= self.template_window_size:
            raise ValueError(
                "search_window_size must exceed template_window_size."
            )

        return self


class SegmentationConfig(OperationConfig):
    mode: Literal["threshold", "otsu", "adaptive"] = "threshold"
    threshold: int = Field(default=127, ge=0, le=255)
    max_value: int = Field(default=255, ge=1, le=255)
    threshold_type: Literal["binary", "binary_inv"] = "binary"
    adaptive_method: Literal["mean", "gaussian"] = "gaussian"
    block_size: int = Field(default=11, ge=3)
    c: float = 2.0

    @model_validator(mode="after")
    def validate_adaptive_settings(self):
        if self.block_size % 2 == 0:
            raise ValueError("block_size must be odd.")

        return self


class PipelineConfig(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True
    )

    # Geometry
    resize: ResizeConfig | None = None
    rotate: RotateConfig | None = None
    crop: CropConfig | None = None

    # Enhancement
    brightness_contrast: BrightnessContrastConfig | None = None
    sharpen: SharpenConfig | None = None
    denoise: DenoiseConfig | None = None

    # Optional segmentation
    segmentation: SegmentationConfig | None = None

    # Compression
    image_format: Literal["JPEG", "PNG", "WEBP"] = "JPEG"
    quality: int = Field(default=90, ge=1, le=100)
    png_compression_level: int = Field(default=6, ge=0, le=9)
    webp_lossless: bool = False
    webp_method: int = Field(default=4, ge=0, le=6)
