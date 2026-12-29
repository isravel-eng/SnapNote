import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


CornerPoint = tuple[float, float]
BoardCorners = tuple[CornerPoint, CornerPoint, CornerPoint, CornerPoint]


class PipelineConfig(BaseModel):
    """Immutable, validated configuration for the SnapNote processing pipeline."""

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

    enable_segmentation: bool = True

    segmentation_method: Literal["adaptive", "otsu", "global"] = "adaptive"

    png_compression_level: int = Field(
        default=6,
        ge=0,
        le=9
    )

    webp_lossless: bool = False

    webp_method: int = Field(
        default=4,
        ge=0,
        le=6
    )

    manual_corners: BoardCorners | None = None

    # Collection workflow: approved corners are already strictly validated and
    # ordered TL, TR, BR, BL; they must not be silently reordered.
    strict_corners: bool = False

    # False when the user accepted the auto-detected corners unchanged, so the
    # recorded manual_correction flag reflects what the user actually did.
    corners_user_adjusted: bool = True

    @field_validator("manual_corners")
    @classmethod
    def _validate_finite_corners(
        cls,
        value: BoardCorners | None
    ) -> BoardCorners | None:
        if value is None:
            return None
        for x, y in value:
            if not (math.isfinite(x) and math.isfinite(y)):
                raise ValueError("Manual corner coordinates must be finite numbers.")
        return value
