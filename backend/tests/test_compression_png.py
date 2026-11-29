
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from app.core.exceptions import SnapNoteError
from app.processing.compression import compress_png


@pytest.fixture
def image_array():
    rng = np.random.default_rng(42)
    return rng.integers(0, 256, (64, 64, 3), dtype=np.uint8)


def test_png_compression_returns_result(image_array):
    result = compress_png(image_array)

    assert result.image_format == "PNG"
    assert isinstance(result.content, bytes)
    assert result.compressed_size_bytes == len(result.content)
    assert result.original_size_bytes == image_array.nbytes
    assert result.compression_level == 6

    decoded = np.array(
        Image.open(BytesIO(result.content))
    )
    np.testing.assert_array_equal(decoded, image_array)


@pytest.mark.parametrize("level", [0, 1, 6, 9])
def test_png_accepts_valid_compression_level(image_array, level):
    result = compress_png(
        image_array,
        compression_level=level
    )

    assert result.compression_level == level


@pytest.mark.parametrize("level", [-1, 10, True, 1.5])
def test_png_rejects_invalid_compression_level(image_array, level):
    with pytest.raises(SnapNoteError):
        compress_png(image_array, compression_level=level)


def test_png_rejects_invalid_image():
    with pytest.raises(SnapNoteError):
        compress_png(np.zeros((10, 10), dtype=np.uint8))


def test_png_rejects_empty_image():
    with pytest.raises(SnapNoteError):
        compress_png(np.zeros((0, 10, 3), dtype=np.uint8))
