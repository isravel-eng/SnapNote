
from io import BytesIO

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from app.core.exceptions import SnapNoteError

from app.pipeline import (
    PipelineConfig,
    ResizeConfig,
    RotateConfig,
    CropConfig,
    BrightnessContrastConfig,
    SharpenConfig,
    DenoiseConfig,
    SegmentationConfig,
    run_pipeline,
)


@pytest.fixture
def image_array():
    rng = np.random.default_rng(42)
    return rng.integers(
        0, 256,
        (64, 64, 3),
        dtype=np.uint8
    )


def test_default_pipeline(image_array):
    result = run_pipeline(image_array)

    assert result.image_format == "JPEG"
    assert result.image_array.shape == image_array.shape
    assert result.channels == 3
    assert result.width == 64
    assert result.height == 64
    assert result.size_bytes == len(result.encoded_content)


def test_pipeline_resize(image_array):
    config = PipelineConfig(
        resize=ResizeConfig(width=32, height=48)
    )

    result = run_pipeline(image_array, config)

    assert result.image_array.shape == (48, 32, 3)


def test_pipeline_rotation(image_array):
    config = PipelineConfig(
        rotate=RotateConfig(angle=90)
    )

    result = run_pipeline(image_array, config)

    assert result.image_array.shape == (64, 64, 3)


def test_pipeline_crop(image_array):
    config = PipelineConfig(
        crop=CropConfig(
            x=5,
            y=5,
            width=30,
            height=20
        )
    )

    result = run_pipeline(image_array, config)

    assert result.image_array.shape == (20, 30, 3)


def test_pipeline_enhancement(image_array):
    config = PipelineConfig(
        brightness_contrast=BrightnessContrastConfig(
            brightness=10,
            contrast=1.2
        ),
        sharpen=SharpenConfig(strength=1.5),
        denoise=DenoiseConfig(strength=5)
    )

    result = run_pipeline(image_array, config)

    assert result.image_array.shape == image_array.shape
    assert result.image_array.dtype == np.uint8


@pytest.mark.parametrize(
    "mode",
    ["threshold", "otsu", "adaptive"]
)
def test_pipeline_segmentation(image_array, mode):
    config = PipelineConfig(
        segmentation=SegmentationConfig(mode=mode)
    )

    result = run_pipeline(image_array, config)

    assert result.image_array.shape == image_array.shape
    assert result.image_array.ndim == 3
    assert result.channels == 3


@pytest.mark.parametrize(
    "image_format",
    ["JPEG", "PNG", "WEBP"]
)
def test_pipeline_supported_formats(image_array, image_format):
    config = PipelineConfig(image_format=image_format)

    result = run_pipeline(image_array, config)

    decoded = np.array(
        Image.open(BytesIO(result.encoded_content))
    )

    assert result.image_format == image_format
    assert decoded.shape == image_array.shape


def test_pipeline_png_segmentation_is_lossless(image_array):
    config = PipelineConfig(
        image_format="PNG",
        segmentation=SegmentationConfig(mode="otsu")
    )

    result = run_pipeline(image_array, config)

    decoded = np.array(
        Image.open(BytesIO(result.encoded_content))
    )

    np.testing.assert_array_equal(
        decoded,
        result.image_array
    )


def test_pipeline_webp_lossless(image_array):
    config = PipelineConfig(
        image_format="WEBP",
        webp_lossless=True
    )

    result = run_pipeline(image_array, config)

    decoded = np.array(
        Image.open(BytesIO(result.encoded_content))
    )

    np.testing.assert_array_equal(
        decoded,
        image_array
    )


def test_pipeline_combined_operations(image_array):
    config = PipelineConfig(
        resize=ResizeConfig(width=50, height=50),
        rotate=RotateConfig(angle=90),
        crop=CropConfig(
            x=5,
            y=5,
            width=30,
            height=30
        ),
        brightness_contrast=BrightnessContrastConfig(
            brightness=5
        ),
        sharpen=SharpenConfig(strength=1.0),
        segmentation=SegmentationConfig(mode="threshold"),
        image_format="PNG"
    )

    result = run_pipeline(image_array, config)

    assert result.image_array.shape == (30, 30, 3)
    assert result.image_format == "PNG"


def test_pipeline_rejects_invalid_input():
    with pytest.raises(SnapNoteError):
        run_pipeline(
            np.zeros((10, 10), dtype=np.uint8)
        )


def test_pipeline_rejects_invalid_config_type(image_array):
    with pytest.raises(SnapNoteError):
        run_pipeline(image_array, config={})


def test_pipeline_rejects_invalid_crop_configuration():
    with pytest.raises(ValidationError):
        PipelineConfig(
            crop=CropConfig(
                x=-1,
                y=0,
                width=20,
                height=20
            )
        )


def test_pipeline_rejects_invalid_segmentation_configuration():
    with pytest.raises(ValidationError):
        PipelineConfig(
            segmentation=SegmentationConfig(
                block_size=10
            )
        )


def test_pipeline_rejects_invalid_denoise_configuration():
    with pytest.raises(ValidationError):
        PipelineConfig(
            denoise=DenoiseConfig(
                template_window_size=8
            )
        )


def test_pipeline_does_not_modify_original(image_array):
    original = image_array.copy()

    config = PipelineConfig(
        resize=ResizeConfig(width=32, height=32),
        sharpen=SharpenConfig()
    )

    run_pipeline(image_array, config)

    np.testing.assert_array_equal(image_array, original)
