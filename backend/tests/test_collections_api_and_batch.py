"""End-to-end API tests for collections, uploads, review, approval and batch processing."""

import threading
import time
from io import BytesIO

import cv2
import numpy as np
from PIL import Image

from app.core.config import settings
from app.pipeline import orchestrator
from app.processing.geometry import rectify as rectify_mod
from app.services.batch_runner import get_runner, shutdown_runner
from app.services.collection_service import run_startup_recovery
from app.storage.collection_storage import (
    read_manifest,
    read_review_record,
    write_manifest,
    write_review_record,
)
from app.storage.local_storage import get_metadata, get_variant_path


def _board_bytes(
    label: str = "SNAP",
    fmt: str = "JPEG",
    width: int = 400,
    height: int = 300,
    portrait: bool = False,
    blank: bool = False,
) -> bytes:
    if portrait:
        width, height = 300, 440
    scene = np.full((height, width, 3), 210 if blank else 40, dtype=np.uint8)
    if not blank:
        pts = np.array(
            [
                [int(width * 0.12), int(height * 0.12)],
                [int(width * 0.88), int(height * 0.10)],
                [int(width * 0.90), int(height * 0.88)],
                [int(width * 0.10), int(height * 0.86)],
            ],
            dtype=np.int32,
        )
        cv2.fillPoly(scene, [pts], (242, 242, 242))
        cv2.polylines(scene, [pts], True, (15, 15, 15), 3)
        cv2.putText(
            scene,
            label,
            (int(width * 0.22), int(height * 0.55)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.9,
            (20, 40, 200),
            2,
        )
    buf = BytesIO()
    Image.fromarray(scene, mode="RGB").save(buf, format=fmt)
    return buf.getvalue()


def test_create_upload_duplicates_mixed_and_limits(collection_client, monkeypatch):
    create_resp = collection_client.post(
        "/api/v1/collections",
        json={"name": "Chemistry 101"},
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    cid = created["collection_id"]
    assert created["status"] == "created"
    assert created["name"] == "Chemistry 101"
    assert created["counts"]["uploaded"] == 0

    # Mixed upload: 2 valid + 1 corrupt in one request
    b1 = _board_bytes("ONE", "JPEG")
    b2 = _board_bytes("TWO", "PNG")
    up_resp = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[
            ("files", ("one.jpg", b1, "image/jpeg")),
            ("files", ("broken.jpg", b"not-an-image", "image/jpeg")),
            ("files", ("two.png", b2, "image/png")),
        ],
        data={"client_upload_ids": ["cid-1", "cid-bad", "cid-2"]},
    )
    assert up_resp.status_code == 201
    body = up_resp.json()
    assert [r["status"] for r in body["results"]] == ["accepted", "rejected", "accepted"]
    assert body["results"][0]["image"]["upload_index"] == 0
    assert body["results"][2]["image"]["upload_index"] == 1
    assert body["results"][1]["error"]["code"] == "INVALID_IMAGE"
    assert body["counts"]["uploaded"] == 2

    # Replay with same client_upload_id returns 200 duplicate, no extra image stored
    dup_resp = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[("files", ("one.jpg", b1, "image/jpeg"))],
        data={"client_upload_ids": ["cid-1"]},
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["results"][0]["status"] == "duplicate"
    assert dup_resp.json()["counts"]["uploaded"] == 2

    # All files rejected -> returns first error status with details.results
    bad_resp = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[("files", ("bad.bin", b"garbage", "application/octet-stream"))],
    )
    assert bad_resp.status_code == 400
    assert bad_resp.json()["success"] is False
    assert bad_resp.json()["error"]["details"]["results"][0]["status"] == "rejected"

    # client_upload_ids mismatch -> 400
    mismatch = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[
            ("files", ("a.jpg", b1, "image/jpeg")),
            ("files", ("b.jpg", b1, "image/jpeg")),
        ],
        data={"client_upload_ids": ["only-one"]},
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["error"]["code"] == "CLIENT_IDS_MISMATCH"

    # Per-request file limit
    monkeypatch.setattr(settings, "UPLOAD_MAX_FILES_PER_REQUEST", 2)
    too_many = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[
            ("files", ("1.jpg", b1, "image/jpeg")),
            ("files", ("2.jpg", b1, "image/jpeg")),
            ("files", ("3.jpg", b1, "image/jpeg")),
        ],
    )
    assert too_many.status_code == 400
    assert too_many.json()["error"]["code"] == "TOO_MANY_FILES"

    # Max images per collection
    monkeypatch.setattr(settings, "COLLECTION_MAX_IMAGES", 2)
    full = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[("files", ("extra.jpg", b1, "image/jpeg"))],
    )
    assert full.status_code == 409
    assert full.json()["error"]["code"] == "COLLECTION_FULL"

    # Max aggregate bytes
    monkeypatch.setattr(settings, "COLLECTION_MAX_IMAGES", 50)
    monkeypatch.setattr(settings, "COLLECTION_MAX_TOTAL_BYTES", len(b1) + len(b2) + 5)
    oversize_agg = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[("files", ("extra.jpg", b1, "image/jpeg"))],
    )
    assert oversize_agg.status_code == 413
    assert oversize_agg.json()["error"]["code"] == "COLLECTION_SIZE_LIMIT"


