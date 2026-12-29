"""Filesystem storage for collections: manifests, review records and review assets.

Layout (under ``settings.collections_storage_path``)::

    {collection_id}/
        collection.json                     manifest (collection-level state)
        images/{image_id}.review.json       per-image review/processing record
        review/{image_id}.jpg               EXIF-upright review image
        thumbnails/{image_id}_{edge}.jpg    cached thumbnails

All writes reuse the existing atomic write mechanism. Every read and write of a
collection's JSON documents happens while holding that collection's lock, which
also avoids Windows sharing violations when a reader overlaps ``os.replace``.
The locks are in-process only: v1 requires a single Uvicorn worker process.
"""

import json
import shutil
import threading
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.exceptions import SnapNoteError
from app.pipeline.timeline import format_utc, utc_now
from app.storage.local_storage import _ensure_within_base, atomic_write_bytes
from app.utils.validators import IMAGE_ID_PATTERN, validate_collection_id, validate_image_id


SCHEMA_VERSION = 1

_registry_guard = threading.Lock()
_locks: dict[str, threading.RLock] = {}
_active_exports: dict[str, int] = {}


def now_iso() -> str:
    """Current UTC time as an ISO-8601 string with offset."""
    return format_utc(utc_now()) or ""


def collection_lock(collection_id: str) -> threading.RLock:
    """Return the in-process re-entrant lock for a collection."""
    validate_collection_id(collection_id)
    with _registry_guard:
        lock = _locks.get(collection_id)
        if lock is None:
            lock = threading.RLock()
            _locks[collection_id] = lock
        return lock


def begin_export(collection_id: str) -> None:
    with _registry_guard:
        _active_exports[collection_id] = _active_exports.get(collection_id, 0) + 1


def end_export(collection_id: str) -> None:
    with _registry_guard:
        remaining = _active_exports.get(collection_id, 0) - 1
        if remaining > 0:
            _active_exports[collection_id] = remaining
        else:
            _active_exports.pop(collection_id, None)


def active_exports(collection_id: str) -> int:
    with _registry_guard:
        return _active_exports.get(collection_id, 0)


# ---------------------------------------------------------------- paths


def collection_dir(collection_id: str) -> Path:
    validate_collection_id(collection_id)
    return _ensure_within_base(
        settings.collections_storage_path,
        settings.collections_storage_path / collection_id,
    )


def _manifest_path(collection_id: str) -> Path:
    directory = collection_dir(collection_id)
    return _ensure_within_base(directory, directory / "collection.json")


def review_record_path(collection_id: str, image_id: str) -> Path:
    validate_image_id(image_id)
    directory = collection_dir(collection_id) / "images"
    return _ensure_within_base(directory, directory / f"{image_id}.review.json")


def review_image_path(collection_id: str, image_id: str) -> Path:
    validate_image_id(image_id)
    directory = collection_dir(collection_id) / "review"
    return _ensure_within_base(directory, directory / f"{image_id}.jpg")


def thumbnail_path(collection_id: str, image_id: str, max_edge: int) -> Path:
    validate_image_id(image_id)
    directory = collection_dir(collection_id) / "thumbnails"
    return _ensure_within_base(directory, directory / f"{image_id}_{int(max_edge)}.jpg")


# ---------------------------------------------------------------- json io


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise SnapNoteError(
            "Collection data is unreadable.",
            status_code=500,
            code="COLLECTION_CORRUPT",
        ) from exc
    if not isinstance(data, dict):
        raise SnapNoteError(
            "Collection data is unreadable.",
            status_code=500,
            code="COLLECTION_CORRUPT",
        )
    return data


def _write_json(path: Path, data: dict[str, Any]) -> None:
    atomic_write_bytes(path, json.dumps(data, indent=2).encode("utf-8"))


# ---------------------------------------------------------------- manifest


