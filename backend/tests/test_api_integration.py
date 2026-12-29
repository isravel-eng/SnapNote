from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from app.core.config import settings
from app.storage.local_storage import save_metadata, save_original


def _create_board_bytes(image_format: str = "PNG") -> bytes:
    scene = np.full((240, 360, 3), 45, dtype=np.uint8)
    pts = np.array([[45, 35], [315, 30], [325, 205], [35, 200]], dtype=np.int32)
    cv2.fillPoly(scene, [pts], (242, 242, 242))
    cv2.polylines(scene, [pts], True, (15, 15, 15), 3)
    cv2.putText(
        scene,
        "SNAP",
        (120, 130),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.0,
        (20, 40, 200),
        2,
    )
    buffer = BytesIO()
    Image.fromarray(scene, mode="RGB").save(buffer, format=image_format)
    return buffer.getvalue()


@pytest.mark.parametrize(
    "image_format,filename,mime",
    [
        ("PNG", "board.png", "image/png"),
        ("JPEG", "board.jpg", "image/jpeg"),
        ("WEBP", "board.webp", "image/webp"),
    ],
)
def test_api_upload_process_retrieve_all_variants_and_delete(
    client, image_format, filename, mime
):
    raw_bytes = _create_board_bytes(image_format)

    upload_resp = client.post(
        "/api/v1/processing/upload",
        files={"file": (filename, raw_bytes, mime)},
    )
    assert upload_resp.status_code == 201
    payload = upload_resp.json()

    assert payload["success"] is True
    assert payload["status"] == "uploaded"
    assert payload["processing_status"] == "completed"
    image_id = payload["image_id"]
    assert payload["image"]["image_id"] == image_id

    outputs = payload["outputs"]
    assert outputs["original"] == f"/api/v1/processing/{image_id}/original"
    assert outputs["rectified"] == f"/api/v1/processing/{image_id}/rectified"
    assert outputs["enhanced"] == f"/api/v1/processing/{image_id}/enhanced"
    assert outputs["segmented"] == f"/api/v1/processing/{image_id}/segmented"
    assert outputs["compressed"] == f"/api/v1/processing/{image_id}/compressed"

    # Timeline and metrics present
    assert len(payload["timeline"]["stages"]) == 6
    assert payload["metrics"]["input_size_bytes"] == len(raw_bytes)
    assert payload["metrics"]["raw_image_size_bytes"] == 240 * 360 * 3
    assert payload["metrics"]["board_detected"] is True
    assert payload["metrics"]["rectification_applied"] is True

    # Retrieve metadata endpoint
    meta_resp = client.get(f"/api/v1/processing/{image_id}")
    assert meta_resp.status_code == 200
    meta_json = meta_resp.json()
    assert meta_json["processing_status"] == "completed"
    assert meta_json["outputs"] == outputs

    # Retrieve original
    orig_resp = client.get(outputs["original"])
    assert orig_resp.status_code == 200
    assert orig_resp.content == raw_bytes
    assert orig_resp.headers["content-type"] == mime

    # Retrieve rectified PNG
    rect_resp = client.get(outputs["rectified"])
    assert rect_resp.status_code == 200
    assert rect_resp.headers["content-type"] == "image/png"
    with Image.open(BytesIO(rect_resp.content)) as rect_img:
        assert rect_img.format == "PNG"
        assert rect_img.mode == "RGB"

    # Retrieve enhanced PNG
    enh_resp = client.get(outputs["enhanced"])
    assert enh_resp.status_code == 200
    assert enh_resp.headers["content-type"] == "image/png"
    with Image.open(BytesIO(enh_resp.content)) as enh_img:
        assert enh_img.format == "PNG"
        assert enh_img.mode == "RGB"

    # Retrieve segmented single-channel PNG
    seg_resp = client.get(outputs["segmented"])
    assert seg_resp.status_code == 200
    assert seg_resp.headers["content-type"] == "image/png"
    with Image.open(BytesIO(seg_resp.content)) as seg_img:
        assert seg_img.format == "PNG"
        assert seg_img.mode == "L"

    # Retrieve compressed JPEG
    comp_resp = client.get(outputs["compressed"])
    assert comp_resp.status_code == 200
    assert comp_resp.headers["content-type"] == "image/jpeg"
    with Image.open(BytesIO(comp_resp.content)) as comp_img:
        assert comp_img.format == "JPEG"
        assert comp_img.mode == "RGB"

    # Delete removes original, processed dir, and metadata
    del_resp = client.delete(f"/api/v1/processing/{image_id}")
    assert del_resp.status_code == 200
    assert not (settings.processed_storage_path / image_id).exists()
    assert not (settings.metadata_storage_path / f"{image_id}.json").exists()
    assert list(settings.original_storage_path.glob(f"{image_id}.*")) == []

    # Subsequent retrieval returns 404
    assert client.get(f"/api/v1/processing/{image_id}").status_code == 404
    assert client.get(outputs["rectified"]).status_code == 404