def test_review_preview_approval_rejection_and_no_early_warp(collection_client, monkeypatch):
    cid = collection_client.post("/api/v1/collections").json()["collection_id"]

    up = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[
            ("files", ("board.jpg", _board_bytes("A"), "image/jpeg")),
            ("files", ("blank.png", _board_bytes(fmt="PNG", blank=True), "image/png")),
            ("files", ("drop.jpg", _board_bytes("DROP"), "image/jpeg")),
        ],
    )
    assert up.status_code == 201
    img1 = up.json()["results"][0]["image"]["image_id"]
    img2 = up.json()["results"][1]["image"]["image_id"]
    img3 = up.json()["results"][2]["image"]["image_id"]

    # Review image & original work before processing
    rev_img = collection_client.get(f"/api/v1/collections/{cid}/images/{img1}/review-image")
    assert rev_img.status_code == 200
    assert rev_img.headers["content-type"] == "image/jpeg"
    assert rev_img.headers["x-decoded-width"] == "400"

    orig_img = collection_client.get(f"/api/v1/collections/{cid}/images/{img1}/original")
    assert orig_img.status_code == 200

    # Preview is stateless: no revision change, no files created, no enhancement run
    before_rev = collection_client.get(f"/api/v1/collections/{cid}").json()["revision"]
    enhance_calls = []
    monkeypatch.setattr(
        orchestrator,
        "enhance_image",
        lambda *a, **kw: (enhance_calls.append(1), (_ for _ in ()).throw(AssertionError("enhance ran"))),
    )
    prev = collection_client.post(
        f"/api/v1/collections/{cid}/images/{img1}/preview?max_edge=256",
        json={"corners": [[40, 30], [360, 30], [360, 270], [40, 270]]},
    )
    assert prev.status_code == 200
    assert prev.headers["content-type"] == "image/jpeg"
    assert prev.headers["x-final-width"] == "320"
    assert prev.headers["x-final-height"] == "240"
    assert not enhance_calls
    assert collection_client.get(f"/api/v1/collections/{cid}").json()["revision"] == before_rev

    # Invalid corners in preview -> 400 with machine-readable code
    bad_prev = collection_client.post(
        f"/api/v1/collections/{cid}/images/{img1}/preview",
        json={"corners": [[40, 30], [360, 270], [360, 30], [40, 270]]},  # bow-tie
    )
    assert bad_prev.status_code == 400
    assert bad_prev.json()["error"]["code"] == "CORNER_NOT_CONVEX"

    # Approval must NOT perform final perspective warp or create processed outputs
    warp_calls = []
    orig_warp = rectify_mod.warp_to_rectangle
    monkeypatch.setattr(
        rectify_mod,
        "warp_to_rectangle",
        lambda *a, **kw: (warp_calls.append(1), orig_warp(*a, **kw))[1],
    )

    # Approve image 1 with detected corners
    ap1 = collection_client.put(
        f"/api/v1/collections/{cid}/images/{img1}/approval",
        json={"use_detected_corners": True, "expected_review_revision": 1},
    )
    assert ap1.status_code == 200
    assert ap1.json()["idempotent_replay"] is False
    assert ap1.json()["image"]["manual_corners_used"] is False
    assert ap1.json()["image"]["review_revision"] == 2
    assert not warp_calls
    assert get_metadata(img1) is None

    # Idempotent replay with identical approval (even with stale expected_review_revision)
    ap1_dup = collection_client.put(
        f"/api/v1/collections/{cid}/images/{img1}/approval",
        json={"use_detected_corners": True, "expected_review_revision": 1},
    )
    assert ap1_dup.status_code == 200
    assert ap1_dup.json()["idempotent_replay"] is True
    assert ap1_dup.json()["image"]["review_revision"] == 2

    # Revision conflict when changing corners with a stale revision
    stale = collection_client.put(
        f"/api/v1/collections/{cid}/images/{img1}/approval",
        json={
            "corners": [[45, 35], [355, 35], [355, 265], [45, 265]],
            "expected_review_revision": 1,
        },
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "REVISION_CONFLICT"
    assert stale.json()["error"]["details"]["current_revision"] == 2

    # Image 2 had no detection -> use_detected_corners fails with 409
    no_det = collection_client.put(
        f"/api/v1/collections/{cid}/images/{img2}/approval",
        json={"use_detected_corners": True},
    )
    assert no_det.status_code == 409
    assert no_det.json()["error"]["code"] == "NO_DETECTED_CORNERS"

    # Manual fallback approval on image 2 (full frame)
    ap2 = collection_client.put(
        f"/api/v1/collections/{cid}/images/{img2}/approval",
        json={"corners": [[0, 0], [400, 0], [400, 300], [0, 300]]},
    )
    assert ap2.status_code == 200
    assert ap2.json()["image"]["review"]["corners_source"] == "full_frame_default"
    assert ap2.json()["image"]["manual_corners_used"] is False

    # Reject image 3 -> tombstone retained, original purged, repeat DELETE is 200
    rej = collection_client.delete(f"/api/v1/collections/{cid}/images/{img3}")
    assert rej.status_code == 200
    assert rej.json()["review_status"] == "rejected"
    assert rej.json()["review_progress"]["label"] == "3 / 3 images reviewed"
    assert collection_client.delete(f"/api/v1/collections/{cid}/images/{img3}").status_code == 200
    assert collection_client.get(f"/api/v1/collections/{cid}/images/{img3}/original").status_code == 404

    # Cannot approve a rejected image
    ap3 = collection_client.put(
        f"/api/v1/collections/{cid}/images/{img3}/approval",
        json={"corners": [[20, 20], [380, 20], [380, 280], [20, 280]]},
    )
    assert ap3.status_code == 409
    assert ap3.json()["error"]["code"] == "IMAGE_REJECTED"

    # Upload an extra image while still reviewing
    up_more = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[("files", ("portrait.jpg", _board_bytes("P", portrait=True), "image/jpeg"))],
    )
    assert up_more.status_code == 201
    img4 = up_more.json()["results"][0]["image"]["image_id"]
    assert up_more.json()["results"][0]["image"]["upload_index"] == 3
    assert up_more.json()["results"][0]["image"]["review"]["detection"]["status"] == "detected"

    # Finalize fails while img4 is unreviewed
    fin_err = collection_client.post(f"/api/v1/collections/{cid}/finalize")
    assert fin_err.status_code == 409
    assert fin_err.json()["error"]["code"] == "UNREVIEWED_IMAGES"
    assert fin_err.json()["error"]["details"]["image_ids"] == [img4]

    # Automatic unreviewed policies are disallowed in v1 (422 wrapped in SnapNote envelope)
    bad_policy = collection_client.post(
        f"/api/v1/collections/{cid}/finalize",
        json={"unreviewed_policy": "reject"},
    )
    assert bad_policy.status_code == 422
    assert bad_policy.json()["success"] is False
    assert bad_policy.json()["error"]["code"] == "VALIDATION_ERROR"

    # Cannot process before finalization
    early_proc = collection_client.post(f"/api/v1/collections/{cid}/process")
    assert early_proc.status_code == 409
    assert early_proc.json()["error"]["code"] == "COLLECTION_NOT_FINALIZED"


