import json
from io import BytesIO

import pytest
from PIL import Image

from app.core.config import settings


def create_image(image_format="PNG"):
    image = Image.new(
        "RGB",
        (320, 240),
        color=(120, 160, 200),
    )

    buffer = BytesIO()
    image.save(buffer, format=image_format)

    return buffer.getvalue()


def upload_image(client, image_format="PNG"):
    content = create_image(image_format)

    extension = {
        "PNG": "png",
        "JPEG": "jpg",
        "WEBP": "webp",
    }[image_format]

    response = client.post(
        "/api/v1/processing/upload",
        files={
            "file": (
                f"test_image.{extension}",
                content,
                f"image/{image_format.lower()}",
            )
        },
    )

    assert response.status_code == 201

    return response.json()["image"], content


def process_image(client, image_id, config=None):
    return client.post(
        f"/api/v1/processing/{image_id}/process",
        json=config or {},
    )


def test_default_image_processing(client):
    image, _ = upload_image(client)

    response = process_image(client, image["image_id"])

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True
    assert data["status"] == "processed"
    assert data["image"]["image_id"] == image["image_id"]
    assert data["image"]["format"] == "JPEG"
    assert data["image"]["width"] == 320
    assert data["image"]["height"] == 240
    assert data["image"]["channels"] == 3
    assert data["image"]["size_bytes"] > 0
    assert data["image"]["original_size_bytes"] > 0
    assert "processed_at" in data["image"]
    assert data["image"]["download_url"].endswith("/processed")


def test_retrieve_processing_result(client):
    image, _ = upload_image(client)
    image_id = image["image_id"]

    process_response = process_image(client, image_id)
    assert process_response.status_code == 200

    response = client.get(
        f"/api/v1/processing/{image_id}/result"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True
    assert data["status"] == "retrieved"
    assert data["image"]["image_id"] == image_id
    assert data["image"]["format"] == "JPEG"


def test_download_processed_image(client):
    image, _ = upload_image(client)
    image_id = image["image_id"]

    process_response = process_image(client, image_id)
    assert process_response.status_code == 200

    response = client.get(
        f"/api/v1/processing/{image_id}/processed"
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"

    decoded = Image.open(BytesIO(response.content))

    assert decoded.format == "JPEG"
    assert decoded.size == (320, 240)


def test_resize_and_png_output(client):
    image, _ = upload_image(client)
    image_id = image["image_id"]

    response = process_image(
        client,
        image_id,
        {
            "resize": {
                "width": 100,
                "height": 80,
            },
            "image_format": "PNG",
        },
    )

    assert response.status_code == 200

    data = response.json()["image"]

    assert data["format"] == "PNG"
    assert data["width"] == 100
    assert data["height"] == 80

    download = client.get(
        f"/api/v1/processing/{image_id}/processed"
    )

    assert download.status_code == 200
    assert download.headers["content-type"] == "image/png"

    decoded = Image.open(BytesIO(download.content))

    assert decoded.format == "PNG"
    assert decoded.size == (100, 80)


@pytest.mark.parametrize(
    "image_format,content_type",
    [
        ("JPEG", "image/jpeg"),
        ("PNG", "image/png"),
        ("WEBP", "image/webp"),
    ],
)
def test_supported_output_formats(client, image_format, content_type):
    image, _ = upload_image(client)
    image_id = image["image_id"]

    response = process_image(
        client,
        image_id,
        {"image_format": image_format},
    )

    assert response.status_code == 200
    assert response.json()["image"]["format"] == image_format

    download = client.get(
        f"/api/v1/processing/{image_id}/processed"
    )

    assert download.status_code == 200
    assert download.headers["content-type"] == content_type


def test_original_image_remains_unchanged(client):
    image, original_content = upload_image(client)
    image_id = image["image_id"]

    response = process_image(
        client,
        image_id,
        {
            "resize": {
                "width": 100,
                "height": 100,
            },
            "image_format": "WEBP",
        },
    )

    assert response.status_code == 200

    original_response = client.get(
        f"/api/v1/processing/{image_id}/original"
    )

    assert original_response.status_code == 200
    assert original_response.content == original_content


def test_reprocessing_replaces_previous_output(client):
    image, _ = upload_image(client)
    image_id = image["image_id"]

    first_response = process_image(
        client,
        image_id,
        {"image_format": "JPEG"},
    )

    assert first_response.status_code == 200

    old_path = (
        settings.processed_storage_path
        / f"{image_id}.jpg"
    )

    assert old_path.is_file()

    second_response = process_image(
        client,
        image_id,
        {
            "resize": {
                "width": 100,
                "height": 80,
            },
            "image_format": "PNG",
        },
    )

    assert second_response.status_code == 200

    new_path = (
        settings.processed_storage_path
        / f"{image_id}.png"
    )

    assert new_path.is_file()
    assert not old_path.exists()

    result = client.get(
        f"/api/v1/processing/{image_id}/result"
    )

    assert result.status_code == 200
    assert result.json()["image"]["format"] == "PNG"
    assert result.json()["image"]["width"] == 100
    assert result.json()["image"]["height"] == 80


def test_invalid_pipeline_configuration(client):
    image, _ = upload_image(client)

    response = process_image(
        client,
        image["image_id"],
        {"unknown_option": True},
    )

    assert response.status_code == 422


def test_invalid_image_id_for_processing(client):
    response = process_image(
        client,
        "invalid-id",
    )

    assert response.status_code == 400


def test_processing_missing_image(client):
    missing_id = "a" * 32

    response = process_image(
        client,
        missing_id,
    )

    assert response.status_code == 404


def test_processing_result_not_found(client):
    image, _ = upload_image(client)

    response = client.get(
        f"/api/v1/processing/{image['image_id']}/result"
    )

    assert response.status_code == 404


def test_processed_image_not_found(client):
    image, _ = upload_image(client)
    image_id = image["image_id"]

    response = client.get(
        f"/api/v1/processing/{image_id}/processed"
    )

    assert response.status_code == 404


def test_missing_processed_file(client):
    image, _ = upload_image(client)
    image_id = image["image_id"]

    process_response = process_image(client, image_id)
    assert process_response.status_code == 200

    processed_path = (
        settings.processed_storage_path
        / f"{image_id}.jpg"
    )

    processed_path.unlink()

    response = client.get(
        f"/api/v1/processing/{image_id}/processed"
    )

    assert response.status_code == 404


def test_corrupted_processing_metadata(client):
    image, _ = upload_image(client)
    image_id = image["image_id"]

    process_response = process_image(client, image_id)
    assert process_response.status_code == 200

    metadata_path = (
        settings.storage_path
        / "metadata"
        / f"{image_id}.processing.json"
    )

    metadata_path.write_text(
        "{invalid json",
        encoding="utf-8",
    )

    response = client.get(
        f"/api/v1/processing/{image_id}/result"
    )

    assert response.status_code == 500
