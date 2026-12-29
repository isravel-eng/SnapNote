"""Tests for collection PowerPoint (.pptx) export."""

import tempfile
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from pptx import Presentation

from app.core.constants import PPTX_MEDIA_TYPE
from app.pipeline import orchestrator
from app.services.collection_export_service import (
    SLIDE_HEIGHT_EMU,
    SLIDE_MARGIN_EMU,
    SLIDE_WIDTH_EMU,
)
from app.storage.collection_storage import begin_export, end_export
from app.storage.local_storage import get_variant_path


def _colored_board(
    color: tuple[int, int, int],
    width: int = 400,
    height: int = 300,
    fmt: str = "JPEG",
) -> bytes:
    """Create a board image whose interior has a unique color so slides can be identified."""
    scene = np.full((height, width, 3), 30, dtype=np.uint8)
    pts = np.array(
        [
            [int(width * 0.10), int(height * 0.10)],
            [int(width * 0.90), int(height * 0.10)],
            [int(width * 0.90), int(height * 0.90)],
            [int(width * 0.10), int(height * 0.90)],
        ],
        dtype=np.int32,
    )
    cv2.fillPoly(scene, [pts], color)
    cv2.polylines(scene, [pts], True, (10, 10, 10), 3)
    buf = BytesIO()
    Image.fromarray(scene, mode="RGB").save(buf, format=fmt)
    return buf.getvalue()


def test_pptx_export_slide_order_aspect_ratio_headers_and_cleanup(collection_client):
    cid = collection_client.post(
        "/api/v1/collections",
        json={"name": "Deck Test"},
    ).json()["collection_id"]

    # 5 uploads: landscape, portrait, rejected, square, wide landscape
    specs = [
        ("1.jpg", _colored_board((240, 200, 200), 420, 280), "image/jpeg"),
        ("2.jpg", _colored_board((200, 240, 200), 260, 400), "image/jpeg"),
        ("3_drop.jpg", _colored_board((180, 180, 180), 400, 300), "image/jpeg"),
        ("4.png", _colored_board((200, 200, 240), 320, 320, "PNG"), "image/png"),
        ("5.webp", _colored_board((240, 240, 190), 500, 220, "WEBP"), "image/webp"),
    ]
    up = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[("files", s) for s in specs],
    ).json()
    ids = [r["image"]["image_id"] for r in up["results"]]

    # Reject #3; approve #5, #4, #2, #1 in reverse order to prove slide order follows upload_index
    collection_client.delete(f"/api/v1/collections/{cid}/images/{ids[2]}")
    for iid in (ids[4], ids[3], ids[1], ids[0]):
        detail = collection_client.get(f"/api/v1/collections/{cid}/images/{iid}").json()["image"]
        corners = detail["review"]["suggested_corners"]
        resp = collection_client.put(
            f"/api/v1/collections/{cid}/images/{iid}/approval",
            json={"corners": corners},
        )
        assert resp.status_code == 200

    # Export before finalize -> 409 COLLECTION_NOT_READY
    early = collection_client.get(f"/api/v1/collections/{cid}/download/pptx")
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "COLLECTION_NOT_READY"

    collection_client.post(f"/api/v1/collections/{cid}/finalize")
    collection_client.post(f"/api/v1/collections/{cid}/process")

    tmp_dir = Path(tempfile.gettempdir())
    before_tmp = set(tmp_dir.glob("snapnote_*.pptx"))

    pptx_resp = collection_client.get(f"/api/v1/collections/{cid}/download/pptx")
    assert pptx_resp.status_code == 200
    assert pptx_resp.headers["content-type"] == PPTX_MEDIA_TYPE
    assert pptx_resp.headers["content-disposition"] == f'attachment; filename="SnapNote_{cid}.pptx"'
    assert pptx_resp.headers["x-snapnote-slide-count"] == "4"
    assert pptx_resp.headers["x-snapnote-export-partial"] == "false"
    assert pptx_resp.headers["x-snapnote-excluded-count"] == "0"

    # Temp file must be cleaned up by BackgroundTask
    after_tmp = set(tmp_dir.glob("snapnote_*.pptx"))
    assert not (after_tmp - before_tmp)

    prs = Presentation(BytesIO(pptx_resp.content))
    assert prs.slide_width == SLIDE_WIDTH_EMU
    assert prs.slide_height == SLIDE_HEIGHT_EMU
    assert len(prs.slides) == 4

    expected_ids = [ids[0], ids[1], ids[3], ids[4]]
    for slide, image_id in zip(prs.slides, expected_ids):
        assert len(slide.shapes) == 1
        picture = slide.shapes[0]
        compressed_path = get_variant_path(image_id, "compressed")
        assert compressed_path is not None
        # Exact compressed JPEG bytes embedded in original upload order
        assert picture.image.blob == compressed_path.read_bytes()

        with Image.open(compressed_path) as img:
            img_w, img_h = img.size
        # Aspect ratio preserved within 0.5%
        shape_ratio = picture.width / picture.height
        img_ratio = img_w / img_h
        assert abs(shape_ratio - img_ratio) / img_ratio < 0.005

        # Inside margins and no cropping
        assert picture.left >= SLIDE_MARGIN_EMU
        assert picture.top >= SLIDE_MARGIN_EMU
        assert picture.left + picture.width <= SLIDE_WIDTH_EMU - SLIDE_MARGIN_EMU + 2
        assert picture.top + picture.height <= SLIDE_HEIGHT_EMU - SLIDE_MARGIN_EMU + 2
        assert picture.crop_left == 0.0
        assert picture.crop_right == 0.0
        assert picture.crop_top == 0.0
        assert picture.crop_bottom == 0.0


