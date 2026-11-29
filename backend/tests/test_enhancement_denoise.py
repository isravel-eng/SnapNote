
import numpy as np
import pytest

from app.core.exceptions import SnapNoteError
from app.processing.enhancement.denoise import denoise_image


@pytest.fixture
def sample_image():
    return np.full((32, 32, 3), 120, dtype=np.uint8)


def test_zero_strength_preserves_image(sample_image):
    result = denoise_image(
        sample_image,
        strength=0,
        color_strength=0
    )

    assert np.array_equal(result, sample_image)


def test_returns_same_dimensions(sample_image):
    result = denoise_image(sample_image)

    assert result.shape == sample_image.shape


def test_returns_uint8(sample_image):
    result = denoise_image(sample_image)

    assert result.dtype == np.uint8


def test_returns_contiguous_array(sample_image):
    result = denoise_image(sample_image)

    assert result.flags["C_CONTIGUOUS"]


def test_denoises_noisy_image():
    rng = np.random.default_rng(42)

    image = np.full((32, 32, 3), 120, dtype=np.uint8)

    noise = rng.normal(0, 25, image.shape)
    noisy_image = np.clip(
        image.astype(np.float32) + noise,
        0,
        255
    ).astype(np.uint8)

    result = denoise_image(
        noisy_image,
        strength=10,
        color_strength=10
    )

    assert result.shape == noisy_image.shape
    assert result.dtype == np.uint8
    assert result.flags["C_CONTIGUOUS"]


@pytest.mark.parametrize(
    "strength",
    [-1, 101, float("inf"), float("nan"), True]
)
def test_rejects_invalid_strength(sample_image, strength):
    with pytest.raises(SnapNoteError):
        denoise_image(sample_image, strength=strength)


@pytest.mark.parametrize(
    "color_strength",
    [-1, 101, float("inf"), float("nan"), True]
)
def test_rejects_invalid_color_strength(sample_image, color_strength):
    with pytest.raises(SnapNoteError):
        denoise_image(
            sample_image,
            color_strength=color_strength
        )


@pytest.mark.parametrize(
    "template_size",
    [0, 2, 4, True]
)
def test_rejects_invalid_template_window(sample_image, template_size):
    with pytest.raises(SnapNoteError):
        denoise_image(
            sample_image,
            template_window_size=template_size
        )


@pytest.mark.parametrize(
    "search_size",
    [3, 7, 20, 22, True]
)
def test_rejects_invalid_search_window(sample_image, search_size):
    with pytest.raises(SnapNoteError):
        denoise_image(
            sample_image,
            template_window_size=7,
            search_window_size=search_size
        )


def test_rejects_invalid_image():
    with pytest.raises(SnapNoteError):
        denoise_image(np.zeros((10, 10), dtype=np.uint8))
