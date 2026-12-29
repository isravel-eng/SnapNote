"""Tests for refactored rectification, corner validation, EXIF and review analysis."""

from io import BytesIO

import cv2
import numpy as np
import pytest
from PIL import Image

from app.core.exceptions import SnapNoteError
from app.pipeline.review import analyze_image, render_rectified_preview
from app.processing.geometry.rectify import (
    compute_output_size,
    detect_board_corners,
    rectify_board,
    validate_corner_quad,
    warp_to_rectangle,
)


def _make_board_image(
    width: int = 400,
    height: int = 300,
    quad: list[list[int]] | None = None,
    label: str = "BOARD",
) -> np.ndarray:
    scene = np.full((height, width, 3), 40, dtype=np.uint8)
    if quad is None:
        quad = [
            [int(width * 0.12), int(height * 0.12)],
            [int(width * 0.88), int(height * 0.10)],
            [int(width * 0.90), int(height * 0.88)],
            [int(width * 0.10), int(height * 0.86)],
        ]
    pts = np.array(quad, dtype=np.int32)
    cv2.fillPoly(scene, [pts], (242, 242, 242))
    cv2.polylines(scene, [pts], True, (15, 15, 15), 3)
    cv2.putText(
        scene,
        label,
        (int(width * 0.25), int(height * 0.52)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        (25, 45, 200),
        2,
    )
    return scene


def _encode(img: np.ndarray, fmt: str = "JPEG", exif: bytes | None = None) -> bytes:
    buf = BytesIO()
    kwargs = {"format": fmt}
    if exif is not None:
        kwargs["exif"] = exif
    Image.fromarray(img, mode="RGB").save(buf, **kwargs)
    return buf.getvalue()


def test_detect_board_corners_landscape_and_golden_equivalence():
    scene = _make_board_image(440, 300)
    corners, meta = detect_board_corners(scene, allow_portrait=True)

    assert corners is not None
    assert corners.shape == (4, 2)
    assert meta["score"] > 0
    assert meta["area_ratio"] > 0.4
    assert meta["method"] == "canny_contour_quad"

    legacy_corners, _ = detect_board_corners(scene, allow_portrait=False)
    assert legacy_corners is not None
    warped_direct = warp_to_rectangle(scene, legacy_corners)
    warped_legacy, legacy_meta = rectify_board(scene)
    assert legacy_meta["board_detected"] is True
    assert np.array_equal(warped_direct, warped_legacy)


def test_detect_board_corners_supports_portrait_quadrilateral():
    # Portrait image (300 wide x 480 tall) with a tall portrait document inside
    scene = _make_board_image(
        width=300,
        height=480,
        quad=[[45, 40], [255, 48], [260, 435], [40, 428]],
        label="DOC",
    )
    # Collection detector finds portrait quadrilaterals
    corners, meta = detect_board_corners(scene, allow_portrait=True)
    assert corners is not None
    assert meta["score"] > 0
    out_w, out_h = compute_output_size(corners)
    assert out_h > out_w

    # Legacy rectify_board keeps landscape-only behaviour
    _, legacy_meta = rectify_board(scene)
    assert legacy_meta["board_detected"] is False


def test_detect_board_corners_uniform_image_returns_none():
    blank = np.full((240, 320, 3), 200, dtype=np.uint8)
    corners, meta = detect_board_corners(blank, allow_portrait=True)
    assert corners is None
    assert meta["score"] is None
    assert meta["area_ratio"] is None


@pytest.mark.parametrize(
    "corners,expected_code",
    [
        # Wrong count
        ([[10, 10], [200, 10], [200, 150]], "CORNER_COUNT_INVALID"),
        ([[10, 10], [200, 10], [200, 150], [10, 150], [50, 50]], "CORNER_COUNT_INVALID"),
        # Wrong shape
        ([[10, 10, 1], [200, 10], [200, 150], [10, 150]], "CORNER_SHAPE_INVALID"),
        # Non-finite / wrong types
        ([[float("nan"), 10], [200, 10], [200, 150], [10, 150]], "CORNER_NOT_FINITE"),
        ([[float("inf"), 10], [200, 10], [200, 150], [10, 150]], "CORNER_NOT_FINITE"),
        ([[True, 10], [200, 10], [200, 150], [10, 150]], "CORNER_NOT_FINITE"),
        ([["10", 10], [200, 10], [200, 150], [10, 150]], "CORNER_NOT_FINITE"),
        # Out of bounds
        ([[-1, 10], [200, 10], [200, 150], [10, 150]], "CORNER_OUT_OF_BOUNDS"),
        ([[10, 10], [601, 10], [200, 150], [10, 150]], "CORNER_OUT_OF_BOUNDS"),
        ([[10, 10], [200, 10], [200, 401], [10, 150]], "CORNER_OUT_OF_BOUNDS"),
        # Duplicate point
        ([[50, 50], [50, 50], [400, 300], [50, 300]], "CORNER_DUPLICATE"),
        # Too close
        ([[50, 50], [55, 50], [400, 300], [50, 300]], "CORNER_TOO_CLOSE"),
        # Collinear / degenerate
        ([[50, 50], [200, 50], [350, 50], [500, 50]], "CORNER_DEGENERATE"),
        # Counter-clockwise (TL, BL, BR, TR) -> wrong order, must not silently reorder
        ([[50, 50], [50, 350], [550, 350], [550, 50]], "CORNER_WRONG_ORDER"),
        # Rotated cyclic shift (TR, BR, BL, TL) -> wrong order
        ([[550, 50], [550, 350], [50, 350], [50, 50]], "CORNER_WRONG_ORDER"),
        # 180-deg shift (BR, BL, TL, TR) -> wrong order
        ([[550, 350], [50, 350], [50, 50], [550, 50]], "CORNER_WRONG_ORDER"),
        # Bow-tie / self-intersecting (TL, BR, TR, BL)
        ([[50, 50], [550, 350], [550, 50], [50, 350]], "CORNER_NOT_CONVEX"),
        # Concave quadrilateral
        ([[50, 50], [550, 50], [550, 350], [300, 110]], "CORNER_NOT_CONVEX"),
        # Area too small (< 1% of 600x400 = 2400 px^2)
        ([[50, 50], [90, 50], [90, 90], [50, 90]], "CORNER_AREA_TOO_SMALL"),
        # Extreme acute angle (< 25 deg)
        ([[20, 200], [580, 50], [520, 150], [140, 190]], "CORNER_ANGLE_INVALID"),
    ],
)
def test_validate_corner_quad_rejects_invalid_inputs(corners, expected_code):
    with pytest.raises(SnapNoteError) as exc_info:
        validate_corner_quad(corners, width=600, height=400)
    assert exc_info.value.status_code == 400
    assert exc_info.value.code == expected_code


def test_validate_corner_quad_rejects_sliver_aspect_ratio():
    # Large image so area >= 1% and edge >= 20px, but aspect ratio > 20:1
    with pytest.raises(SnapNoteError) as exc_info:
        validate_corner_quad(
            [[0, 100], [2000, 100], [2000, 150], [0, 150]],
            width=2000,
            height=200,
        )
    assert exc_info.value.code == "CORNER_SLIVER"


def test_validate_corner_quad_normalized_matches_decoded_pixels():
    px = validate_corner_quad(
        [[60, 40], [540, 40], [540, 360], [60, 360]],
        width=600,
        height=400,
        coordinate_space="decoded_pixels",
    )
    norm = validate_corner_quad(
        [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]],
        width=600,
        height=400,
        coordinate_space="normalized",
    )
    assert np.allclose(px, norm, atol=0.01)

    with pytest.raises(SnapNoteError) as exc_info:
        validate_corner_quad(
            [[0.0, 0.0], [1.1, 0.0], [1.0, 1.0], [0.0, 1.0]],
            width=600,
            height=400,
            coordinate_space="normalized",
        )
    assert exc_info.value.code == "CORNER_OUT_OF_BOUNDS"


