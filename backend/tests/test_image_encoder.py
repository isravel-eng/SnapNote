
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from app.processing.io.image_encoder import encode_image


def test_encode_png():
    image_array = np.zeros((100, 100, 3), dtype=np.uint8)

    content = encode_image(image_array, "PNG")

    with Image.open(BytesIO(content)) as image:
        assert image.format == "PNG"
        assert image.size == (100, 100)


def test_encode_jpeg():
    image_array = np.zeros((100, 100, 3), dtype=np.uint8)

    content = encode_image(image_array, "JPEG")

    with Image.open(BytesIO(content)) as image:
        assert image.format == "JPEG"
        assert image.size == (100, 100)


def test_encode_webp():
    image_array = np.zeros((100, 100, 3), dtype=np.uint8)

    content = encode_image(image_array, "WEBP")

    with Image.open(BytesIO(content)) as image:
        assert image.format == "WEBP"
        assert image.size == (100, 100)


@pytest.mark.parametrize(
    "image_array",
    [
        np.zeros((100, 100), dtype=np.uint8),
        np.zeros((100, 100, 4), dtype=np.uint8),
        np.zeros((100, 100, 3), dtype=np.float32)
    ]
)
def test_encode_rejects_invalid_array(image_array):
    with pytest.raises(Exception):
        encode_image(image_array)


def test_encode_rejects_invalid_format():
    image_array = np.zeros((100, 100, 3), dtype=np.uint8)

    with pytest.raises(Exception):
        encode_image(image_array, "BMP")


def test_encode_rejects_invalid_quality():
    image_array = np.zeros((100, 100, 3), dtype=np.uint8)

    with pytest.raises(Exception):
        encode_image(image_array, "JPEG", quality=101)
