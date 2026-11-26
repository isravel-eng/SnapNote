
import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from app.core.config import settings



def create_image(
    image_format="PNG",
    size=(320, 240),
    color=(255, 0, 0),
    exif=None
):
    image = Image.new("RGB", size, color=color)
    buffer = BytesIO()

    save_options = {}

    if exif is not None:
        save_options["exif"] = exif

    image.save(
        buffer,
        format=image_format,
        **save_options
    )

    return buffer.getvalue()

def upload_image(client, content, filename="test.png", content_type="image/png"):
    return client.post(
        "/api/v1/processing/upload",
        files={
            "file": (
                filename,
                content,
                content_type
            )
        }
    )


def test_upload_valid_webp(client):
    content = create_image("WEBP")

    response = upload_image(
        client,
        content,
        "test.webp",
        "image/webp"
    )

    assert response.status_code == 201
    assert response.json()["image"]["format"] == "WEBP"


def test_upload_mime_type_mismatch(client):
    content = create_image("PNG")

    response = upload_image(
        client,
        content,
        "test.jpg",
        "image/jpeg"
    )

    assert response.status_code == 201
    assert response.json()["image"]["format"] == "PNG"


def test_upload_unsupported_gif(client):
    content = create_image("GIF")

    response = upload_image(
        client,
        content,
        "test.gif",
        "image/gif"
    )

    assert response.status_code == 415


@pytest.mark.parametrize(
    "dimension,size",
    [
        ("MAX_IMAGE_WIDTH", (101, 50)),
        ("MAX_IMAGE_HEIGHT", (50, 101)),
        ("MAX_IMAGE_PIXELS", (20, 20))
    ]
)
def test_upload_dimension_limits(client, monkeypatch, dimension, size):
    monkeypatch.setattr(settings, dimension, 100)

    content = create_image(
        "PNG",
        size=size
    )

    response = upload_image(client, content)

    assert response.status_code == 413


def test_upload_exif_orientation(client):
    exif = Image.Exif()
    exif[274] = 6

    content = create_image(
        "JPEG",
        size=(40, 20),
        exif=exif
    )

    response = upload_image(
        client,
        content,
        "oriented.jpg",
        "image/jpeg"
    )

    assert response.status_code == 201

    image = response.json()["image"]

    assert image["width"] == 20
    assert image["height"] == 40


def test_original_image_bytes_are_preserved(client):
    content = create_image("PNG")

    response = upload_image(client, content)

    assert response.status_code == 201

    image_id = response.json()["image"]["image_id"]

    saved_files = list(
        settings.original_storage_path.glob(f"{image_id}.*")
    )

    assert len(saved_files) == 1
    assert saved_files[0].read_bytes() == content


def test_metadata_json_is_persisted(client):
    content = create_image("PNG")

    response = upload_image(client, content)

    assert response.status_code == 201

    image_id = response.json()["image"]["image_id"]

    metadata_path = (
        settings.storage_path
        / "metadata"
        / f"{image_id}.json"
    )

    assert metadata_path.exists()

    metadata = json.loads(
        metadata_path.read_text(encoding="utf-8")
    )

    assert metadata["image_id"] == image_id
    assert metadata["format"] == "PNG"
    assert metadata["width"] == 320
    assert metadata["height"] == 240
    assert metadata["channels"] == 3


def test_filename_path_is_sanitized(client):
    content = create_image("PNG")

    response = upload_image(
        client,
        content,
        r"..\..\secret.png"
    )

    assert response.status_code == 201

    filename = response.json()["image"]["original_filename"]

    assert filename == "secret.png"
    assert Path(filename).name == filename


def test_corrupted_image_rejected(client):
    content = b"\x89PNG\r\n\x1a\ncorrupted-image-data"

    response = upload_image(client, content)

    assert response.status_code == 400


def test_metadata_failure_cleans_original(client, monkeypatch):
    from app.services import processing_service

    def fail_metadata(*args, **kwargs):
        raise OSError("Simulated storage failure")

    monkeypatch.setattr(
        processing_service,
        "save_metadata",
        fail_metadata
    )

    content = create_image("PNG")

    response = upload_image(client, content)

    assert response.status_code == 500

    original_files = list(
        settings.original_storage_path.iterdir()
    )

    assert original_files == []
