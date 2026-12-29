from pathlib import Path

import cv2
import numpy as np
import pytest

from app.core.exceptions import SnapNoteError
from app.processing.enhancement import (
    apply_clahe_lab,
    bilateral_denoise,
    boost_saturation,
    enhance_image,
    unsharp_mask,
)
from app.processing.geometry import order_points, rectify_board
from app.processing.io.image_loader import decode_image
from app.processing.segmentation import apply_morphology, segment_and_clean


def _make_synthetic_board_scene() -> np.ndarray:
    """Create a synthetic RGB classroom scene with a tilted bright whiteboard."""
    scene = np.full((300, 440, 3), 50, dtype=np.uint8)
    board_pts = np.array([[60, 45], [380, 35], [395, 255], [45, 245]], dtype=np.int32)
    cv2.fillPoly(scene, [board_pts], (240, 240, 240))
    cv2.polylines(scene, [board_pts], True, (20, 20, 20), 3)
    cv2.putText(
        scene,
        "E=mc^2",
        (130, 155),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.1,
        (20, 40, 180),
        3,
    )
    return scene


def test_order_points_orders_tl_tr_br_bl():
    shuffled = np.array(
        [[300, 200], [10, 20], [20, 210], [310, 15]],
        dtype=np.float32,
    )
    ordered = order_points(shuffled)

    assert ordered.shape == (4, 2)
    np.testing.assert_allclose(ordered[0], [10, 20])
    np.testing.assert_allclose(ordered[1], [310, 15])
    np.testing.assert_allclose(ordered[2], [300, 200])
    np.testing.assert_allclose(ordered[3], [20, 210])


def test_rectify_board_detects_and_warps_synthetic_board():
    scene = _make_synthetic_board_scene()
    rectified, meta = rectify_board(scene)

    assert rectified.dtype == np.uint8
    assert rectified.ndim == 3
    assert rectified.shape[2] == 3
    assert rectified.flags["C_CONTIGUOUS"]
    assert meta["board_detected"] is True
    assert meta["rectification_applied"] is True
    assert meta["manual_correction"] is False
    assert len(meta["corners"]) == 4
    assert meta["warning"] is None
    assert rectified.shape[1] > rectified.shape[0]


def test_rectify_board_real_sample_if_available():
    sample_path = Path(__file__).resolve().parents[2] / "Snapnote" / "img5.jpeg"
    if not sample_path.is_file():
        pytest.skip("Repository sample img5.jpeg not present")

    rgb, _ = decode_image(sample_path.read_bytes())
    rectified, meta = rectify_board(rgb)

    assert meta["board_detected"] is True
    assert meta["rectification_applied"] is True
    assert rectified.shape == (572, 860, 3)


def test_rectify_board_no_board_fallback_retains_original():
    blank = np.full((180, 240, 3), 210, dtype=np.uint8)
    rectified, meta = rectify_board(blank)

    assert meta["board_detected"] is False
    assert meta["rectification_applied"] is False
    assert meta["manual_correction"] is False
    assert meta["corners"] is None
    assert meta["warning"] is not None
    np.testing.assert_array_equal(rectified, blank)
    assert rectified is not blank


def test_rectify_board_manual_corners_and_validation():
    scene = _make_synthetic_board_scene()
    manual = [[60, 45], [380, 35], [395, 255], [45, 245]]
    rectified, meta = rectify_board(scene, manual_corners=manual)

    assert meta["board_detected"] is True
    assert meta["rectification_applied"] is True
    assert meta["manual_correction"] is True
    assert meta["corners"] == [[60.0, 45.0], [380.0, 35.0], [395.0, 255.0], [45.0, 245.0]]
    assert rectified.shape[0] >= 200
    assert rectified.shape[1] >= 300

    with pytest.raises(SnapNoteError):
        rectify_board(scene, manual_corners=[[0, 0], [10, 0], [20, 0]])  # only 3 points

    with pytest.raises(SnapNoteError):
        rectify_board(scene, manual_corners=[[0, 0], [10, 0], [20, 0], [30, 0]])  # collinear

    with pytest.raises(SnapNoteError):
        rectify_board(scene, manual_corners=[[-5, 0], [100, 0], [100, 100], [0, 100]])


def test_enhancement_primitives_and_enhance_image():
    scene = _make_synthetic_board_scene()

    clahe = apply_clahe_lab(scene)
    denoised = bilateral_denoise(clahe)
    sharpened = unsharp_mask(denoised)
    saturated = boost_saturation(sharpened)
    for out in (clahe, denoised, sharpened, saturated):
        assert out.shape == scene.shape
        assert out.dtype == np.uint8
        assert out.flags["C_CONTIGUOUS"]

    enhanced, meta = enhance_image(scene)
    assert enhanced.shape == scene.shape
    assert enhanced.dtype == np.uint8
    assert enhanced.flags["C_CONTIGUOUS"]
    assert meta["enhancement_applied"] is True
    assert meta["operations_applied"] == [
        "clahe_lab",
        "bilateral_denoise",
        "unsharp_mask",
        "hsv_saturation_boost",
    ]
    assert meta["parameters"]["fft_filtering"] == "documented_optional_not_applied"
    assert meta["warning"] is None


def test_enhance_image_skips_uniform_image_with_warning():
    uniform = np.full((64, 64, 3), 120, dtype=np.uint8)
    enhanced, meta = enhance_image(uniform)

    np.testing.assert_array_equal(enhanced, uniform)
    assert meta["enhancement_applied"] is False
    assert meta["operations_applied"] == []
    assert meta["warning"] is not None


@pytest.mark.parametrize("method", ["adaptive", "otsu", "global"])
@pytest.mark.parametrize("morph_op", ["none", "open", "close", "erode", "dilate"])
def test_segment_and_clean_variants(method, morph_op):
    scene = _make_synthetic_board_scene()
    mask, meta = segment_and_clean(
        scene,
        method=method,
        morphology_operation=morph_op,
    )

    assert mask.shape == scene.shape[:2]
    assert mask.dtype == np.uint8
    assert mask.flags["C_CONTIGUOUS"]
    assert set(np.unique(mask)).issubset({0, 255})
    assert meta["method"] == method
    assert meta["morphology"]["operation"] == morph_op
    assert meta["channel_format"] == "single_channel_uint8"


def test_apply_morphology_validation():
    mask = np.zeros((16, 16), dtype=np.uint8)
    with pytest.raises(SnapNoteError):
        apply_morphology(mask, operation="invalid")
    with pytest.raises(SnapNoteError):
        apply_morphology(mask, kernel_size=4)
    with pytest.raises(SnapNoteError):
        apply_morphology(mask, iterations=0)
