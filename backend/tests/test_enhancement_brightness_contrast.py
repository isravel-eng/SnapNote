
import numpy as np
import pytest

from app.core.exceptions import SnapNoteError
from app.processing.enhancement.brightness_contrast import (
    adjust_brightness_contrast,
)


@pytest.fixture
def sample_image():
    return np.full((32, 32, 3), 100, dtype=np.uint8)


def test_default_parameters_preserve_image(sample_image):
    result = adjust_brightness_contrast(sample_image)

    assert np.array_equal(result, sample_image)


def test_increases_brightness(sample_image):
    result = adjust_brightness_contrast(sample_image, brightness=50)

    assert np.all(result == 150)


def test_decreases_brightness(sample_image):
    result = adjust_brightness_contrast(sample_image, brightness=-50)

    assert np.all(result == 50)


def test_increases_contrast(sample_image):
    result = adjust_brightness_contrast(sample_image, contrast=2)

    assert np.all(result == 200)


def test_clips_values_to_valid_range():
    image = np.full((10, 10, 3), 200, dtype=np.uint8)

    result = adjust_brightness_contrast(image, brightness=100)

    assert np.all(result == 255)


def test_returns_uint8(sample_image):
    result = adjust_brightness_contrast(sample_image)

    assert result.dtype == np.uint8


@pytest.mark.parametrize(
    "brightness",
    [-256, 256, float("inf"), float("nan"), True]
)
def test_rejects_invalid_brightness(sample_image, brightness):
    with pytest.raises(SnapNoteError):
        adjust_brightness_contrast(
            sample_image,
            brightness=brightness
        )


@pytest.mark.parametrize(
    "contrast",
    [-1, 5.1, float("inf"), float("nan"), True]
)
def test_rejects_invalid_contrast(sample_image, contrast):
    with pytest.raises(SnapNoteError):
        adjust_brightness_contrast(
            sample_image,
            contrast=contrast
        )


def test_rejects_invalid_image():
    with pytest.raises(SnapNoteError):
        adjust_brightness_contrast(
            np.zeros((10, 10), dtype=np.uint8)
        )

