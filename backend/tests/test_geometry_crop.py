
import numpy as np
import pytest

from app.core.exceptions import SnapNoteError
from app.processing.geometry.crop import crop_image


@pytest.fixture
def sample_image():
    return np.zeros((100, 200, 3), dtype=np.uint8)


def test_crop_returns_expected_dimensions(sample_image):
    result = crop_image(sample_image, 10, 20, 50, 30)

    assert result.shape == (30, 50, 3)


def test_crop_returns_uint8(sample_image):
    result = crop_image(sample_image, 0, 0, 50, 50)

    assert result.dtype == np.uint8


def test_crop_returns_contiguous_array(sample_image):
    result = crop_image(sample_image, 10, 10, 50, 50)

    assert result.flags["C_CONTIGUOUS"]


def test_crop_preserves_pixel_values():
    image = np.zeros((10, 10, 3), dtype=np.uint8)
    image[2:6, 3:8] = [255, 100, 50]

    result = crop_image(image, 3, 2, 5, 4)

    assert np.all(result == [255, 100, 50])


@pytest.mark.parametrize(
    "x,y,width,height",
    [
        (-1, 0, 5, 5),
        (0, -1, 5, 5),
        (0, 0, 0, 5),
        (0, 0, 5, 0),
        (195, 0, 10, 10),
        (0, 95, 10, 10),
    ],
)
def test_crop_rejects_invalid_region(
    sample_image, x, y, width, height
):
    with pytest.raises(SnapNoteError):
        crop_image(sample_image, x, y, width, height)


@pytest.mark.parametrize(
    "coordinates",
    [
        (1.5, 0, 5, 5),
        (0, 1.5, 5, 5),
        (0, 0, 5.5, 5),
        (0, 0, 5, 5.5),
        (True, 0, 5, 5),
    ],
)
def test_crop_rejects_non_integer_coordinates(
    sample_image, coordinates
):
    with pytest.raises(SnapNoteError):
        crop_image(sample_image, *coordinates)


def test_crop_rejects_invalid_image():
    with pytest.raises(SnapNoteError):
        crop_image(np.zeros((10, 10), dtype=np.uint8), 0, 0, 5, 5)
