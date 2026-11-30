
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.core.config import settings


def initialize_storage():
    settings.original_storage_path.mkdir(
        parents=True,
        exist_ok=True
    )

    settings.processed_storage_path.mkdir(
        parents=True,
        exist_ok=True
    )

    (settings.storage_path / "metadata").mkdir(
        parents=True,
        exist_ok=True
    )


def _atomic_write(destination: Path, content: bytes):
    destination.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temporary_path = None

    try:
        with NamedTemporaryFile(
            mode="wb",
            dir=destination.parent,
            delete=False
        ) as temporary_file:

            temporary_path = Path(temporary_file.name)
            temporary_file.write(content)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        os.replace(temporary_path, destination)

    except Exception:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()

        raise


def save_original(
    image_id: str,
    extension: str,
    content: bytes
) -> Path:

    destination = (
        settings.original_storage_path
        / f"{image_id}.{extension}"
    )

    _atomic_write(destination, content)

    return destination


def save_metadata(
    image_id: str,
    metadata: dict
) -> Path:

    destination = (
        settings.storage_path
        / "metadata"
        / f"{image_id}.json"
    )

    content = json.dumps(
        metadata,
        indent=4
    ).encode("utf-8")

    _atomic_write(destination, content)

    return destination


def get_metadata(image_id: str):
    path = (
        settings.storage_path
        / "metadata"
        / f"{image_id}.json"
    )

    if not path.is_file():
        return None

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def get_original_path(
    image_id: str,
    extension: str
):
    path = (
        settings.original_storage_path
        / f"{image_id}.{extension}"
    )

    if not path.is_file():
        return None

    return path


def delete_original(
    image_id: str,
    extension: str
):
    path = (
        settings.original_storage_path
        / f"{image_id}.{extension}"
    )

    if path.exists():
        path.unlink()


def delete_metadata(image_id: str):
    path = (
        settings.storage_path
        / "metadata"
        / f"{image_id}.json"
    )

    if path.exists():
        path.unlink()


def save_processed(
    image_id: str,
    extension: str,
    content: bytes
) -> Path:
    destination = (
        settings.processed_storage_path
        / f"{image_id}.{extension}"
    )

    _atomic_write(destination, content)

    return destination


def get_processed_path(
    image_id: str,
    extension: str
):
    path = (
        settings.processed_storage_path
        / f"{image_id}.{extension}"
    )

    if not path.is_file():
        return None

    return path


def save_processing_metadata(
    image_id: str,
    metadata: dict
) -> Path:
    destination = (
        settings.storage_path
        / "metadata"
        / f"{image_id}.processing.json"
    )

    content = json.dumps(
        metadata,
        indent=4
    ).encode("utf-8")

    _atomic_write(destination, content)

    return destination


def get_processing_metadata(image_id: str):
    path = (
        settings.storage_path
        / "metadata"
        / f"{image_id}.processing.json"
    )

    if not path.is_file():
        return None

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def delete_processed(
    image_id: str,
    extension: str
):
    path = (
        settings.processed_storage_path
        / f"{image_id}.{extension}"
    )

    if path.exists():
        path.unlink()


def delete_processing_metadata(image_id: str):
    path = (
        settings.storage_path
        / "metadata"
        / f"{image_id}.processing.json"
    )

    if path.exists():
        path.unlink()
