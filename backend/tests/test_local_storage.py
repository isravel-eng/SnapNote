import json

import pytest

from app.core.config import settings
from app.core.exceptions import SnapNoteError
from app.storage.local_storage import (
    delete_metadata,
    delete_original,
    delete_processed,
    get_metadata,
    get_original_path,
    get_relative_storage_path,
    get_variant_path,
    initialize_storage,
    save_metadata,
    save_original,
    save_processed,
)


@pytest.fixture
def isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_ROOT", str(tmp_path / "storage"))
    initialize_storage()
    return settings.storage_path


def test_storage_save_retrieve_and_delete_all_variants(isolated_storage):
    image_id = "0123456789abcdef0123456789abcdef"
    raw_bytes = b"original-raw-bytes-123"

    orig_path = save_original(image_id, "png", raw_bytes)
    assert orig_path.read_bytes() == raw_bytes
    assert get_original_path(image_id, "png") == orig_path

    rect_path = save_processed(image_id, "rectified", b"rect-png")
    enh_path = save_processed(image_id, "enhanced", b"enh-png")
    seg_path = save_processed(image_id, "segmented", b"seg-png")
    comp_path = save_processed(image_id, "compressed", b"comp-jpg", extension="jpg")

    assert get_variant_path(image_id, "rectified") == rect_path
    assert get_variant_path(image_id, "enhanced") == enh_path
    assert get_variant_path(image_id, "segmented") == seg_path
    assert get_variant_path(image_id, "compressed") == comp_path
    assert get_relative_storage_path(comp_path) == f"processed/{image_id}/compressed.jpg"

    meta_payload = {"image_id": image_id, "status": "completed"}
    save_metadata(image_id, meta_payload)
    assert get_metadata(image_id) == meta_payload

    delete_original(image_id, "png")
    delete_processed(image_id)
    delete_metadata(image_id)

    assert get_original_path(image_id, "png") is None
    assert get_variant_path(image_id, "rectified") is None
    assert get_variant_path(image_id, "compressed") is None
    assert get_metadata(image_id) is None
    assert not (settings.processed_storage_path / image_id).exists()


def test_storage_missing_variant_returns_none(isolated_storage):
    image_id = "fedcba9876543210fedcba9876543210"
    assert get_metadata(image_id) is None
    assert get_original_path(image_id, "jpg") is None
    assert get_variant_path(image_id, "segmented") is None
    assert get_variant_path(image_id, "compressed") is None


@pytest.mark.parametrize(
    "bad_id",
    [
        "../secret",
        "../../etc/passwd",
        "0123456789abcdef",
        "0123456789ABCDEF0123456789ABCDEF",
        "0123456789abcdef0123456789abcd/g",
        "",
    ],
)
def test_storage_rejects_invalid_and_traversal_image_ids(isolated_storage, bad_id):
    with pytest.raises(SnapNoteError):
        save_original(bad_id, "png", b"data")
    with pytest.raises(SnapNoteError):
        save_processed(bad_id, "rectified", b"data")
    with pytest.raises(SnapNoteError):
        get_variant_path(bad_id, "rectified")
    with pytest.raises(SnapNoteError):
        get_metadata(bad_id)


def test_storage_rejects_disallowed_variants_and_extensions(isolated_storage):
    image_id = "0123456789abcdef0123456789abcdef"

    with pytest.raises(SnapNoteError):
        save_processed(image_id, "unknown", b"data")
    with pytest.raises(SnapNoteError):
        save_processed(image_id, "rectified", b"data", extension="jpg")
    with pytest.raises(SnapNoteError):
        save_original(image_id, "exe", b"data")
    with pytest.raises(SnapNoteError):
        get_variant_path(image_id, "../originals")
