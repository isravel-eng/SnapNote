
import numpy as np
import pytest

from app.core.exceptions import SnapNoteError
from app.processing.enhancement.sharpen import sharpen_image


@pytest.fixture
def sample_image():
    return np.full((32, 32, 3), 100, dtype=np.uint8)


def test_zero_strength_preserves_image(sample_image):
    result = sharpen_image(sample_image, strength=0)

    assert np.array_equal(result, sample_image)


def test_returns_same_dimensions(sample_image):
    result = sharpen_image(sample_image)

    assert result.shape == sample_image.shape


def test_returns_uint8(sample_image):
    result = sharpen_image(sample_image)

    assert result.dtype == np.uint8


def test_returns_contiguous_array(sample_image):
    result = sharpen_image(sample_image)

    assert result.flags["C_CONTIGUOUS"]


def test_sharpening_preserves_uniform_image(sample_image):
    result = sharpen_image(sample_image, strength=1)

    assert np.array_equal(result, sample_image)


def test_sharpens_edges():
    image = np.zeros((32, 32, 3), dtype=np.uint8)
    image[:, 16:] = 200

    result = sharpen_image(image, strength=1)

    assert result.shape == image.shape
    assert result.dtype == np.uint8
    assert not np.array_equal(result, image)


@pytest.mark.parametrize(
    "strength",
    [-1, 5.1, float("inf"), float("nan"), True]
)
def test_rejects_invalid_strength(sample_image, strength):
    with pytest.raises(SnapNoteError):
        sharpen_image(sample_image, strength)


def test_rejects_invalid_image():
    with pytest.raises(SnapNoteError):
        sharpen_image(np.zeros((10, 10), dtype=np.uint8))
