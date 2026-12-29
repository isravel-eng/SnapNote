"""Bounded in-process batch runner for approved collection images.

Each approved image is processed by the existing ``run_pipeline()``; no second
pipeline exists. Per-image state is persisted in the collection's review records,
so work survives restarts (see ``BatchRunner.recover``). In ``threaded`` mode a
``ThreadPoolExecutor`` with ``BATCH_MAX_WORKERS`` threads (default 1) runs jobs;
in ``inline`` mode (tests) jobs run synchronously on the calling thread.

v1 requires a single Uvicorn worker process: locks and the in-flight set are
in-process only.
"""

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

from app.core.config import settings
from app.core.exceptions import SnapNoteError
from app.pipeline.orchestrator import run_pipeline
from app.services import collection_state as state
from app.services.processing_service import build_pipeline_config
from app.storage.collection_storage import (
    collection_lock,
    delete_thumbnails,
    list_collection_ids,
    list_review_records,
    now_iso,
    read_manifest,
    read_review_record,
    write_manifest,
    write_review_record,
)
from app.storage.local_storage import (
    delete_metadata,
    delete_processed,
    get_metadata,
    get_original_path,
    save_metadata,
)


logger = logging.getLogger(__name__)


class BatchRunner:
    """Schedules and executes per-image processing jobs for collections."""

    def __init__(self) -> None:
        self._executor: ThreadPoolExecutor | None = None
        self._guard = threading.Lock()
        self._inflight: set[tuple[str, str]] = set()

    # ------------------------------------------------------------ scheduling

    def _get_executor(self) -> ThreadPoolExecutor:
        with self._guard:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=max(1, int(settings.BATCH_MAX_WORKERS)),
                    thread_name_prefix="snapnote-batch",
                )
            return self._executor

    def submit_collection(self, collection_id: str) -> None:
        """Submit every queued approved image in ascending upload_index order."""
        with collection_lock(collection_id):
            image_ids = [
                record["image_id"]
                for record in list_review_records(collection_id)
                if record.get("review_status") == "approved"
                and record.get("processing_status") == "queued"
            ]
        for image_id in image_ids:
            self._submit(collection_id, image_id)

    def _submit(self, collection_id: str, image_id: str) -> None:
        key = (collection_id, image_id)
        with self._guard:
            if key in self._inflight:
                return  # never schedule the same image twice
            self._inflight.add(key)

        if settings.BATCH_EXECUTION_MODE == "inline":
            self._run(key)
        else:
            self._get_executor().submit(self._run, key)

    def _run(self, key: tuple[str, str]) -> None:
        collection_id, image_id = key
        try:
            self._process_image(collection_id, image_id)
        except Exception:
            logger.exception("Unhandled batch error for image %s", image_id)
        finally:
            with self._guard:
                self._inflight.discard(key)

    def shutdown(self) -> None:
        with self._guard:
            executor, self._executor = self._executor, None
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)

    # ------------------------------------------------------------ one image

    def _process_image(self, collection_id: str, image_id: str) -> None:
        with collection_lock(collection_id):
            manifest = read_manifest(collection_id)
            record = read_review_record(collection_id, image_id)
            if manifest is None or record is None or manifest.get("deleting"):
                return
            if (
                record.get("review_status") != "approved"
                or record.get("processing_status") != "queued"
            ):
                return  # already handled: duplicate submissions are no-ops

            record["processing_status"] = "processing"
            record.setdefault("processing", {})["started_at"] = now_iso()
            write_review_record(collection_id, record)
            write_manifest(collection_id, manifest)

            options = dict(manifest["options"])
            upload_index = int(record["upload_index"])
            extension = record["original"]["extension"]
            filename = record["original_filename"]
            corners = record["approved_corners"]
            user_adjusted = bool(record.get("corners_user_adjusted", False))
            uploaded_at_text = record.get("uploaded_at")

        error: dict[str, str] | None = None
        try:
            original_path = get_original_path(image_id, extension)
            if original_path is None:
                raise SnapNoteError("Original image file is missing.", status_code=404)
            content = original_path.read_bytes()

            config = build_pipeline_config(
                manual_corners=corners,
                enable_segmentation=options.get("enable_segmentation"),
                output_format=options.get("output_format"),
                compression_quality=options.get("compression_quality"),
            ).model_copy(update={
                "strict_corners": True,
                "corners_user_adjusted": user_adjusted,
            })

            def metadata_saver(saved_image_id: str, metadata: dict[str, Any]) -> Any:
                enriched = dict(metadata)
                enriched["collection"] = {
                    "collection_id": collection_id,
                    "upload_index": upload_index,
                }
                return save_metadata(saved_image_id, enriched)

            # A fresh attempt must not leave stale artifacts or failure metadata behind.
            delete_processed(image_id)
            delete_metadata(image_id)

            result = run_pipeline(
                content,
                filename,
                image_id,
                config,
                metadata_saver=metadata_saver,
                uploaded_at=(
                    datetime.fromisoformat(uploaded_at_text) if uploaded_at_text else None
                ),
            )
            del result  # holds three full-size image arrays; release immediately
        except SnapNoteError as exc:
            error = {"stage": self._failure_stage(image_id), "message": exc.message}
        except Exception:
            logger.exception("Processing failed for image %s", image_id)
            error = {"stage": self._failure_stage(image_id), "message": "Image processing failed."}

        self._finish_image(collection_id, image_id, error)

    @staticmethod
    def _failure_stage(image_id: str) -> str:
        try:
            metadata = get_metadata(image_id)
        except Exception:
            return "unknown"
        if metadata and metadata.get("status") == "failed":
            stage = (metadata.get("error") or {}).get("stage")
            if isinstance(stage, str) and stage:
                return stage
        return "unknown"

    def _finish_image(
        self,
        collection_id: str,
        image_id: str,
        error: dict[str, str] | None,
    ) -> None:
        with collection_lock(collection_id):
            manifest = read_manifest(collection_id)
            record = read_review_record(collection_id, image_id)
            if manifest is None or record is None or manifest.get("deleting"):
                return

            processing = record.setdefault("processing", {})
            processing["completed_at"] = now_iso()
            if error is None:
                record["processing_status"] = "completed"
                processing["error"] = None
            else:
                record["processing_status"] = "failed"
                processing["error"] = error
            write_review_record(collection_id, record)
            delete_thumbnails(collection_id, image_id)

            self._update_collection_status(collection_id, manifest)

    @staticmethod
    def _update_collection_status(collection_id: str, manifest: dict[str, Any]) -> None:
        """Set the terminal collection status once nothing is queued or processing."""
        counts = state.compute_counts(list_review_records(collection_id))
        terminal = state.derive_terminal_status(counts)
        if terminal is not None and manifest.get("status") == "processing":
            manifest["status"] = terminal
            manifest["processing_completed_at"] = now_iso()
        write_manifest(collection_id, manifest)

    # --------------------------------------------------------------- recovery

    def recover(self) -> None:
        """Resume unfinished batches after a restart (processing -> queued, then resubmit)."""
        for collection_id in list_collection_ids():
            try:
                with collection_lock(collection_id):
                    manifest = read_manifest(collection_id)
                    if (
                        manifest is None
                        or manifest.get("deleting")
                        or manifest.get("status") != "processing"
                    ):
                        continue
                    for record in list_review_records(collection_id):
                        if (
                            record.get("review_status") == "approved"
                            and record.get("processing_status") == "processing"
                        ):
                            record["processing_status"] = "queued"
                            record.setdefault("processing", {})["recovered"] = True
                            write_review_record(collection_id, record)
                    self._update_collection_status(collection_id, manifest)
                self.submit_collection(collection_id)
            except Exception:
                logger.exception("Recovery failed for collection %s", collection_id)


_runner: BatchRunner | None = None
_runner_guard = threading.Lock()


def get_runner() -> BatchRunner:
    global _runner
    with _runner_guard:
        if _runner is None:
            _runner = BatchRunner()
        return _runner


def shutdown_runner() -> None:
    global _runner
    with _runner_guard:
        runner, _runner = _runner, None
    if runner is not None:
        runner.shutdown()
