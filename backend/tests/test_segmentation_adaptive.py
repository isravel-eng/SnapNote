
import numpy as np
import pytest

from app.core.exceptions import SnapNoteError
from app.processing.segmentation.adaptive import adaptive_threshold


@pytest.fixture
def sample_image():
    rng = np.random.default_rng(42)
    grayscale = rng.integers(0, 256, (64, 64), dtype=np.uint8)
    return np.repeat(grayscale[:, :, np.newaxis], 3, axis=2)


def test_adaptive_output_shape(sample_image):
    result = adaptive_threshold(sample_image)

    assert result.shape == (64, 64)


def test_adaptive_output_dtype(sample_image):
    result = adaptive_threshold(sample_image)

    assert result.dtype == np.uint8


def test_adaptive_output_values(sample_image):
    result = adaptive_threshold(sample_image)

    assert set(np.unique(result)).issubset({0, 255})


@pytest.mark.parametrize("method", ["mean", "gaussian"])
def test_supported_methods(sample_image, method):
    result = adaptive_threshold(sample_image, method=method)

    assert result.shape == (64, 64)
    assert result.dtype == np.uint8


def test_custom_max_value(sample_image):
    result = adaptive_threshold(sample_image, max_value=200)

    assert set(np.unique(result)).issubset({0, 200})


@pytest.mark.parametrize("block_size", [0, 1, 2, 4, 10, True])
def test_rejects_invalid_block_size(sample_image, block_size):
    with pytest.raises(SnapNoteError):
        adaptive_threshold(sample_image, block_size=block_size)


@pytest.mark.parametrize("method", ["binary", "otsu", "invalid"])
def test_rejects_invalid_method(sample_image, method):
    with pytest.raises(SnapNoteError):
        adaptive_threshold(sample_image, method=method)


@pytest.mark.parametrize("c", [float("inf"), float("-inf"), float("nan"), True])
def test_rejects_invalid_c(sample_image, c):
    with pytest.raises(SnapNoteError):
        adaptive_threshold(sample_image, c=c)


@pytest.mark.parametrize("max_value", [0, 256, 1.5, True])
def test_rejects_invalid_max_value(sample_image, max_value):
    with pytest.raises(SnapNoteError):
        adaptive_threshold(sample_image, max_value=max_value)


def test_rejects_invalid_image():
    with pytest.raises(SnapNoteError):
        adaptive_threshold(np.zeros((32, 32), dtype=np.uint8))


def test_returns_contiguous_array(sample_image):
    result = adaptive_threshold(sample_image)

    assert result.flags["C_CONTIGUOUS"]

