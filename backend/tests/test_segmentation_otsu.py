
import numpy as np
import pytest

from app.core.exceptions import SnapNoteError
from app.processing.segmentation.otsu import otsu_threshold


@pytest.fixture
def sample_image():
    image = np.zeros((32, 32, 3), dtype=np.uint8)
    image[:, 16:] = 255
    return image


def test_returns_threshold_and_image(sample_image):
    threshold, result = otsu_threshold(sample_image)

    assert isinstance(threshold, float)
    assert isinstance(result, np.ndarray)


def test_otsu_threshold_output_shape(sample_image):
    _, result = otsu_threshold(sample_image)

    assert result.shape == (32, 32)


def test_otsu_threshold_output_dtype(sample_image):
    _, result = otsu_threshold(sample_image)

    assert result.dtype == np.uint8


def test_otsu_threshold_output_values(sample_image):
    _, result = otsu_threshold(sample_image)

    assert set(np.unique(result)).issubset({0, 255})


def test_otsu_selects_threshold(sample_image):
    threshold, _ = otsu_threshold(sample_image)

    assert 0 <= threshold <= 255


def test_otsu_foreground(sample_image):
    _, result = otsu_threshold(sample_image)

    assert np.all(result[:, :16] == 0)
    assert np.all(result[:, 16:] == 255)


def test_inverse_otsu(sample_image):
    _, result = otsu_threshold(
        sample_image,
        threshold_type="binary_inv"
    )

    assert np.all(result[:, :16] == 255)
    assert np.all(result[:, 16:] == 0)


@pytest.mark.parametrize("threshold_type", ["adaptive", "invalid"])
def test_rejects_invalid_threshold_type(sample_image, threshold_type):
    with pytest.raises(SnapNoteError):
        otsu_threshold(sample_image, threshold_type=threshold_type)


def test_rejects_invalid_image():
    with pytest.raises(SnapNoteError):
        otsu_threshold(np.zeros((32, 32), dtype=np.uint8))


def test_returns_contiguous_array(sample_image):
    _, result = otsu_threshold(sample_image)

    assert result.flags["C_CONTIGUOUS"]