def test_api_upload_with_disabled_segmentation_and_webp_manual_corners(client):
    raw_bytes = _create_board_bytes("PNG")
    manual_corners = "[[45, 35], [315, 30], [325, 205], [35, 200]]"

    resp = client.post(
        "/api/v1/processing/upload",
        files={"file": ("board.png", raw_bytes, "image/png")},
        data={
            "manual_corners": manual_corners,
            "enable_segmentation": "false",
            "output_format": "WEBP",
            "compression_quality": "80",
        },
    )
    assert resp.status_code == 201
    payload = resp.json()
    image_id = payload["image_id"]

    assert payload["metrics"]["manual_correction"] is True
    assert payload["outputs"]["segmented"] is None
    assert payload["timeline"]["stages"][3]["status"] == "skipped"

    seg_resp = client.get(f"/api/v1/processing/{image_id}/segmented")
    assert seg_resp.status_code == 404

    comp_resp = client.get(f"/api/v1/processing/{image_id}/compressed")
    assert comp_resp.status_code == 200
    assert comp_resp.headers["content-type"] == "image/webp"


def test_api_error_handling_for_invalid_variants_and_corners(client):
    raw_bytes = _create_board_bytes("PNG")

    bad_corners = client.post(
        "/api/v1/processing/upload",
        files={"file": ("board.png", raw_bytes, "image/png")},
        data={"manual_corners": "not-json"},
    )
    assert bad_corners.status_code == 400

    upload_resp = client.post(
        "/api/v1/processing/upload",
        files={"file": ("board.png", raw_bytes, "image/png")},
    )
    image_id = upload_resp.json()["image_id"]

    bad_variant = client.get(f"/api/v1/processing/{image_id}/thumbnail")
    assert bad_variant.status_code == 400

    bad_id = client.get("/api/v1/processing/bad-id/rectified")
    assert bad_id.status_code == 400

    missing_id = "c" * 32
    assert client.get(f"/api/v1/processing/{missing_id}/enhanced").status_code == 404


def test_api_legacy_metadata_compatibility(client):
    legacy_id = "d" * 32
    raw_bytes = _create_board_bytes("WEBP")
    save_original(legacy_id, "webp", raw_bytes)
    save_metadata(
        legacy_id,
        {
            "image_id": legacy_id,
            "original_filename": "legacy.webp",
            "format": "WEBP",
            "width": 360,
            "height": 240,
            "channels": 3,
            "size_bytes": len(raw_bytes),
        },
    )

    meta_resp = client.get(f"/api/v1/processing/{legacy_id}")
    assert meta_resp.status_code == 200
    assert meta_resp.json()["outputs"]["original"] == f"/api/v1/processing/{legacy_id}/original"

    orig_resp = client.get(f"/api/v1/processing/{legacy_id}/original")
    assert orig_resp.status_code == 200
    assert orig_resp.content == raw_bytes

    rect_resp = client.get(f"/api/v1/processing/{legacy_id}/rectified")
    assert rect_resp.status_code == 404


def test_api_processing_failure_retains_original_and_failure_metadata(
    client, monkeypatch
):
    from app.pipeline import orchestrator

    def fail_enhance(*args, **kwargs):
        raise RuntimeError("Simulated enhancement error")

    monkeypatch.setattr(orchestrator, "enhance_image", fail_enhance)

    raw_bytes = _create_board_bytes("PNG")
    resp = client.post(
        "/api/v1/processing/upload",
        files={"file": ("board.png", raw_bytes, "image/png")},
    )
    assert resp.status_code == 500

    # Original and failure metadata are retained on disk
    metadata_files = list(settings.metadata_storage_path.glob("*.json"))
    assert len(metadata_files) == 1
    failed_id = metadata_files[0].stem

    meta_resp = client.get(f"/api/v1/processing/{failed_id}")
    assert meta_resp.status_code == 200
    assert meta_resp.json()["processing_status"] == "failed"
    assert meta_resp.json()["error"]["stage"] == "enhancement"

    orig_resp = client.get(f"/api/v1/processing/{failed_id}/original")
    assert orig_resp.status_code == 200
    assert orig_resp.content == raw_bytes
