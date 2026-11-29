from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from app.core.config import settings
from app.core.exceptions import SnapNoteError
from app.pipeline import PipelineConfig, run_pipeline
from app.pipeline import orchestrator
from app.storage.local_storage import get_metadata, initialize_storage


@pytest.fixture
def storage_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_ROOT", str(tmp_path / "storage"))
    initialize_storage()
    return settings.storage_path


def _create_board_bytes(image_format: str = "PNG") -> bytes:
    scene = np.full((240, 360, 3), 40, dtype=np.uint8)
    pts = np.array([[45, 35], [315, 30], [325, 205], [35, 200]], dtype=np.int32)
    cv2.fillPoly(scene, [pts], (242, 242, 242))
    cv2.polylines(scene, [pts], True, (15, 15, 15), 3)
    cv2.putText(
        scene,
        "NOTES",
        (110, 130),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.0,
        (20, 50, 190),
        2,
    )
    buffer = BytesIO()
    Image.fromarray(scene, mode="RGB").save(buffer, format=image_format)
    return buffer.getvalue()


def _create_blank_bytes(image_format: str = "PNG") -> bytes:
    arr = np.full((120, 160, 3), 235, dtype=np.uint8)
    buffer = BytesIO()
    Image.fromarray(arr, mode="RGB").save(buffer, format=image_format)
    return buffer.getvalue()


def test_pipeline_config_extended_options():
    cfg = PipelineConfig(
        image_format="WEBP",
        quality=82,
        enable_segmentation=False,
        segmentation_method="otsu",
        png_compression_level=9,
        webp_lossless=True,
        webp_method=6,
        manual_corners=((0.0, 0.0), (100.0, 0.0), (100.0, 80.0), (0.0, 80.0)),
    )
    assert cfg.enable_segmentation is False
    assert cfg.segmentation_method == "otsu"
    assert cfg.webp_lossless is True
    assert len(cfg.manual_corners) == 4

    with pytest.raises(ValidationError):
        PipelineConfig(
            manual_corners=((float("nan"), 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))
        )


def test_full_pipeline_execution_order_handoff_timeline_and_metrics(
    storage_env, monkeypatch
):
    call_order: list[str] = []
    captured_inputs: dict[str, np.ndarray] = {}
    captured_outputs: dict[str, np.ndarray] = {}

    orig_decode = orchestrator.decode_image
    orig_rectify = orchestrator.rectify_board
    orig_enhance = orchestrator.enhance_image
    orig_segment = orchestrator.segment_and_clean
    orig_compress = orchestrator.compress_jpeg

    def wrapped_decode(content):
        call_order.append("decode")
        arr, fmt = orig_decode(content)
        captured_outputs["decode"] = arr.copy()
        return arr, fmt

    def wrapped_rectify(img, manual_corners=None):
        call_order.append("geometry")
        captured_inputs["geometry"] = img.copy()
        out, meta = orig_rectify(img, manual_corners=manual_corners)
        captured_outputs["geometry"] = out.copy()
        return out, meta

    def wrapped_enhance(img):
        call_order.append("enhancement")
        captured_inputs["enhancement"] = img.copy()
        out, meta = orig_enhance(img)
        captured_outputs["enhancement"] = out.copy()
        return out, meta

    def wrapped_segment(img, **kwargs):
        call_order.append("segmentation")
        captured_inputs["segmentation"] = img.copy()
        mask, meta = orig_segment(img, **kwargs)
        captured_outputs["segmentation"] = mask.copy()
        return mask, meta

    def wrapped_compress(img, quality=90):
        call_order.append("compression")
        captured_inputs["compression"] = img.copy()
        return orig_compress(img, quality=quality)

    monkeypatch.setattr(orchestrator, "decode_image", wrapped_decode)
    monkeypatch.setattr(orchestrator, "rectify_board", wrapped_rectify)
    monkeypatch.setattr(orchestrator, "enhance_image", wrapped_enhance)
    monkeypatch.setattr(orchestrator, "segment_and_clean", wrapped_segment)
    monkeypatch.setattr(orchestrator, "compress_jpeg", wrapped_compress)

    raw_bytes = _create_board_bytes("PNG")
    image_id = "11111111111111111111111111111111"
    result = run_pipeline(raw_bytes, "board.png", image_id, PipelineConfig())

    assert call_order == ["decode", "geometry", "enhancement", "segmentation", "compression"]
    np.testing.assert_array_equal(captured_inputs["geometry"], captured_outputs["decode"])
    np.testing.assert_array_equal(captured_inputs["enhancement"], captured_outputs["geometry"])
    np.testing.assert_array_equal(captured_inputs["segmentation"], captured_outputs["enhancement"])
    # Critical: compression receives the full-colour 3-channel enhanced RGB image, not the mask
    np.testing.assert_array_equal(captured_inputs["compression"], captured_outputs["enhancement"])
    assert captured_inputs["compression"].ndim == 3
    assert captured_outputs["segmentation"].ndim == 2

    assert result.status == "completed"
    assert result.metrics.board_detected is True
    assert result.metrics.rectification_applied is True
    assert result.metrics.input_size_bytes == len(raw_bytes)
    assert result.metrics.raw_image_size_bytes == 240 * 360 * 3
    assert result.metrics.input_size_bytes != result.metrics.raw_image_size_bytes
    assert result.metrics.compressed_size_bytes == len(result.compressed_bytes)

    # Timeline invariants
    tl = result.timeline
    assert tl.uploaded_at.tzinfo == timezone.utc
    assert tl.processing_started_at.tzinfo == timezone.utc
    assert tl.processing_completed_at.tzinfo == timezone.utc
    assert tl.total_duration_ms >= 0.0
    assert [(s.sequence, s.stage, s.status) for s in tl.stages] == [
        (1, "decode", "completed"),
        (2, "geometry", "completed"),
        (3, "enhancement", "completed"),
        (4, "segmentation", "completed"),
        (5, "compression", "completed"),
        (6, "storage", "completed"),
    ]
    for stage in tl.stages:
        assert stage.started_at.tzinfo == timezone.utc
        assert stage.completed_at.tzinfo == timezone.utc
        assert stage.duration_ms >= 0.0

    # Persisted metadata has relative paths only
    persisted = get_metadata(image_id)
    assert persisted is not None
    assert persisted["status"] == "completed"
    for variant_name in ("original", "rectified", "enhanced", "segmented", "compressed"):
        rel = persisted["variants"][variant_name]["relative_path"]
        assert not Path(rel).is_absolute()
        assert (settings.storage_path / rel).is_file()


