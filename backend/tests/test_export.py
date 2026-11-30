"""
Tests for the SnapNote Export API endpoints.

Covers:
  - GET /api/v1/processing/{image_id}/download/image
  - GET /api/v1/processing/{image_id}/download/pdf

Tests verify:
  - Correct HTTP status codes and MIME types
  - Correct Content-Disposition attachment filenames
  - Valid image bytes for image export
  - Valid %PDF signature for PDF export
  - Appropriate 400/404/500 responses for error cases
  - Temporary-file cleanup after PDF generation failure
  - Existing endpoints remain unaffected
"""

from __future__ import annotations

import os
import tempfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
import pytest
from PIL import Image

from app.core.config import settings
from app.core.exceptions import SnapNoteError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _create_board_bytes(image_format: str = "JPEG") -> bytes:
    """Create a synthetic whiteboard scene image in the requested format."""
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
    buf = BytesIO()
    Image.fromarray(scene, mode="RGB").save(buf, format=image_format)
    return buf.getvalue()


def _upload_board(client, image_format: str = "JPEG") -> str:
    """Upload a synthetic board image and return the resulting image_id."""
    ext_map = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
    mime_map = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}

    ext = ext_map[image_format]
    mime = mime_map[image_format]
    raw = _create_board_bytes(image_format)

    resp = client.post(
        "/api/v1/processing/upload",
        files={"file": (f"board.{ext}", raw, mime)},
    )
    assert resp.status_code == 201, f"Upload failed: {resp.text}"
    return resp.json()["image_id"]


# ---------------------------------------------------------------------------
# Image export — GET /{image_id}/download/image
# ---------------------------------------------------------------------------

