"""Collection PowerPoint export: one compressed image per slide, in upload order.

The deck is built on demand from the final compressed variants, written to a
closed temporary file (Windows-safe) and deleted by a background task after the
response. Images are added one at a time; WebP is converted to PNG in memory
because PowerPoint/python-pptx do not reliably embed WebP.
"""

import logging
import os
import tempfile
import time
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image
from pptx import Presentation

from app.core.constants import PPTX_MEDIA_TYPE
from app.core.exceptions import SnapNoteError
from app.services.collection_service import (
    conflict,
    effective_records,
    require_collection,
    select_exportable,
)
from app.storage.collection_storage import (
    begin_export,
    collection_lock,
    end_export,
    list_review_records,
)


logger = logging.getLogger(__name__)

SLIDE_WIDTH_EMU = 12_192_000   # 13.333 in (16:9)
SLIDE_HEIGHT_EMU = 6_858_000   # 7.5 in
SLIDE_MARGIN_EMU = 228_600     # 0.25 in
BLANK_LAYOUT_INDEX = 6

_EMBEDDABLE_FORMATS = {"JPEG", "PNG"}
_TEMP_PREFIX = "snapnote_"


def remove_temp_file(path: str | Path) -> None:
    """Best-effort deletion of a temporary export file."""
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not delete temporary export file: %s", path)


def sweep_stale_exports(max_age_seconds: int = 3600) -> int:
    """Remove leftover snapnote_* temp exports (e.g. after a client disconnect)."""
    removed = 0
    cutoff = time.time() - max_age_seconds
    temp_dir = Path(tempfile.gettempdir())
    for pattern in (f"{_TEMP_PREFIX}*.pptx", f"{_TEMP_PREFIX}*.pdf"):
        for path in temp_dir.glob(pattern):
            try:
                if path.is_file() and path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except OSError:
                continue
    return removed


def contain_fit(image_width: int, image_height: int) -> tuple[int, int, int, int]:
    """Return (left, top, width, height) in EMU: centred, aspect-preserving, no crop."""
    available_width = SLIDE_WIDTH_EMU - 2 * SLIDE_MARGIN_EMU
    available_height = SLIDE_HEIGHT_EMU - 2 * SLIDE_MARGIN_EMU
    scale = min(available_width / image_width, available_height / image_height)
    width = max(1, int(image_width * scale))
    height = max(1, int(image_height * scale))
    left = SLIDE_MARGIN_EMU + (available_width - width) // 2
    top = SLIDE_MARGIN_EMU + (available_height - height) // 2
    return left, top, width, height


def _export_failed() -> SnapNoteError:
    return SnapNoteError(
        "Unable to generate the presentation.",
        status_code=500,
        code="EXPORT_FAILED",
    )


def _prepare_picture(path: Path) -> tuple[str | BytesIO, int, int]:
    """Return (picture source, width, height). WebP/other formats become PNG in memory."""
    try:
        with Image.open(path) as image:
            width, height = image.size
            image_format = image.format
            if image_format in _EMBEDDABLE_FORMATS:
                return str(path), int(width), int(height)

            image.load()
            if image.mode not in ("RGB", "RGBA", "L"):
                image = image.convert("RGBA" if "A" in image.mode else "RGB")
            buffer = BytesIO()
            image.save(buffer, format="PNG")
            buffer.seek(0)
            return buffer, int(width), int(height)
    except Exception as exc:
        logger.exception("Unable to read compressed image for export: %s", path.name)
        raise _export_failed() from exc


def build_collection_pptx(collection_id: str, require_complete: bool = False) -> dict[str, Any]:
    """Build the collection deck. Returns path, filename and partial-export information."""
    with collection_lock(collection_id):
        manifest = require_collection(collection_id)
        status = manifest["status"]

        if status == "failed":
            raise conflict("No processed images available to export.", "NO_EXPORTABLE_IMAGES")
        if status not in ("completed", "partially_completed"):
            raise conflict(
                "Collection processing has not finished.",
                "COLLECTION_NOT_READY",
                {"status": status},
            )

        records, _ = effective_records(list_review_records(collection_id))
        if not any(record["review_status"] == "approved" for record in records):
            raise conflict("No approved images to export.", "NO_APPROVED_IMAGES")

        exportable, excluded = select_exportable(records)
        if not exportable:
            raise conflict("No processed images available to export.", "NO_EXPORTABLE_IMAGES")
        if require_complete and excluded:
            raise conflict(
                "Not all approved images were processed successfully.",
                "EXPORT_INCOMPLETE",
                {"excluded": excluded},
            )
        name = manifest.get("name")
        begin_export(collection_id)  # blocks collection deletion while building

    temp_path: Path | None = None
    try:
        presentation = Presentation()
        presentation.slide_width = SLIDE_WIDTH_EMU
        presentation.slide_height = SLIDE_HEIGHT_EMU
        presentation.core_properties.title = name or "SnapNote presentation"
        presentation.core_properties.author = "SnapNote"
        blank_layout = presentation.slide_layouts[BLANK_LAYOUT_INDEX]

        for position, (_record, path) in enumerate(exportable, start=1):
            source, width, height = _prepare_picture(path)
            left, top, fit_width, fit_height = contain_fit(width, height)
            slide = presentation.slides.add_slide(blank_layout)
            picture = slide.shapes.add_picture(
                source, left, top, width=fit_width, height=fit_height
            )
            picture._element.nvPicPr.cNvPr.set("descr", f"SnapNote image {position}")

        if len(presentation.slides) != len(exportable):
            raise _export_failed()

        try:
            descriptor, temp_name = tempfile.mkstemp(prefix=_TEMP_PREFIX, suffix=".pptx")
            temp_path = Path(temp_name)
        except OSError as exc:
            logger.exception("Could not create temporary file for PPTX export")
            raise _export_failed() from exc

        with os.fdopen(descriptor, "wb") as handle:
            presentation.save(handle)  # closed before the file is served (Windows)

        return {
            "path": temp_path,
            "filename": f"SnapNote_{collection_id}.pptx",
            "slide_count": len(exportable),
            "excluded_count": len(excluded),
            "partial": bool(excluded),
        }
    except SnapNoteError:
        remove_temp_file(temp_path) if temp_path else None
        raise
    except Exception as exc:
        logger.exception("PPTX export failed for collection %s", collection_id)
        if temp_path:
            remove_temp_file(temp_path)
        raise _export_failed() from exc
    finally:
        end_export(collection_id)
