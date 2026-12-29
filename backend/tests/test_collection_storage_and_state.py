"""Unit tests for collection state machine, filesystem storage, TTL and recovery."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import settings
from app.core.exceptions import SnapNoteError
from app.services import collection_state as state
from app.services.collection_service import cleanup_expired_collections, create_collection
from app.storage.collection_storage import (
    create_manifest,
    list_collection_ids,
    list_review_records,
    new_manifest,
    read_manifest,
    review_record_path,
    write_manifest,
    write_review_record,
)
from app.storage.local_storage import initialize_storage


def test_collection_state_transitions_and_progress_consistency():
    assert state.can_transition("created", "reviewing") is True
    assert state.can_transition("reviewing", "ready_for_processing") is True
    assert state.can_transition("ready_for_processing", "processing") is True
    assert state.can_transition("processing", "completed") is True
    assert state.can_transition("processing", "partially_completed") is True
    assert state.can_transition("partially_completed", "processing") is True
    assert state.can_transition("created", "processing") is False
    assert state.can_transition("completed", "reviewing") is False

    records = [
        {"image_id": "1" * 32, "upload_index": 0, "review_status": "approved", "processing_status": "completed"},
        {"image_id": "2" * 32, "upload_index": 1, "review_status": "approved", "processing_status": "processing"},
        {"image_id": "3" * 32, "upload_index": 2, "review_status": "approved", "processing_status": "queued"},
        {"image_id": "4" * 32, "upload_index": 3, "review_status": "approved", "processing_status": "failed"},
        {"image_id": "5" * 32, "upload_index": 4, "review_status": "rejected", "processing_status": "skipped"},
    ]
    counts = state.compute_counts(records)
    assert counts == {
        "uploaded": 5,
        "in_review": 0,
        "approved": 4,
        "rejected": 1,
        "queued": 1,
        "processing": 1,
        "completed": 1,
        "failed": 1,
    }
    rev = state.review_progress(counts)
    assert rev == {
        "reviewed": 5,
        "total": 5,
        "label": "5 / 5 images reviewed",
        "all_reviewed": True,
    }
    proc = state.processing_progress(counts)
    assert proc["queued"] == 1
    assert proc["processing"] == 1
    assert proc["in_flight"] == proc["queued"] + proc["processing"] == 2
    assert proc["percent"] == 50.0
    assert proc["finished"] is False
    assert state.derive_terminal_status(counts) is None

    # Approved but not yet started must report finished=False
    not_started = state.compute_counts([
        {"image_id": "1" * 32, "upload_index": 0, "review_status": "approved", "processing_status": "not_started"},
    ])
    not_started_proc = state.processing_progress(not_started)
    assert not_started_proc["total"] == 1
    assert not_started_proc["in_flight"] == 0
    assert not_started_proc["finished"] is False

    positions = state.display_positions(records)
    assert positions["5" * 32] is None
    assert [positions[f"{i}" * 32] for i in (1, 2, 3, 4)] == [1, 2, 3, 4]


def test_collection_storage_atomic_persistence_ordering_and_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_ROOT", str(tmp_path / "storage"))
    initialize_storage()

    cid = "a" * 32
    manifest = new_manifest(
        cid,
        "Lecture 1",
        {"enable_segmentation": True, "output_format": "JPEG", "compression_quality": 90},
    )
    create_manifest(manifest)

    loaded = read_manifest(cid)
    assert loaded is not None
    assert loaded["collection_id"] == cid
    assert loaded["revision"] == 1
    assert cid in list_collection_ids()

    # Write records out of order; list_review_records must sort by upload_index
    write_review_record(cid, {"image_id": "2" * 32, "upload_index": 5, "review_status": "in_review"})
    write_review_record(cid, {"image_id": "1" * 32, "upload_index": 1, "review_status": "in_review"})
    write_review_record(cid, {"image_id": "3" * 32, "upload_index": 3, "review_status": "in_review"})

    ordered = list_review_records(cid)
    assert [r["upload_index"] for r in ordered] == [1, 3, 5]

    for bad_id in ("../escape", "not-hex", "A" * 32, "a" * 31, "a/b"):
        with pytest.raises(SnapNoteError) as exc_info:
            read_manifest(bad_id)
        assert exc_info.value.status_code == 400
        assert exc_info.value.code == "INVALID_COLLECTION_ID"

    with pytest.raises(SnapNoteError) as exc_info:
        review_record_path(cid, "../evil")
    assert exc_info.value.status_code == 400


def test_idle_collection_ttl_cleanup_skips_processing(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_ROOT", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "COLLECTION_IDLE_TTL_HOURS", 72)
    initialize_storage()

    old_view = create_collection(None)
    old_id = old_view["collection_id"]
    active_view = create_collection(None)
    active_id = active_view["collection_id"]
    fresh_view = create_collection(None)
    fresh_id = fresh_view["collection_id"]

    stale_time = (datetime.now(timezone.utc) - timedelta(hours=73)).isoformat()

    for cid, status in ((old_id, "reviewing"), (active_id, "processing")):
        m = read_manifest(cid)
        m["status"] = status
        write_manifest(cid, m, bump=False)
        # Overwrite updated_at directly so TTL triggers
        m = read_manifest(cid)
        m["updated_at"] = stale_time
        from app.storage.collection_storage import _manifest_path, _write_json

        _write_json(_manifest_path(cid), m)

    removed = cleanup_expired_collections()
    assert old_id in removed
    assert active_id not in removed
    assert fresh_id not in removed
    assert read_manifest(old_id) is None
    assert read_manifest(active_id) is not None
    assert read_manifest(fresh_id) is not None