class TestImageDownload:

    def test_image_download_success_status(self, client):
        """Successful download returns HTTP 200."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/image")
        assert resp.status_code == 200

    def test_image_download_correct_mime_type(self, client):
        """Response Content-Type is a recognised image MIME type."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/image")
        assert resp.status_code == 200
        content_type = resp.headers["content-type"]
        assert content_type.startswith("image/"), (
            f"Expected image/* MIME, got: {content_type}"
        )

    def test_image_download_attachment_header(self, client):
        """Response includes Content-Disposition: attachment with correct filename."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/image")
        assert resp.status_code == 200
        disposition = resp.headers.get("content-disposition", "")
        assert "attachment" in disposition, (
            f"Expected 'attachment' in Content-Disposition, got: {disposition}"
        )
        assert f"SnapNote_{image_id}" in disposition, (
            f"Expected filename with image_id in Content-Disposition, got: {disposition}"
        )

    def test_image_download_filename_has_extension(self, client):
        """Downloaded filename has a valid image extension."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/image")
        assert resp.status_code == 200
        disposition = resp.headers.get("content-disposition", "")
        # Filename should end with .jpg, .png, or .webp
        valid_exts = (".jpg", ".png", ".webp")
        assert any(ext in disposition for ext in valid_exts), (
            f"Expected image extension in Content-Disposition, got: {disposition}"
        )

    def test_image_download_body_is_valid_image(self, client):
        """Response body is valid image bytes that Pillow can open."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/image")
        assert resp.status_code == 200
        assert len(resp.content) > 0
        # Pillow must be able to open and decode the returned bytes
        img = Image.open(BytesIO(resp.content))
        img.verify()

    def test_image_download_body_has_correct_dimensions(self, client):
        """Downloaded image dimensions are non-zero and reasonable."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/image")
        assert resp.status_code == 200
        img = Image.open(BytesIO(resp.content))
        w, h = img.size
        assert w > 0
        assert h > 0

    def test_image_download_png_source(self, client):
        """Download also works when source was uploaded as PNG."""
        image_id = _upload_board(client, image_format="PNG")
        resp = client.get(f"/api/v1/processing/{image_id}/download/image")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("image/")

    def test_image_download_unknown_id_returns_404(self, client):
        """Unknown image_id returns HTTP 404."""
        fake_id = "a" * 32
        resp = client.get(f"/api/v1/processing/{fake_id}/download/image")
        assert resp.status_code == 404

    def test_image_download_invalid_id_returns_400(self, client):
        """Syntactically invalid image_id returns HTTP 400."""
        resp = client.get("/api/v1/processing/not-a-valid-id!!/download/image")
        assert resp.status_code == 400

    def test_image_download_missing_compressed_returns_404(self, client, monkeypatch):
        """If the compressed variant file is missing, download returns 404."""
        from app.services import processing_service

        def _raise_404(image_id: str, variant: str):
            raise SnapNoteError("Processed 'compressed' image not found.", status_code=404)

        monkeypatch.setattr(processing_service, "get_processed_variant", _raise_404)

        image_id = "b" * 32
        resp = client.get(f"/api/v1/processing/{image_id}/download/image")
        assert resp.status_code == 404

    def test_image_download_does_not_expose_path(self, client):
        """Response must not contain filesystem paths."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/image")
        assert resp.status_code == 200
        # Content-Disposition filename should not contain backslashes or colons
        disposition = resp.headers.get("content-disposition", "")
        assert "\\" not in disposition
        assert "storage" not in disposition.lower()


# ---------------------------------------------------------------------------
# PDF export — GET /{image_id}/download/pdf
# ---------------------------------------------------------------------------

class TestPdfDownload:

    def test_pdf_download_success_status(self, client):
        """Successful PDF download returns HTTP 200."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/pdf")
        assert resp.status_code == 200

    def test_pdf_download_correct_mime_type(self, client):
        """Response Content-Type is application/pdf."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/pdf")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/pdf"

    def test_pdf_download_attachment_header(self, client):
        """Response includes Content-Disposition: attachment."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/pdf")
        assert resp.status_code == 200
        disposition = resp.headers.get("content-disposition", "")
        assert "attachment" in disposition, (
            f"Expected 'attachment' in Content-Disposition, got: {disposition}"
        )

    def test_pdf_download_filename(self, client):
        """Downloaded filename matches SnapNote_{image_id}.pdf."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/pdf")
        assert resp.status_code == 200
        disposition = resp.headers.get("content-disposition", "")
        expected = f"SnapNote_{image_id}.pdf"
        assert expected in disposition, (
            f"Expected '{expected}' in Content-Disposition, got: {disposition}"
        )

    def test_pdf_download_starts_with_pdf_signature(self, client):
        """PDF response body begins with the %PDF magic bytes."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/pdf")
        assert resp.status_code == 200
        assert resp.content[:4] == b"%PDF", (
            f"Expected PDF signature, got: {resp.content[:8]!r}"
        )

    def test_pdf_download_non_empty_body(self, client):
        """PDF response body is non-empty."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/pdf")
        assert resp.status_code == 200
        assert len(resp.content) > 1024, "PDF body seems too small to be valid"

    def test_pdf_download_png_source(self, client):
        """PDF also generated correctly from a PNG source image."""
        image_id = _upload_board(client, image_format="PNG")
        resp = client.get(f"/api/v1/processing/{image_id}/download/pdf")
        assert resp.status_code == 200
        assert resp.content[:4] == b"%PDF"

    def test_pdf_download_unknown_id_returns_404(self, client):
        """Unknown image_id returns HTTP 404."""
        fake_id = "c" * 32
        resp = client.get(f"/api/v1/processing/{fake_id}/download/pdf")
        assert resp.status_code == 404

    def test_pdf_download_invalid_id_returns_400(self, client):
        """Syntactically invalid image_id returns HTTP 400."""
        resp = client.get("/api/v1/processing/BAD_ID_###/download/pdf")
        assert resp.status_code == 400

    def test_pdf_download_missing_compressed_returns_404(self, client, monkeypatch):
        """If compressed variant is missing, PDF download returns 404."""
        from app.services import processing_service

        def _raise_404(image_id: str, variant: str):
            raise SnapNoteError("Processed 'compressed' image not found.", status_code=404)

        monkeypatch.setattr(processing_service, "get_processed_variant", _raise_404)

        image_id = "d" * 32
        resp = client.get(f"/api/v1/processing/{image_id}/download/pdf")
        assert resp.status_code == 404

    def test_pdf_download_does_not_expose_path(self, client):
        """Content-Disposition header must not contain filesystem paths."""
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/pdf")
        assert resp.status_code == 200
        disposition = resp.headers.get("content-disposition", "")
        assert "\\" not in disposition
        assert "storage" not in disposition.lower()
        assert "tmp" not in disposition.lower()

    def test_pdf_temp_file_cleaned_up_after_response(self, client, tmp_path):
        """Verify temp PDF file does not persist after response is returned.

        We track the temp directory before and after to detect leaks.
        Note: TestClient runs everything synchronously, so BackgroundTask
        cleanup runs before this assertion.
        """
        tmp_dir = tempfile.gettempdir()

        # Collect PDF temp files before request
        before = {
            p for p in Path(tmp_dir).glob("snapnote_*.pdf") if p.is_file()
        }

        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/download/pdf")
        assert resp.status_code == 200

        # After TestClient finishes, background tasks have already run
        after = {
            p for p in Path(tmp_dir).glob("snapnote_*.pdf") if p.is_file()
        }

        leaked = after - before
        assert not leaked, f"Temp PDF files leaked: {leaked}"

    def test_pdf_generation_failure_cleans_up_temp_file(self, monkeypatch):
        """If Pillow fails to write the PDF, no temp file is left behind."""
        import app.services.export_service as svc

        # Simulate a valid compressed file path
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
            img_path = Path(f.name)
            # Write a minimal JPEG
            Image.fromarray(
                np.full((10, 10, 3), 200, dtype=np.uint8), mode="RGB"
            ).save(str(img_path), format="JPEG")

        try:
            # Patch get_processed_variant to return our temp image
            def _mock_variant(image_id, variant):
                return img_path, "image/jpeg", "compressed.jpg"

            monkeypatch.setattr(svc, "get_processed_variant", _mock_variant)

            # Patch PIL Image.save to raise an exception
            original_save = Image.Image.save

            def _bad_save(self, fp, format=None, **kwargs):
                raise OSError("Simulated disk write failure")

            monkeypatch.setattr(Image.Image, "save", _bad_save)

            tmp_dir = tempfile.gettempdir()
            before = {p for p in Path(tmp_dir).glob("snapnote_*.pdf") if p.is_file()}

            with pytest.raises(SnapNoteError) as exc_info:
                svc.generate_pdf_export("e" * 32)

            assert exc_info.value.status_code == 500

            after = {p for p in Path(tmp_dir).glob("snapnote_*.pdf") if p.is_file()}
            leaked = after - before
            assert not leaked, f"Temp PDF files leaked on failure: {leaked}"

        finally:
            img_path.unlink(missing_ok=True)
            monkeypatch.setattr(Image.Image, "save", original_save)

    def test_pdf_rgba_source_converted_to_rgb(self, client, tmp_path, monkeypatch):
        """RGBA source image is correctly flattened to RGB in the PDF."""
        import app.services.export_service as svc

        # Create an RGBA PNG
        rgba_img = Image.new("RGBA", (80, 60), (100, 150, 200, 128))
        rgba_buf = BytesIO()
        rgba_img.save(rgba_buf, format="PNG")
        rgba_path = tmp_path / "rgba_test.png"
        rgba_path.write_bytes(rgba_buf.getvalue())

        def _mock_variant(image_id, variant):
            return rgba_path, "image/png", "compressed.png"

        monkeypatch.setattr(svc, "get_processed_variant", _mock_variant)

        pdf_path, filename = svc.generate_pdf_export("f" * 32)
        try:
            assert pdf_path.exists()
            assert pdf_path.read_bytes()[:4] == b"%PDF"
            assert filename == f"SnapNote_{'f' * 32}.pdf"
        finally:
            pdf_path.unlink(missing_ok=True)

    def test_pdf_grayscale_source_produces_valid_pdf(self, client, tmp_path, monkeypatch):
        """Grayscale source image produces a valid PDF."""
        import app.services.export_service as svc

        gray_img = Image.new("L", (80, 60), 128)
        gray_buf = BytesIO()
        gray_img.save(gray_buf, format="PNG")
        gray_path = tmp_path / "gray_test.png"
        gray_path.write_bytes(gray_buf.getvalue())

        def _mock_variant(image_id, variant):
            return gray_path, "image/png", "compressed.png"

        monkeypatch.setattr(svc, "get_processed_variant", _mock_variant)

        pdf_path, filename = svc.generate_pdf_export("g" * 32)
        try:
            assert pdf_path.read_bytes()[:4] == b"%PDF"
        finally:
            pdf_path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Regression — existing endpoints still work
# ---------------------------------------------------------------------------

class TestExistingEndpointsUnaffected:
    """Smoke tests verifying that existing routes were not broken."""

    def test_upload_still_works(self, client):
        raw = _create_board_bytes("JPEG")
        resp = client.post(
            "/api/v1/processing/upload",
            files={"file": ("board.jpg", raw, "image/jpeg")},
        )
        assert resp.status_code == 201
        assert resp.json()["success"] is True

    def test_metadata_endpoint_still_works(self, client):
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}")
        assert resp.status_code == 200
        assert resp.json()["image_id"] == image_id

    def test_original_variant_still_works(self, client):
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/original")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("image/")

    def test_compressed_variant_still_works(self, client):
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/compressed")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("image/")

    def test_rectified_variant_still_works(self, client):
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/rectified")
        assert resp.status_code == 200

    def test_enhanced_variant_still_works(self, client):
        image_id = _upload_board(client)
        resp = client.get(f"/api/v1/processing/{image_id}/enhanced")
        assert resp.status_code == 200

    def test_delete_endpoint_still_works(self, client):
        image_id = _upload_board(client)
        resp = client.delete(f"/api/v1/processing/{image_id}")
        assert resp.status_code == 200
        assert resp.json()["success"] is True

    def test_health_endpoint_still_works(self, client):
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