def test_pptx_export_converts_webp_compressed_output_to_png(collection_client):
    cid = collection_client.post(
        "/api/v1/collections",
        json={"options": {"output_format": "WEBP", "compression_quality": 85}},
    ).json()["collection_id"]

    up = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[("files", ("w.png", _colored_board((210, 235, 210), 400, 300, "PNG"), "image/png"))],
    ).json()
    iid = up["results"][0]["image"]["image_id"]
    collection_client.put(
        f"/api/v1/collections/{cid}/images/{iid}/approval",
        json={"use_detected_corners": True},
    )
    collection_client.post(f"/api/v1/collections/{cid}/finalize")
    collection_client.post(f"/api/v1/collections/{cid}/process")

    compressed_path = get_variant_path(iid, "compressed")
    assert compressed_path is not None and compressed_path.suffix == ".webp"

    pptx_resp = collection_client.get(f"/api/v1/collections/{cid}/download/pptx")
    assert pptx_resp.status_code == 200
    prs = Presentation(BytesIO(pptx_resp.content))
    assert len(prs.slides) == 1
    blob = prs.slides[0].shapes[0].image.blob
    assert blob[:8] == b"\x89PNG\r\n\x1a\n"
    with Image.open(BytesIO(blob)) as embedded:
        assert embedded.format == "PNG"


def test_pptx_partial_export_require_complete_missing_file_and_busy_delete(
    collection_client, monkeypatch
):
    cid = collection_client.post("/api/v1/collections").json()["collection_id"]
    up = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[
            ("files", ("ok.jpg", _colored_board((230, 220, 210)), "image/jpeg")),
            ("files", ("fail.jpg", _colored_board((210, 220, 230)), "image/jpeg")),
        ],
    ).json()
    ok_id, fail_id = [r["image"]["image_id"] for r in up["results"]]
    for iid in (ok_id, fail_id):
        collection_client.put(
            f"/api/v1/collections/{cid}/images/{iid}/approval",
            json={"use_detected_corners": True},
        )
    collection_client.post(f"/api/v1/collections/{cid}/finalize")

    # Force second image to fail during enhancement
    original_enhance = orchestrator.enhance_image
    calls = {"n": 0}

    def fail_second(img):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("forced failure")
        return original_enhance(img)

    monkeypatch.setattr(orchestrator, "enhance_image", fail_second)
    collection_client.post(f"/api/v1/collections/{cid}/process")

    # Partial export allowed by default and flagged
    partial = collection_client.get(f"/api/v1/collections/{cid}/download/pptx")
    assert partial.status_code == 200
    assert partial.headers["x-snapnote-slide-count"] == "1"
    assert partial.headers["x-snapnote-export-partial"] == "true"
    assert partial.headers["x-snapnote-excluded-count"] == "1"

    # require_complete=true -> 409 EXPORT_INCOMPLETE
    strict = collection_client.get(
        f"/api/v1/collections/{cid}/download/pptx?require_complete=true"
    )
    assert strict.status_code == 409
    assert strict.json()["error"]["code"] == "EXPORT_INCOMPLETE"
    assert strict.json()["error"]["details"]["excluded"][0]["image_id"] == fail_id

    # Delete while an export is active -> 409 COLLECTION_BUSY
    begin_export(cid)
    try:
        busy = collection_client.delete(f"/api/v1/collections/{cid}")
        assert busy.status_code == 409
        assert busy.json()["error"]["code"] == "COLLECTION_BUSY"
    finally:
        end_export(cid)

    # Remove the only surviving compressed file -> 409 NO_EXPORTABLE_IMAGES (never silently skipped)
    ok_compressed = get_variant_path(ok_id, "compressed")
    assert ok_compressed is not None
    ok_compressed.unlink()
    none_left = collection_client.get(f"/api/v1/collections/{cid}/download/pptx")
    assert none_left.status_code == 409
    assert none_left.json()["error"]["code"] == "NO_EXPORTABLE_IMAGES"


def test_pptx_export_temp_cleanup_on_build_failure(collection_client, monkeypatch):
    cid = collection_client.post("/api/v1/collections").json()["collection_id"]
    up = collection_client.post(
        f"/api/v1/collections/{cid}/images",
        files=[("files", ("a.jpg", _colored_board((230, 230, 210)), "image/jpeg"))],
    ).json()
    iid = up["results"][0]["image"]["image_id"]
    collection_client.put(
        f"/api/v1/collections/{cid}/images/{iid}/approval",
        json={"use_detected_corners": True},
    )
    collection_client.post(f"/api/v1/collections/{cid}/finalize")
    collection_client.post(f"/api/v1/collections/{cid}/process")

    from pptx.presentation import Presentation as PresentationCls

    monkeypatch.setattr(
        PresentationCls,
        "save",
        lambda *_a, **_kw: (_ for _ in ()).throw(OSError("disk full")),
    )

    tmp_dir = Path(tempfile.gettempdir())
    before_tmp = set(tmp_dir.glob("snapnote_*.pptx"))

    resp = collection_client.get(f"/api/v1/collections/{cid}/download/pptx")
    assert resp.status_code == 500
    assert resp.json()["error"]["code"] == "EXPORT_FAILED"

    after_tmp = set(tmp_dir.glob("snapnote_*.pptx"))
    assert not (after_tmp - before_tmp)
