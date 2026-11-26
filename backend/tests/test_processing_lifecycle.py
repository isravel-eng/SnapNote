
from io import BytesIO

from pathlib import Path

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


def upload_image(client, image_format="PNG"):
    content = create_image(image_format)

    extension = {
        "PNG": "png",
        "JPEG": "jpg",
        "WEBP": "webp"
    }[image_format]

    response = client.post(
        "/api/v1/processing/upload",
        files={
            "file": (
                f"test_image.{extension}",
                content,
                f"image/{image_format.lower()}"
            )
        }
    )

    assert response.status_code == 201

    return response.json()["image"], content


def test_retrieve_image_metadata(client):
    image, _ = upload_image(client)

    response = client.get(
        f"/api/v1/processing/{image['image_id']}"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True
    assert data["status"] == "retrieved"
    assert data["image"]["image_id"] == image["image_id"]
    assert data["image"]["format"] == "PNG"


def test_retrieve_original_image(client):
    image, original_content = upload_image(client)

    response = client.get(
        f"/api/v1/processing/{image['image_id']}/original"
    )

    assert response.status_code == 200
    assert response.content == original_content
    assert response.headers["content-type"] == "image/png"


def test_retrieve_original_jpeg(client):
    image, original_content = upload_image(
        client,
        "JPEG"
    )

    response = client.get(
        f"/api/v1/processing/{image['image_id']}/original"
    )

    assert response.status_code == 200
    assert response.content == original_content
    assert response.headers["content-type"] == "image/jpeg"


def test_retrieve_original_webp(client):
    image, original_content = upload_image(
        client,
        "WEBP"
    )

    response = client.get(
        f"/api/v1/processing/{image['image_id']}/original"
    )

    assert response.status_code == 200
    assert response.content == original_content
    assert response.headers["content-type"] == "image/webp"


def test_invalid_image_id(client):
    response = client.get(
        "/api/v1/processing/invalid-id"
    )

    assert response.status_code == 400


def test_retrieve_missing_image(client):
    missing_id = "a" * 32

    response = client.get(
        f"/api/v1/processing/{missing_id}"
    )

    assert response.status_code == 404


def test_retrieve_missing_original(client):
    image, _ = upload_image(client)

    original_path = (
        settings.original_storage_path
        / f"{image['image_id']}.png"
    )

    original_path.unlink()

    response = client.get(
        f"/api/v1/processing/{image['image_id']}/original"
    )

    assert response.status_code == 404


def test_delete_image(client):
    image, _ = upload_image(client)

    image_id = image["image_id"]

    response = client.delete(
        f"/api/v1/processing/{image_id}"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True
    assert data["status"] == "deleted"

    metadata_path = (
        settings.storage_path
        / "metadata"
        / f"{image_id}.json"
    )

    original_path = (
        settings.original_storage_path
        / f"{image_id}.png"
    )

    assert not metadata_path.exists()
    assert not original_path.exists()


def test_deleted_image_cannot_be_retrieved(client):
    image, _ = upload_image(client)

    image_id = image["image_id"]

    delete_response = client.delete(
        f"/api/v1/processing/{image_id}"
    )

    assert delete_response.status_code == 200

    response = client.get(
        f"/api/v1/processing/{image_id}"
    )

    assert response.status_code == 404


def test_delete_missing_image(client):
    missing_id = "b" * 32

    response = client.delete(
        f"/api/v1/processing/{missing_id}"
    )

    assert response.status_code == 404


def test_corrupted_metadata(client):
    image, _ = upload_image(client)

    metadata_path = (
        settings.storage_path
        / "metadata"
        / f"{image['image_id']}.json"
    )

    metadata_path.write_text(
        "{invalid json",
        encoding="utf-8"
    )

    response = client.get(
        f"/api/v1/processing/{image['image_id']}"
    )

    assert response.status_code == 500
