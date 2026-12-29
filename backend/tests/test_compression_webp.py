
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from app.core.exceptions import SnapNoteError
from app.processing.compression import compress_webp


@pytest.fixture
def image_array():
    rng = np.random.default_rng(42)
    return rng.integers(0, 256, (64, 64, 3), dtype=np.uint8)


def test_webp_lossy_compression(image_array):
    result = compress_webp(image_array)

    assert result.image_format == "WEBP"
    assert isinstance(result.content, bytes)
    assert result.quality == 90
    assert result.lossless is False
    assert result.method == 4

    decoded = np.array(
        Image.open(BytesIO(result.content))
    )
    assert decoded.shape == image_array.shape


def test_webp_lossless_compression(image_array):
    result = compress_webp(
        image_array,
        lossless=True
    )

    assert result.lossless is True

    decoded = np.array(
        Image.open(BytesIO(result.content))
    )
    np.testing.assert_array_equal(decoded, image_array)


@pytest.mark.parametrize("quality", [1, 50, 90, 100])
def test_webp_accepts_valid_quality(image_array, quality):
    result = compress_webp(image_array, quality=quality)

    assert result.quality == quality


@pytest.mark.parametrize("quality", [0, 101, True, 1.5])
def test_webp_rejects_invalid_quality(image_array, quality):
    with pytest.raises(SnapNoteError):
        compress_webp(image_array, quality=quality)


@pytest.mark.parametrize("method", [0, 3, 4, 6])
def test_webp_accepts_valid_method(image_array, method):
    result = compress_webp(image_array, method=method)

    assert result.method == method


@pytest.mark.parametrize("method", [-1, 7, True, 1.5])
def test_webp_rejects_invalid_method(image_array, method):
    with pytest.raises(SnapNoteError):
        compress_webp(image_array, method=method)


@pytest.mark.parametrize("lossless", [1, 0, "true", None])
def test_webp_rejects_invalid_lossless(image_array, lossless):
    with pytest.raises(SnapNoteError):
        compress_webp(image_array, lossless=lossless)


def test_webp_rejects_invalid_image():
    with pytest.raises(SnapNoteError):
        compress_webp(np.zeros((10, 10), dtype=np.uint8))


def test_webp_rejects_empty_image():
    with pytest.raises(SnapNoteError):
        compress_webp(np.zeros((0, 10, 3), dtype=np.uint8))
