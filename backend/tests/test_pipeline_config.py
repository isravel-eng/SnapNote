import pytest
from pydantic import ValidationError

from app.pipeline.config import PipelineConfig


def test_pipeline_config_defaults():
    config = PipelineConfig()

    assert config.image_format == "JPEG"
    assert config.quality == 90


@pytest.mark.parametrize(
    "image_format",
    ["JPEG", "PNG", "WEBP"]
)
def test_pipeline_config_supported_formats(image_format):
    config = PipelineConfig(image_format=image_format)

    assert config.image_format == image_format


@pytest.mark.parametrize(
    "quality",
    [0, 101, -1, 150]
)
def test_pipeline_config_rejects_invalid_quality(quality):
    with pytest.raises(ValidationError):
        PipelineConfig(quality=quality)


def test_pipeline_config_rejects_invalid_format():
    with pytest.raises(ValidationError):
        PipelineConfig(image_format="BMP")


def test_pipeline_config_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        PipelineConfig(unknown_option=True)


def test_pipeline_config_is_immutable():
    config = PipelineConfig()

    with pytest.raises(ValidationError):
        config.quality = 50
        