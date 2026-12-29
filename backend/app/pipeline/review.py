"""Review-phase orchestration: image analysis and stateless rectified previews.

This module coordinates existing CV modules; it contains no image algorithms.
Analysis runs at upload time (decode, corner detection, upright review image).
It never runs enhancement, segmentation or compression.
"""

import logging
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.core.config import settings
from app.core.constants import FORMAT_EXTENSIONS
from app.core.exceptions import SnapNoteError
from app.pipeline.orchestrator import _sanitize_filename
from app.pipeline.result import OriginalImageMetadata
from app.pipeline.timeline import format_utc, utc_now
from app.processing._validation import validate_rgb_image
from app.processing.geometry.rectify import (
    compute_output_size,
    detect_board_corners,
    validate_corner_quad,
    warp_to_rectangle,
)
from app.processing.geometry.resize import resize_image
from app.processing.io.image_encoder import encode_image
from app.processing.io.image_loader import decode_image
from app.utils.validators import validate_upload_size


logger = logging.getLogger(__name__)

ANALYSIS_REVISION = 1
PREVIEW_JPEG_QUALITY = 85


@dataclass(frozen=True, slots=True)
class ReviewAnalysis:
    """Outcome of analysing one uploaded image for review."""

    original: OriginalImageMetadata
    review_jpeg: bytes
    review_width: int
    review_height: int
    scale: float
    detection: dict[str, Any]
    timings_ms: dict[str, float]
    analyzed_at: str
    warnings: list[str] = field(default_factory=list)


def _round_corners(corners: np.ndarray | list[list[float]]) -> list[list[float]]:
    return [[round(float(x), 2), round(float(y), 2)] for x, y in corners]


def _elapsed_ms(start_ns: int) -> float:
    return round(max(0, time.perf_counter_ns() - start_ns) / 1_000_000.0, 3)


def _full_frame(width: int, height: int) -> list[list[float]]:
    return [
        [0.0, 0.0],
        [float(width), 0.0],
        [float(width), float(height)],
        [0.0, float(height)],
    ]


def _build_detection(decoded_rgb: np.ndarray) -> tuple[dict[str, Any], list[str]]:
    """Detect corners; any detector failure degrades to a manual-fallback result."""
    height, width = decoded_rgb.shape[:2]
    warnings: list[str] = []
    detection: dict[str, Any] = {
        "status": "not_detected",
        "board_detected": False,
        "method": "canny_contour_quad",
        "detector_version": None,
        "score": None,
        "area_ratio": None,
        "confidence": "none",
        "warning": None,
        "detected_corners": None,
        "suggested_corners": _full_frame(width, height),
        "suggested_corners_source": "full_frame_default",
        "requires_manual_adjustment": True,
    }

    try:
        corners, meta = detect_board_corners(decoded_rgb, allow_portrait=True)
        detection["method"] = meta["method"]
        detection["detector_version"] = meta["detector_version"]
        if corners is None:
            detection["warning"] = (
                "Automatic board boundary detection did not find a reliable "
                "four-corner board; original image retained."
            )
        else:
            try:
                valid = validate_corner_quad(corners.tolist(), width, height)
            except SnapNoteError as exc:
                detection["warning"] = (
                    "Detected quadrilateral failed validation and was discarded: "
                    f"{exc.message}"
                )
            else:
                detected = _round_corners(valid)
                area_ratio = meta["area_ratio"]
                low = (
                    area_ratio is not None
                    and area_ratio < float(settings.DETECTION_LOW_CONFIDENCE_AREA_RATIO)
                )
                detection.update({
                    "status": "detected",
                    "board_detected": True,
                    "score": meta["score"],
                    "area_ratio": area_ratio,
                    "confidence": "low" if low else "high",
                    "detected_corners": detected,
                    "suggested_corners": detected,
                    "suggested_corners_source": "auto_detected",
                    "requires_manual_adjustment": bool(low),
                })
    except Exception as exc:  # detector failures must never block registration
        logger.warning("Corner detection failed during analysis: %s", exc)
        detection["status"] = "error"
        detection["warning"] = "Automatic corner detection failed; adjust the corners manually."

    if detection["warning"]:
        warnings.append(str(detection["warning"]))
    return detection, warnings


