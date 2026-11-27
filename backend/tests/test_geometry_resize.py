import cv2
import numpy as np
import pytest

from app.core.exceptions import SnapNoteError
from app.processing.geometry.resize import resize_image


@pytest.fixture
def sample_image():
    return np.zeros((100, 200, 3), dtype=np.uint8)


def test_resize_changes_dimensions(sample_image):
    result = resize_image(sample_image, 100, 50)

    assert result.shape == (50, 100, 3)


def test_resize_preserves_dtype(sample_image):
    result = resize_image(sample_image, 100, 50)

    assert result.dtype == np.uint8


def test_resize_returns_contiguous_array(sample_image):
    result = resize_image(sample_image, 100, 50)

    assert result.flags["C_CONTIGUOUS"]


@pytest.mark.parametrize(
    "method",
    ["nearest", "linear", "cubic", "area", "lanczos"]
)
def test_resize_supported_interpolation(sample_image, method):
    result = resize_image(
        sample_image,
        80,
        60,
        interpolation=method
    )

    assert result.shape == (60, 80, 3)


def test_resize_default_uses_area_interpolation(
    sample_image,
):
    result = resize_image(sample_image, 100, 50)

    expected = cv2.resize(
        sample_image,
        (100, 50),
        interpolation=cv2.INTER_AREA
    )

    np.testing.assert_array_equal(result, expected)


@pytest.mark.parametrize(
    "width,height",
    [
        (0, 100),
        (100, 0),
        (-1, 100),
        (100, -1),
        (1.5, 100),
        (100, 1.5),
        (True, 100),
    ]
)
def test_resize_rejects_invalid_dimensions(
    sample_image,
    width,
    height
):
    with pytest.raises(SnapNoteError):
        resize_image(sample_image, width, height)


def test_resize_rejects_invalid_interpolation(sample_image):
    with pytest.raises(SnapNoteError):
        resize_image(
            sample_image,
            100,
            50,
            interpolation="invalid"
        )


def test_resize_rejects_non_numpy_input():
    with pytest.raises(SnapNoteError):
        resize_image(None, 100, 50)


def test_resize_rejects_grayscale_image():
    grayscale = np.zeros((100, 100), dtype=np.uint8)

    with pytest.raises(SnapNoteError):
        resize_image(grayscale, 50, 50)


def test_resize_rejects_wrong_dtype():
    image = np.zeros((100, 100, 3), dtype=np.float32)

    with pytest.raises(SnapNoteError):
        resize_image(image, 50, 50)


def test_resize_rejects_four_channel_image():
    image = np.zeros((100, 100, 4), dtype=np.uint8)

    with pytest.raises(SnapNoteError):
        resize_image(image, 50, 50)