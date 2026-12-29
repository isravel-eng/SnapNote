from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from app.core.config import settings
from app.core.exceptions import SnapNoteError
from app.processing._validation import (
    bgr_to_rgb,
    rgb_to_bgr,
    validate_grayscale_mask,
    validate_rgb_image,
)
from app.processing.enhancement.denoise import denoise_image
from app.processing.io.image_encoder import encode_grayscale_png
from app.processing.io.image_loader import decode_image
from app.processing.segmentation import segment_and_clean


def test_validate_rgb_image_accepts_valid_array():
    arr = np.zeros((16, 24, 3), dtype=np.uint8)
    result = validate_rgb_image(arr, require_contiguous=True, check_limits=True)

    assert result.shape == (16, 24, 3)
    assert result.dtype == np.uint8
    assert result.flags["C_CONTIGUOUS"]


def test_validate_rgb_image_rejects_non_contiguous_when_required():
    base = np.zeros((20, 20, 3), dtype=np.uint8)
    non_contiguous = base[:, ::2, :]
    assert not non_contiguous.flags["C_CONTIGUOUS"]

    with pytest.raises(SnapNoteError):
        validate_rgb_image(non_contiguous, require_contiguous=True)

    normalized = validate_rgb_image(non_contiguous, require_contiguous=False)
    assert normalized.flags["C_CONTIGUOUS"]


@pytest.mark.parametrize(
    "bad_array",
    [
        np.zeros((16, 16), dtype=np.uint8),
        np.zeros((16, 16, 4), dtype=np.uint8),
        np.zeros((16, 16, 1), dtype=np.uint8),
        np.zeros((16, 16, 3), dtype=np.float32),
        np.zeros((16, 16, 3), dtype=np.int32),
        np.zeros((0, 16, 3), dtype=np.uint8),
        np.zeros((16, 0, 3), dtype=np.uint8),
    ],
)
def test_validate_rgb_image_rejects_invalid_dtype_shape_or_empty(bad_array):
    with pytest.raises(SnapNoteError):
        validate_rgb_image(bad_array)


def test_validate_rgb_image_enforces_dimension_and_pixel_limits(monkeypatch):
    monkeypatch.setattr(settings, "MAX_IMAGE_WIDTH", 30)
    monkeypatch.setattr(settings, "MAX_IMAGE_HEIGHT", 30)
    monkeypatch.setattr(settings, "MAX_IMAGE_PIXELS", 400)

    with pytest.raises(SnapNoteError) as exc_width:
        validate_rgb_image(np.zeros((10, 31, 3), dtype=np.uint8), check_limits=True)
    assert exc_width.value.status_code == 413

    with pytest.raises(SnapNoteError) as exc_pixels:
        validate_rgb_image(np.zeros((21, 21, 3), dtype=np.uint8), check_limits=True)
    assert exc_pixels.value.status_code == 413


def test_rgb_bgr_boundary_roundtrip_and_denoise_channel_order():
    rgb = np.zeros((24, 24, 3), dtype=np.uint8)
    rgb[:, :, 0] = 220  # Red
    rgb[:, :, 1] = 40   # Green
    rgb[:, :, 2] = 10   # Blue

    bgr = rgb_to_bgr(rgb)
    assert tuple(bgr[0, 0]) == (10, 40, 220)

    roundtrip = bgr_to_rgb(bgr)
    np.testing.assert_array_equal(roundtrip, rgb)

    denoised = denoise_image(rgb, strength=5, color_strength=5)
    assert denoised[12, 12, 0] > denoised[12, 12, 2]


def test_segmentation_mask_contract_and_png_encoding():
    rgb = np.full((32, 48, 3), 240, dtype=np.uint8)
    rgb[8:24, 10:38] = 20

    mask, meta = segment_and_clean(rgb)
    validated = validate_grayscale_mask(mask, require_contiguous=True)

    assert validated.shape == (32, 48)
    assert validated.ndim == 2
    assert validated.dtype == np.uint8
    assert validated.flags["C_CONTIGUOUS"]
    assert meta["channel_format"] == "single_channel_uint8"

    png_bytes = encode_grayscale_png(validated)
    with Image.open(BytesIO(png_bytes)) as img:
        assert img.format == "PNG"
        assert img.mode == "L"
        assert img.size == (48, 32)


def test_decode_image_checks_post_exif_transpose_limits(monkeypatch):
    exif = Image.Exif()
    exif[274] = 6  # 90-degree rotation swaps 30x15 -> 15x30
    img = Image.new("RGB", (30, 15), color=(100, 150, 200))
    buf = BytesIO()
    img.save(buf, format="JPEG", exif=exif)

    monkeypatch.setattr(settings, "MAX_IMAGE_WIDTH", 30)
    monkeypatch.setattr(settings, "MAX_IMAGE_HEIGHT", 20)

    with pytest.raises(SnapNoteError) as exc:
        decode_image(buf.getvalue())
    assert exc.value.status_code == 413