def test_batch_processing_order_single_rectification_isolation_and_retry(
    collection_client, monkeypatch
):
    cid = collection_client.post("/api/v1/collections").json()["collection_id"]
    up = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[
            ("files", ("first.jpg", _board_bytes("ONE"), "image/jpeg")),
            ("files", ("second.jpg", _board_bytes("TWO"), "image/jpeg")),
            ("files", ("third.jpg", _board_bytes("THREE"), "image/jpeg")),
        ],
    ).json()
    img1, img2, img3 = [r["image"]["image_id"] for r in up["results"]]

    # Approve in REVERSE order (img3 then img1) and reject img2
    assert collection_client.put(
        f"/api/v1/collections/{cid}/images/{img3}/approval",
        json={"use_detected_corners": True},
    ).status_code == 200
    assert collection_client.delete(f"/api/v1/collections/{cid}/images/{img2}").status_code == 200
    assert collection_client.put(
        f"/api/v1/collections/{cid}/images/{img1}/approval",
        json={"corners": [[45, 35], [355, 35], [355, 265], [45, 265]]},
    ).status_code == 200

    # Finalize (and verify idempotent replay + lock-out of further uploads)
    fin = collection_client.post(f"/api/v1/collections/{cid}/finalize")
    assert fin.status_code == 200
    assert fin.json()["status"] == "ready_for_processing"
    assert fin.json()["idempotent_replay"] is False
    fin2 = collection_client.post(f"/api/v1/collections/{cid}/finalize")
    assert fin2.status_code == 200
    assert fin2.json()["idempotent_replay"] is True
    assert collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[("files", ("late.jpg", _board_bytes("LATE"), "image/jpeg"))],
    ).status_code == 409

    # Fail img3 during enhancement on first attempt, then succeed on retry
    original_enhance = orchestrator.enhance_image
    original_warp = rectify_mod._warp_perspective
    pipeline_calls: list[str] = []
    warp_count = 0
    fail_once = {"remaining": 1}

    original_run_pipeline = orchestrator.run_pipeline

    def spy_run_pipeline(content, filename, image_id, config=None, **kwargs):
        pipeline_calls.append(image_id)
        return original_run_pipeline(content, filename, image_id, config, **kwargs)

    def flaky_enhance(img_rgb):
        # img3 is processed second (index 2 > index 0)
        if pipeline_calls[-1] == img3 and fail_once["remaining"] > 0:
            fail_once["remaining"] -= 1
            raise RuntimeError("transient enhancement error")
        return original_enhance(img_rgb)

    def spy_warp(img_bgr, pts):
        nonlocal warp_count
        warp_count += 1
        return original_warp(img_bgr, pts)

    import app.services.batch_runner as runner_mod

    monkeypatch.setattr(runner_mod, "run_pipeline", spy_run_pipeline)
    monkeypatch.setattr(orchestrator, "enhance_image", flaky_enhance)
    monkeypatch.setattr(rectify_mod, "_warp_perspective", spy_warp)

    proc = collection_client.post(f"/api/v1/collections/{cid}/process")
    assert proc.status_code == 202

    # Only approved images were processed, in upload_index order [img1, img3]; img2 skipped
    assert pipeline_calls == [img1, img3]
    assert get_metadata(img2) is None

    view = collection_client.get(f"/api/v1/collections/{cid}?view=full").json()
    assert view["status"] == "partially_completed"
    assert [i["image_id"] for i in view["images"]] == [img1, img2, img3]
    assert view["counts"]["completed"] == 1
    assert view["counts"]["failed"] == 1
    assert view["images"][0]["processing_status"] == "completed"
    assert view["images"][0]["manual_corners_used"] is True
    assert view["images"][0]["metrics"]["manual_correction"] is True
    assert view["images"][0]["timeline"] is not None
    assert view["images"][2]["processing_status"] == "failed"
    assert view["images"][2]["error"]["stage"] == "enhancement"

    # Legacy delete on a collection member must be blocked with 409
    legacy_del = collection_client.delete(f"/api/v1/processing/{img1}")
    assert legacy_del.status_code == 409
    assert legacy_del.json()["error"]["code"] == "IMAGE_IN_COLLECTION"

    # Legacy stage routes work for completed image
    for variant in ("rectified", "enhanced", "segmented", "compressed"):
        assert collection_client.get(view["images"][0]["outputs"][variant]).status_code == 200
    assert collection_client.get(view["images"][0]["thumbnail_url"]).status_code == 200

    # Duplicate /process without retry_failed returns 200 and does NOT re-run
    dup_proc = collection_client.post(f"/api/v1/collections/{cid}/process")
    assert dup_proc.status_code == 200
    assert pipeline_calls == [img1, img3]

    # Retry failed images: ONLY img3 runs; img1 is not reprocessed
    img1_compressed_before = get_variant_path(img1, "compressed").read_bytes()
    retry = collection_client.post(
        f"/api/v1/collections/{cid}/process",
        json={"retry_failed": True},
    )
    assert retry.status_code == 202
    assert pipeline_calls == [img1, img3, img3]
    assert get_variant_path(img1, "compressed").read_bytes() == img1_compressed_before

    # Exactly 1 rectification for img1, and 2 total attempts for img3 (1 failed + 1 succeeded)
    assert warp_count == 3

    final_view = collection_client.get(f"/api/v1/collections/{cid}").json()
    assert final_view["status"] == "completed"
    assert final_view["images"][2]["metrics"]["manual_correction"] is False  # used detected corners
    assert final_view["export"]["pptx_available"] is True
    assert final_view["export"]["partial"] is False

    # Retry when nothing failed -> 409
    no_retry = collection_client.post(
        f"/api/v1/collections/{cid}/process",
        json={"retry_failed": True},
    )
    assert no_retry.status_code == 409
    assert no_retry.json()["error"]["code"] == "NOTHING_TO_RETRY"

    # Delete collection removes everything including member images
    deleted = collection_client.delete(f"/api/v1/collections/{cid}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted_images"] == 2
    assert collection_client.get(f"/api/v1/collections/{cid}").status_code == 404
    assert collection_client.get(f"/api/v1/processing/{img1}").status_code == 404


