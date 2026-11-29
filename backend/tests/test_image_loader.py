
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from app.processing.io.image_loader import decode_image


def create_image(image_format="PNG", color=(255, 0, 0)):
    image = Image.new("RGB", (100, 80), color=color)

    buffer = BytesIO()
    image.save(buffer, format=image_format)

    return buffer.getvalue()


def test_decode_returns_numpy_array():
    content = create_image()

    image_array, image_format = decode_image(content)

    assert isinstance(image_array, np.ndarray)
    assert image_array.dtype == np.uint8
    assert image_array.shape == (80, 100, 3)
    assert image_format == "PNG"


def test_decode_preserves_rgb_channel_order():
    content = create_image(color=(255, 0, 0))

    image_array, _ = decode_image(content)

    pixel = image_array[0, 0]

    assert tuple(pixel) == (255, 0, 0)


def test_decode_grayscale_as_rgb():
    image = Image.new("L", (100, 80), color=128)

    buffer = BytesIO()
    image.save(buffer, format="PNG")

    image_array, image_format = decode_image(buffer.getvalue())

    assert image_array.shape == (80, 100, 3)
    assert image_format == "PNG"
    assert tuple(image_array[0, 0]) == (128, 128, 128)


def test_decode_invalid_bytes():
    with pytest.raises(Exception):
        decode_image(b"not-an-image")