def test_analyze_image_handles_exif_orientation_and_portrait_fallback():
    # Raw pixels are 400x260 with Orientation=6 (90 CW -> upright is 260x400)
    raw = _make_board_image(
        width=400,
        height=260,
        quad=[[40, 30], [360, 30], [360, 230], [40, 230]],
    )
    # Paint a distinctive red square at raw top-left (which after 90 CW becomes upright top-right)
    raw[0:40, 0:40] = (255, 0, 0)

    exif = Image.Exif()
    exif[274] = 6  # Orientation = Rotate 90 CW
    payload = _encode(raw, "JPEG", exif=exif.tobytes())

    analysis = analyze_image(payload, "rotated.jpg", "a" * 32)
    assert analysis.original.width == 260
    assert analysis.original.height == 400
    assert analysis.review_width == 260
    assert analysis.review_height == 400
    assert analysis.detection["status"] == "detected"

    # Verify the review JPEG is upright (no EXIF tag, red corner at top-right)
    with Image.open(BytesIO(analysis.review_jpeg)) as review_img:
        assert review_img.size == (260, 400)
        top_right_px = review_img.getpixel((245, 15))
        assert top_right_px[0] > 180 and top_right_px[1] < 80


def test_analyze_image_detection_failure_and_exception_fallback(monkeypatch):
    blank = _encode(np.full((240, 320, 3), 210, dtype=np.uint8), "PNG")
    analysis = analyze_image(blank, "blank.png", "b" * 32)
    assert analysis.detection["status"] == "not_detected"
    assert analysis.detection["detected_corners"] is None
    assert analysis.detection["suggested_corners"] == [
        [0.0, 0.0],
        [320.0, 0.0],
        [320.0, 240.0],
        [0.0, 240.0],
    ]
    assert analysis.detection["suggested_corners_source"] == "full_frame_default"
    assert analysis.detection["requires_manual_adjustment"] is True

    import app.pipeline.review as review_mod

    monkeypatch.setattr(
        review_mod,
        "detect_board_corners",
        lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    errored = analyze_image(blank, "err.png", "c" * 32)
    assert errored.detection["status"] == "error"
    assert errored.detection["suggested_corners_source"] == "full_frame_default"
    assert errored.warnings


def test_render_rectified_preview_respects_max_edge_and_reports_final_size():
    scene = _make_board_image(800, 600)
    analysis = analyze_image(_encode(scene, "JPEG"), "board.jpg", "d" * 32)
    corners = np.array(
        [[100.0, 80.0], [700.0, 80.0], [700.0, 520.0], [100.0, 520.0]],
        dtype=np.float32,
    )
    preview_bytes, dims = render_rectified_preview(
        analysis.review_jpeg,
        corners,
        (800, 600),
        max_edge=300,
    )
    assert dims["final_width"] == 600
    assert dims["final_height"] == 440
    assert max(dims["preview_width"], dims["preview_height"]) == 300
    with Image.open(BytesIO(preview_bytes)) as img:
        assert img.size == (dims["preview_width"], dims["preview_height"])
