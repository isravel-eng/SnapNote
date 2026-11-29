
import numpy as np
import pytest

from app.core.exceptions import SnapNoteError
from app.processing.segmentation.threshold import threshold_image


@pytest.fixture
def sample_image():
    image = np.zeros((32, 32, 3), dtype=np.uint8)
    image[:, 16:] = 255
    return image


def test_binary_threshold_output_shape(sample_image):
    result = threshold_image(sample_image)

    assert result.shape == (32, 32)


def test_binary_threshold_output_dtype(sample_image):
    result = threshold_image(sample_image)

    assert result.dtype == np.uint8


def test_binary_threshold_output_values(sample_image):
    result = threshold_image(sample_image)

    assert set(np.unique(result)).issubset({0, 255})


def test_binary_threshold_foreground(sample_image):
    result = threshold_image(sample_image, threshold=127)

    assert np.all(result[:, :16] == 0)
    assert np.all(result[:, 16:] == 255)


def test_inverse_threshold(sample_image):
    result = threshold_image(
        sample_image,
        threshold=127,
        threshold_type="binary_inv"
    )

    assert np.all(result[:, :16] == 255)
    assert np.all(result[:, 16:] == 0)


def test_custom_max_value(sample_image):
    result = threshold_image(sample_image, max_value=200)

    assert set(np.unique(result)).issubset({0, 200})


@pytest.mark.parametrize("threshold", [-1, 256, 1.5, True])
def test_rejects_invalid_threshold(sample_image, threshold):
    with pytest.raises(SnapNoteError):
        threshold_image(sample_image, threshold=threshold)


@pytest.mark.parametrize("max_value", [0, 256, 1.5, True])
def test_rejects_invalid_max_value(sample_image, max_value):
    with pytest.raises(SnapNoteError):
        threshold_image(sample_image, max_value=max_value)


@pytest.mark.parametrize("threshold_type", ["otsu", "adaptive", "invalid"])
def test_rejects_invalid_threshold_type(sample_image, threshold_type):
    with pytest.raises(SnapNoteError):
        threshold_image(
            sample_image,
            threshold_type=threshold_type
        )


def test_rejects_invalid_image():
    with pytest.raises(SnapNoteError):
        threshold_image(np.zeros((32, 32), dtype=np.uint8))


def test_returns_contiguous_array(sample_image):
    result = threshold_image(sample_image)

    assert result.flags["C_CONTIGUOUS"]

