"""
Export service for SnapNote.

Provides image and PDF export functionality for processed images.
Exports only the final ``compressed`` variant.
"""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path

from PIL import Image

from app.core.exceptions import SnapNoteError
from app.services.processing_service import get_processed_variant

logger = logging.getLogger(__name__)

_EXPORT_VARIANT = "compressed"
_PDF_RESOLUTION_DPI = 150  # preserves readable whiteboard content


def get_image_export(image_id: str) -> tuple[Path, str, str]:
    """Return (file_path, media_type, download_filename) for the compressed image.

    The file is returned directly without re-encoding.

    Args:
        image_id: UUID hex string identifying the processed image.

    Returns:
        A 3-tuple of (compressed file path, MIME type, suggested filename).

    Raises:
        SnapNoteError: On invalid image ID, missing image, or missing variant.
    """
    variant_path, media_type, _internal_name = get_processed_variant(
        image_id, _EXPORT_VARIANT
    )

    extension = variant_path.suffix.lower().lstrip(".")
    download_filename = f"SnapNote_{image_id}.{extension}"

    return variant_path, media_type, download_filename


def generate_pdf_export(image_id: str) -> tuple[Path, str]:
    """Generate a single-page image-based PDF from the compressed variant.

    The PDF preserves the original image's aspect ratio and orientation.
    Transparency (alpha channel) is composited onto a white background.
    The PDF is NOT searchable — it contains no OCR text layer.

    Temporary file strategy (Windows-compatible):
      * Written to a ``NamedTemporaryFile`` with ``delete=False``.
      * File is *closed* before this function returns.
      * The caller is responsible for deleting the temp file after the
        HTTP response has been sent (use ``BackgroundTask``).

    Args:
        image_id: UUID hex string identifying the processed image.

    Returns:
        A 2-tuple of (temp PDF file path, suggested download filename).

    Raises:
        SnapNoteError: On invalid image ID, missing image, missing variant,
            corrupted source image, or PDF generation failure.
    """
    # Resolve the compressed variant (raises SnapNoteError on any lookup failure)
    variant_path, _media_type, _internal_name = get_processed_variant(
        image_id, _EXPORT_VARIANT
    )

    tmp_path: Path | None = None
    tmp_fd: int | None = None

    try:
        # Open source image with Pillow
        try:
            img = Image.open(variant_path)
            img.load()  # force decode — catch corrupt-file errors early
        except Exception as exc:
            logger.exception(
                "Failed to open compressed image for PDF export: %s", variant_path
            )
            raise SnapNoteError(
                "Compressed image is corrupted or in an unsupported format.",
                status_code=500,
            ) from exc

        # Flatten transparency onto white background when present
        if img.mode in ("RGBA", "LA", "PA"):
            background = Image.new("RGBA", img.size, (255, 255, 255, 255))
            if img.mode == "PA":
                img = img.convert("RGBA")
            background.paste(img, mask=img.split()[-1])  # alpha channel as mask
            img = background.convert("RGB")
        elif img.mode == "P":
            # Palette mode without alpha — convert to RGB
            img = img.convert("RGB")
        elif img.mode not in ("RGB", "L"):
            # Convert any other exotic mode to RGB
            img = img.convert("RGB")

        # Create a closed temporary file (Windows requires the file to be
        # closed before another process / FileResponse opens it)
        try:
            tmp_fd, tmp_path_str = tempfile.mkstemp(suffix=".pdf", prefix="snapnote_")
            tmp_path = Path(tmp_path_str)
        except OSError as exc:
            logger.exception("Failed to create temporary file for PDF export")
            raise SnapNoteError(
                "Failed to create temporary file for PDF generation.",
                status_code=500,
            ) from exc

        # Save as PDF through the open file descriptor then close it
        try:
            with os.fdopen(tmp_fd, "wb") as fh:
                tmp_fd = None  # ownership transferred to fh; prevent double-close
                img.save(fh, format="PDF", resolution=_PDF_RESOLUTION_DPI)
        except Exception as exc:
            logger.exception("Pillow failed to write PDF for image %s", image_id)
            raise SnapNoteError(
                "PDF generation failed.",
                status_code=500,
            ) from exc

        download_filename = f"SnapNote_{image_id}.pdf"
        logger.info("PDF export generated for image %s at %s", image_id, tmp_path)
        return tmp_path, download_filename

    except SnapNoteError:
        # Clean up temp file on any controlled failure
        _safe_delete(tmp_path)
        if tmp_fd is not None:
            try:
                os.close(tmp_fd)
            except OSError:
                pass
        raise

    except Exception as exc:
        _safe_delete(tmp_path)
        if tmp_fd is not None:
            try:
                os.close(tmp_fd)
            except OSError:
                pass
        logger.exception("Unexpected error during PDF export for image %s", image_id)
        raise SnapNoteError(
            "An unexpected error occurred during PDF export.",
            status_code=500,
        ) from exc


def _safe_delete(path: Path | None) -> None:
    """Delete a file, suppressing all errors (best-effort cleanup)."""
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        logger.warning("Could not delete temporary export file: %s", path)
