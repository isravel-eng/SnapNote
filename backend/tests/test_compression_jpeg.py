
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from app.core.exceptions import SnapNoteError
from app.processing.compression import compress_jpeg


@pytest.fixture
def image_array():
    rng = np.random.default_rng(42)
    return rng.integers(0, 256, (64, 64, 3), dtype=np.uint8)


def test_jpeg_compression_returns_result(image_array):
    result = compress_jpeg(image_array)

    assert result.image_format == "JPEG"
    assert isinstance(result.content, bytes)
    assert result.compressed_size_bytes == len(result.content)
    assert result.original_size_bytes == image_array.nbytes
    assert result.quality == 90
    assert result.compression_ratio > 0

    decoded = np.array(
        Image.open(BytesIO(result.content))
    )
    assert decoded.shape == image_array.shape


@pytest.mark.parametrize("quality", [1, 50, 90, 100])
def test_jpeg_accepts_valid_quality(image_array, quality):
    result = compress_jpeg(image_array, quality=quality)

    assert result.quality == quality


@pytest.mark.parametrize("quality", [0, 101, -1, True, 1.5])
def test_jpeg_rejects_invalid_quality(image_array, quality):
    with pytest.raises(SnapNoteError):
        compress_jpeg(image_array, quality=quality)


def test_jpeg_rejects_invalid_image():
    with pytest.raises(SnapNoteError):
        compress_jpeg(np.zeros((10, 10), dtype=np.uint8))


def test_jpeg_rejects_empty_image():
    with pytest.raises(SnapNoteError):
        compress_jpeg(np.zeros((0, 10, 3), dtype=np.uint8))