def test_startup_recovery_resumes_interrupted_batch(collection_client):
    cid = collection_client.post("/api/v1/collections").json()["collection_id"]
    up = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[
            ("files", ("a.jpg", _board_bytes("A"), "image/jpeg")),
            ("files", ("b.jpg", _board_bytes("B"), "image/jpeg")),
        ],
    ).json()
    img1, img2 = [r["image"]["image_id"] for r in up["results"]]

    for iid in (img1, img2):
        assert collection_client.put(
            f"/api/v1/collections/{cid}/images/{iid}/approval",
            json={"use_detected_corners": True},
        ).status_code == 200
    assert collection_client.post(f"/api/v1/collections/{cid}/finalize").status_code == 200

    # Simulate crash mid-batch: manifest=processing, img1=processing, img2=queued
    manifest = read_manifest(cid)
    manifest["status"] = "processing"
    write_manifest(cid, manifest)
    r1 = read_review_record(cid, img1)
    r1["processing_status"] = "processing"
    write_review_record(cid, r1)
    r2 = read_review_record(cid, img2)
    r2["processing_status"] = "queued"
    write_review_record(cid, r2)

    run_startup_recovery()

    recovered = collection_client.get(f"/api/v1/collections/{cid}").json()
    assert recovered["status"] == "completed"
    assert recovered["counts"]["completed"] == 2