def new_manifest(collection_id: str, name: str | None, options: dict[str, Any]) -> dict[str, Any]:
    now = now_iso()
    return {
        "schema_version": SCHEMA_VERSION,
        "collection_id": collection_id,
        "name": name,
        "status": "created",
        "revision": 1,
        "next_upload_index": 0,
        "options": options,
        "created_at": now,
        "updated_at": now,
        "finalized_at": None,
        "processing_started_at": None,
        "processing_completed_at": None,
        "client_upload_index": {},
        "deleting": False,
        "last_error": None,
    }


def create_manifest(manifest: dict[str, Any]) -> None:
    collection_id = manifest["collection_id"]
    with collection_lock(collection_id):
        _write_json(_manifest_path(collection_id), manifest)


def read_manifest(collection_id: str) -> dict[str, Any] | None:
    with collection_lock(collection_id):
        return _read_json(_manifest_path(collection_id))


def write_manifest(collection_id: str, manifest: dict[str, Any], *, bump: bool = True) -> dict[str, Any]:
    """Persist a manifest, optionally incrementing its revision. Caller holds the lock."""
    with collection_lock(collection_id):
        if bump:
            manifest["revision"] = int(manifest.get("revision", 0)) + 1
        manifest["updated_at"] = now_iso()
        _write_json(_manifest_path(collection_id), manifest)
    return manifest


# ---------------------------------------------------------------- review records


def read_review_record(collection_id: str, image_id: str) -> dict[str, Any] | None:
    with collection_lock(collection_id):
        return _read_json(review_record_path(collection_id, image_id))


def write_review_record(collection_id: str, record: dict[str, Any]) -> None:
    with collection_lock(collection_id):
        _write_json(review_record_path(collection_id, record["image_id"]), record)


def list_review_records(collection_id: str) -> list[dict[str, Any]]:
    """All review records sorted by ascending upload_index (the permanent order)."""
    with collection_lock(collection_id):
        directory = collection_dir(collection_id) / "images"
        if not directory.is_dir():
            return []
        records: list[dict[str, Any]] = []
        for path in directory.glob("*.review.json"):
            image_id = path.name[: -len(".review.json")]
            if not IMAGE_ID_PATTERN.fullmatch(image_id):
                continue
            record = _read_json(path)
            if record is not None:
                records.append(record)
        records.sort(key=lambda item: int(item.get("upload_index", 0)))
        return records


# ---------------------------------------------------------------- binary assets


def save_review_image(collection_id: str, image_id: str, content: bytes) -> Path:
    path = review_image_path(collection_id, image_id)
    atomic_write_bytes(path, content)
    return path


def get_review_image_file(collection_id: str, image_id: str) -> Path | None:
    path = review_image_path(collection_id, image_id)
    return path if path.is_file() else None


def delete_review_image(collection_id: str, image_id: str) -> None:
    path = review_image_path(collection_id, image_id)
    if path.exists():
        path.unlink()


def save_thumbnail(collection_id: str, image_id: str, max_edge: int, content: bytes) -> Path:
    path = thumbnail_path(collection_id, image_id, max_edge)
    atomic_write_bytes(path, content)
    return path


def get_thumbnail_file(collection_id: str, image_id: str, max_edge: int) -> Path | None:
    path = thumbnail_path(collection_id, image_id, max_edge)
    return path if path.is_file() else None


def delete_thumbnails(collection_id: str, image_id: str) -> None:
    validate_image_id(image_id)
    directory = collection_dir(collection_id) / "thumbnails"
    if not directory.is_dir():
        return
    for path in directory.glob(f"{image_id}_*.jpg"):
        try:
            path.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------- lifecycle


def delete_collection_dir(collection_id: str) -> None:
    directory = collection_dir(collection_id)
    if directory.exists():
        shutil.rmtree(directory)


def list_collection_ids() -> list[str]:
    root = settings.collections_storage_path
    if not root.is_dir():
        return []
    return sorted(
        entry.name
        for entry in root.iterdir()
        if entry.is_dir() and IMAGE_ID_PATTERN.fullmatch(entry.name)
    )