def analyze_image(content: bytes, filename: str, image_id: str) -> ReviewAnalysis:
    """Decode an upload, detect corners and build the upright review image."""
    validate_upload_size(content)

    total_start = time.perf_counter_ns()
    timings: dict[str, float] = {}

    start = time.perf_counter_ns()
    decoded_rgb, image_format = decode_image(content)
    decoded_rgb = validate_rgb_image(decoded_rgb, require_contiguous=True, check_limits=True)
    timings["decode"] = _elapsed_ms(start)

    height, width, channels = decoded_rgb.shape
    original = OriginalImageMetadata(
        image_id=image_id,
        original_filename=_sanitize_filename(filename),
        format=image_format,
        extension=FORMAT_EXTENSIONS[image_format],
        width=int(width),
        height=int(height),
        channels=int(channels),
        size_bytes=len(content),
        raw_image_size_bytes=int(decoded_rgb.nbytes),
    )

    start = time.perf_counter_ns()
    detection, warnings = _build_detection(decoded_rgb)
    timings["detection"] = _elapsed_ms(start)

    start = time.perf_counter_ns()
    longest = max(width, height)
    max_edge = int(settings.REVIEW_IMAGE_MAX_EDGE)
    if longest > max_edge:
        factor = max_edge / float(longest)
        review_width = max(1, int(round(width * factor)))
        review_height = max(1, int(round(height * factor)))
        review_rgb = resize_image(decoded_rgb, review_width, review_height, "area")
    else:
        review_width, review_height = int(width), int(height)
        review_rgb = decoded_rgb
    review_jpeg = encode_image(
        review_rgb,
        image_format="JPEG",
        quality=int(settings.REVIEW_IMAGE_JPEG_QUALITY),
    )
    timings["review_image"] = _elapsed_ms(start)
    timings["total"] = _elapsed_ms(total_start)

    return ReviewAnalysis(
        original=original,
        review_jpeg=review_jpeg,
        review_width=review_width,
        review_height=review_height,
        scale=review_width / float(width),
        detection=detection,
        timings_ms=timings,
        analyzed_at=format_utc(utc_now()) or "",
        warnings=warnings,
    )


def render_rectified_preview(
    review_jpeg: bytes,
    corners_decoded: np.ndarray,
    decoded_size: tuple[int, int],
    max_edge: int,
) -> tuple[bytes, dict[str, int]]:
    """Render a rectified preview from the cached review image (stateless).

    ``corners_decoded`` are validated TL, TR, BR, BL points in decoded pixels.
    Nothing is stored; enhancement, segmentation and compression never run.
    """
    review_rgb, _ = decode_image(review_jpeg)
    review_height, review_width = review_rgb.shape[:2]
    decoded_width, decoded_height = decoded_size

    scale = np.array(
        [review_width / float(decoded_width), review_height / float(decoded_height)],
        dtype=np.float64,
    )
    scaled = np.asarray(corners_decoded, dtype=np.float64) * scale
    scaled[:, 0] = np.clip(scaled[:, 0], 0.0, float(review_width))
    scaled[:, 1] = np.clip(scaled[:, 1], 0.0, float(review_height))

    warped = warp_to_rectangle(review_rgb, scaled.astype(np.float32))
    warped_height, warped_width = warped.shape[:2]
    longest = max(warped_width, warped_height)
    if longest > max_edge:
        factor = max_edge / float(longest)
        warped = resize_image(
            warped,
            max(1, int(round(warped_width * factor))),
            max(1, int(round(warped_height * factor))),
            "area",
        )

    preview_height, preview_width = warped.shape[:2]
    final_width, final_height = compute_output_size(corners_decoded)
    preview_jpeg = encode_image(warped, image_format="JPEG", quality=PREVIEW_JPEG_QUALITY)
    return preview_jpeg, {
        "preview_width": int(preview_width),
        "preview_height": int(preview_height),
        "final_width": int(final_width),
        "final_height": int(final_height),
    }
