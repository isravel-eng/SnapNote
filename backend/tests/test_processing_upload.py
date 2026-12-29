
from io import BytesIO
import json

import pytest
from PIL import Image

from app.core.config import settings


def create_image(image_format="PNG"):

    image = Image.new(
        "RGB",
        (320, 240),
        color=(255, 255, 255)
    )

    buffer = BytesIO()

    image.save(
        buffer,
        format=image_format
    )

    return buffer.getvalue()


def test_upload_valid_png(client):

    content = create_image("PNG")

    response = client.post(
        "/api/v1/processing/upload",
        files={
            "file": (
                "notes.png",
                content,
                "image/png"
            )
        }
    )

    assert response.status_code == 201

    data = response.json()

    assert data["success"] is True
    assert data["status"] == "uploaded"

    image = data["image"]

    assert image["format"] == "PNG"
    assert image["width"] == 320
    assert image["height"] == 240
    assert image["channels"] == 3

    image_id = image["image_id"]

    original_files = list(
        settings.original_storage_path.glob(
            f"{image_id}.*"
        )
    )

    assert len(original_files) == 1


def test_upload_valid_jpeg(client):

    content = create_image("JPEG")

    response = client.post(
        "/api/v1/processing/upload",
        files={
            "file": (
                "notes.jpg",
                content,
                "image/jpeg"
            )
        }
    )

    assert response.status_code == 201

    assert response.json()["image"]["format"] == "JPEG"


def test_upload_invalid_file(client):

    response = client.post(
        "/api/v1/processing/upload",
        files={
            "file": (
                "invalid.png",
                b"this is not an image",
                "image/png"
            )
        }
    )

    assert response.status_code == 400


def test_upload_unsupported_format(client):

    content = create_image("BMP")

    response = client.post(
        "/api/v1/processing/upload",
        files={
            "file": (
                "notes.bmp",
                content,
                "image/bmp"
            )
        }
    )

    assert response.status_code == 415


def test_upload_empty_file(client):

    response = client.post(
        "/api/v1/processing/upload",
        files={
            "file": (
                "empty.png",
                b"",
                "image/png"
            )
        }
    )

    assert response.status_code == 400


def test_upload_oversized_file(client, monkeypatch):

    monkeypatch.setattr(
        settings,
        "MAX_UPLOAD_SIZE_MB",
        1
    )

    content = b"x" * (1024 * 1024 + 1)

    response = client.post(
        "/api/v1/processing/upload",
        files={
            "file": (
                "large.png",
                content,
                "image/png"
            )
        }
    )

    assert response.status_code == 413