def test_threaded_batch_runner_respects_worker_limit(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app

    monkeypatch.setattr(settings, "STORAGE_ROOT", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "BATCH_EXECUTION_MODE", "threaded")
    monkeypatch.setattr(settings, "BATCH_MAX_WORKERS", 1)
    shutdown_runner()

    active = 0
    max_seen = 0
    guard = threading.Lock()
    original_run_pipeline = orchestrator.run_pipeline

    def slow_pipeline(*args, **kwargs):
        nonlocal active, max_seen
        with guard:
            active += 1
            max_seen = max(max_seen, active)
        time.sleep(0.05)
        try:
            return original_run_pipeline(*args, **kwargs)
        finally:
            with guard:
                active -= 1

    import app.services.batch_runner as runner_mod

    monkeypatch.setattr(runner_mod, "run_pipeline", slow_pipeline)

    with TestClient(app) as tc:
        cid = tc.post("/api/v1/collections").json()["collection_id"]
        up = tc.post(
            f"/api/v1/collections/{cid}/images",
            files=[
                ("files", (f"img{i}.jpg", _board_bytes(f"I{i}"), "image/jpeg"))
                for i in range(3)
            ],
        ).json()
        for r in up["results"]:
            tc.put(
                f"/api/v1/collections/{cid}/images/{r['image']['image_id']}/approval",
                json={"use_detected_corners": True},
            )
        tc.post(f"/api/v1/collections/{cid}/finalize")
        resp = tc.post(f"/api/v1/collections/{cid}/process")
        assert resp.status_code == 202

        deadline = time.time() + 15.0
        while time.time() < deadline:
            prog = tc.get(f"/api/v1/collections/{cid}/progress").json()
            if prog["status"] == "completed":
                break
            time.sleep(0.05)
        assert prog["status"] == "completed"
        assert max_seen == 1

    shutdown_runner()