def test_pipeline_no_board_fallback_continues(storage_env):
    raw_bytes = _create_blank_bytes("PNG")
    image_id = "22222222222222222222222222222222"

    result = run_pipeline(raw_bytes, "blank.png", image_id, PipelineConfig())

    assert result.status == "completed"
    assert result.metrics.board_detected is False
    assert result.metrics.rectification_applied is False
    assert result.metrics.processed_width == 160
    assert result.metrics.processed_height == 120
    assert result.warnings
    assert result.timeline.stages[1].status == "completed"
    assert result.timeline.stages[1].warning is not None


def test_pipeline_segmentation_disabled_skips_stage_4(storage_env):
    raw_bytes = _create_board_bytes("JPEG")
    image_id = "33333333333333333333333333333333"

    result = run_pipeline(
        raw_bytes,
        "board.jpg",
        image_id,
        PipelineConfig(enable_segmentation=False),
    )

    assert result.status == "completed"
    assert result.segmented_image is None
    assert "segmented" not in result.variants
    assert not (settings.processed_storage_path / image_id / "segmented.png").exists()

    seg_stage = result.timeline.stages[3]
    assert seg_stage.sequence == 4
    assert seg_stage.stage == "segmentation"
    assert seg_stage.status == "skipped"
    assert seg_stage.duration_ms == 0.0


def test_pipeline_segmentation_failure_records_warning_and_continues(
    storage_env, monkeypatch
):
    def fail_seg(*args, **kwargs):
        raise RuntimeError("Simulated segmentation failure")

    monkeypatch.setattr(orchestrator, "segment_and_clean", fail_seg)

    raw_bytes = _create_board_bytes("PNG")
    image_id = "44444444444444444444444444444444"
    result = run_pipeline(raw_bytes, "board.png", image_id, PipelineConfig())

    assert result.status == "completed"
    assert result.segmented_image is None
    assert "segmented" not in result.variants
    assert "compressed" in result.variants
    assert any("Segmentation failed" in w for w in result.warnings)

    seg_stage = result.timeline.stages[3]
    assert seg_stage.sequence == 4
    assert seg_stage.status == "failed"
    assert "Simulated segmentation failure" in seg_stage.error
    assert seg_stage.warning is not None


@pytest.mark.parametrize(
    "hook_name,failed_stage_idx",
    [
        ("rectify_board", 1),
        ("enhance_image", 2),
        ("compress_jpeg", 4),
    ],
)
def test_pipeline_fatal_stage_failure_retains_original_and_writes_failure_metadata(
    storage_env, monkeypatch, hook_name, failed_stage_idx
):
    def explode(*args, **kwargs):
        raise RuntimeError(f"Failure in {hook_name}")

    monkeypatch.setattr(orchestrator, hook_name, explode)

    raw_bytes = _create_board_bytes("PNG")
    image_id = "55555555555555555555555555555555"

    with pytest.raises(SnapNoteError):
        run_pipeline(raw_bytes, "board.png", image_id, PipelineConfig())

    orig_file = settings.original_storage_path / f"{image_id}.png"
    assert orig_file.is_file()
    assert orig_file.read_bytes() == raw_bytes
    assert not (settings.processed_storage_path / image_id).exists()

    persisted = get_metadata(image_id)
    assert persisted is not None
    assert persisted["status"] == "failed"
    assert persisted["error"] is not None
    stages = persisted["timeline"]["stages"]
    assert len(stages) == 6
    assert stages[failed_stage_idx]["status"] == "failed"
    assert datetime.fromisoformat(persisted["timeline"]["processing_completed_at"]).tzinfo == timezone.utc


def test_pipeline_storage_variant_failure_cleans_partial_processed_and_records_failure(
    storage_env, monkeypatch
):
    calls = {"count": 0}
    orig_save_processed = orchestrator.save_processed

    def fail_second_variant(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 2:
            raise OSError("Disk full during variant write")
        return orig_save_processed(*args, **kwargs)

    monkeypatch.setattr(orchestrator, "save_processed", fail_second_variant)

    raw_bytes = _create_board_bytes("PNG")
    image_id = "66666666666666666666666666666666"

    with pytest.raises(SnapNoteError):
        run_pipeline(raw_bytes, "board.png", image_id, PipelineConfig())

    assert (settings.original_storage_path / f"{image_id}.png").is_file()
    assert not (settings.processed_storage_path / image_id).exists()
    persisted = get_metadata(image_id)
    assert persisted is not None
    assert persisted["status"] == "failed"
