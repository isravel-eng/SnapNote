import numpy as np
import pytest

from app.core.exceptions import SnapNoteError
from app.processing.geometry.rotate import rotate_image

@pytest.fixture
def sample_image():
    return np.zeros((100, 200, 3), dtype=np.uint8)

def test_rotate_preserves_dimensions_without_expand(sample_image):
    result = rotate_image(
        sample_image,
        45,
        expand=False
    )

    assert result.shape == sample_image.shape


def test_rotate_expands_canvas_at_90_degrees(sample_image):
    result = rotate_image(sample_image, 90)

    height, width = sample_image.shape[:2]

    assert result.shape[:2] == (width, height)


def test_rotate_zero_degrees_preserves_shape(sample_image):
    result = rotate_image(sample_image, 0)

    assert result.shape == sample_image.shape


def test_rotate_negative_angle(sample_image):
    result = rotate_image(sample_image, -45)

    assert result.ndim == 3
    assert result.shape[2] == 3


def test_rotate_preserves_dtype(sample_image):
    result = rotate_image(sample_image, 30)

    assert result.dtype == np.uint8


def test_rotate_returns_contiguous_array(sample_image):
    result = rotate_image(sample_image, 30)

    assert result.flags["C_CONTIGUOUS"]


@pytest.mark.parametrize(
    "angle",
    [True, float("nan"), float("inf"), float("-inf"), "90", None]
)
def test_rotate_rejects_invalid_angle(sample_image, angle):
    with pytest.raises(SnapNoteError):
        rotate_image(sample_image, angle)


def test_rotate_rejects_invalid_expand(sample_image):
    with pytest.raises(SnapNoteError):
        rotate_image(sample_image, 45, expand="yes")


def test_rotate_rejects_invalid_interpolation(sample_image):
    with pytest.raises(SnapNoteError):
        rotate_image(
            sample_image,
            45,
            interpolation="invalid"
        )


def test_rotate_rejects_invalid_fill_color(sample_image):
    with pytest.raises(SnapNoteError):
        rotate_image(
            sample_image,
            45,
            fill_color=(256, 0, 0)
        )


def test_rotate_rejects_non_numpy_input():
    with pytest.raises(SnapNoteError):
        rotate_image(None, 45)


def test_rotate_rejects_grayscale_image():
    grayscale = np.zeros((100, 100), dtype=np.uint8)

    with pytest.raises(SnapNoteError):
        rotate_image(grayscale, 45)