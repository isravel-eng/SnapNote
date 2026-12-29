import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Final, Literal


PIPELINE_STAGES: Final[tuple[tuple[int, str], ...]] = (
    (1, "decode"),
    (2, "geometry"),
    (3, "enhancement"),
    (4, "segmentation"),
    (5, "compression"),
    (6, "storage"),
)

STAGE_SEQUENCE_MAP: Final[dict[str, int]] = {
    stage: sequence for sequence, stage in PIPELINE_STAGES
}

StageStatus = Literal["pending", "processing", "completed", "skipped", "failed"]


def utc_now() -> datetime:
    """Return a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def format_utc(dt: datetime | None) -> str | None:
    """Format a UTC datetime in ISO-8601 format compatible with Python 3.10+."""
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).isoformat()


@dataclass(slots=True)
class StageRecord:
    """Execution record for a single fixed pipeline stage."""

    sequence: int
    stage: str
    status: StageStatus = "pending"
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: float | None = None
    error: str | None = None
    warning: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sequence": self.sequence,
            "stage": self.stage,
            "status": self.status,
            "started_at": format_utc(self.started_at),
            "completed_at": format_utc(self.completed_at),
            "duration_ms": self.duration_ms,
            "error": self.error,
            "warning": self.warning,
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class PipelineTimeline:
    """Complete request and stage-level processing timeline."""

    uploaded_at: datetime
    processing_started_at: datetime
    processing_completed_at: datetime
    total_duration_ms: float
    stages: tuple[StageRecord, ...]

    @property
    def stage_durations_ms(self) -> dict[str, float]:
        return {
            record.stage: (
                record.duration_ms if record.duration_ms is not None else 0.0
            )
            for record in self.stages
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "uploaded_at": format_utc(self.uploaded_at),
            "processing_started_at": format_utc(self.processing_started_at),
            "processing_completed_at": format_utc(self.processing_completed_at),
            "total_duration_ms": self.total_duration_ms,
            "stages": [record.to_dict() for record in self.stages],
        }


class TimelineTracker:
    """Tracks fixed-sequence stage statuses, UTC timestamps, and ns durations."""

    def __init__(self, uploaded_at: datetime | None = None) -> None:
        now = utc_now()
        self.uploaded_at: datetime = (
            uploaded_at.astimezone(timezone.utc) if uploaded_at else now
        )
        self.processing_started_at: datetime = now
        self._pipeline_start_ns: int = time.perf_counter_ns()
        self._stage_start_ns: dict[str, int] = {}
        self._records: dict[str, StageRecord] = {
            stage: StageRecord(sequence=seq, stage=stage)
            for seq, stage in PIPELINE_STAGES
        }

    def _get_record(self, stage: str) -> StageRecord:
        if stage not in self._records:
            raise ValueError(f"Unknown pipeline stage: {stage}")
        return self._records[stage]

    def start_stage(self, stage: str) -> None:
        record = self._get_record(stage)
        record.status = "processing"
        record.started_at = utc_now()
        record.completed_at = None
        record.duration_ms = None
        record.error = None
        self._stage_start_ns[stage] = time.perf_counter_ns()

    def _elapsed_ms(self, stage: str) -> float:
        start_ns = self._stage_start_ns.get(stage)
        if start_ns is None:
            return 0.0
        elapsed_ns = max(0, time.perf_counter_ns() - start_ns)
        return round(elapsed_ns / 1_000_000.0, 3)

    def complete_stage(
        self,
        stage: str,
        *,
        warning: str | None = None,
        metadata: dict[str, Any] | None = None
    ) -> None:
        record = self._get_record(stage)
        if record.started_at is None:
            record.started_at = utc_now()
        record.status = "completed"
        record.completed_at = utc_now()
        record.duration_ms = self._elapsed_ms(stage)
        record.warning = warning
        if metadata is not None:
            record.metadata = dict(metadata)

    def skip_stage(
        self,
        stage: str,
        *,
        warning: str | None = None,
        metadata: dict[str, Any] | None = None
    ) -> None:
        record = self._get_record(stage)
        now = utc_now()
        record.status = "skipped"
        record.started_at = now
        record.completed_at = now
        record.duration_ms = 0.0
        record.warning = warning
        if metadata is not None:
            record.metadata = dict(metadata)

    def fail_stage(
        self,
        stage: str,
        error: str,
        *,
        warning: str | None = None,
        metadata: dict[str, Any] | None = None
    ) -> None:
        record = self._get_record(stage)
        if record.started_at is None:
            record.started_at = utc_now()
        record.status = "failed"
        record.completed_at = utc_now()
        record.duration_ms = self._elapsed_ms(stage)
        record.error = error
        record.warning = warning
        if metadata is not None:
            record.metadata = dict(metadata)

    def finalize(self) -> PipelineTimeline:
        now = utc_now()
        ordered_records: list[StageRecord] = []
        for _, stage in PIPELINE_STAGES:
            record = self._records[stage]
            if record.status == "pending":
                record.status = "skipped"
                record.started_at = now
                record.completed_at = now
                record.duration_ms = 0.0
            ordered_records.append(record)

        total_ns = max(0, time.perf_counter_ns() - self._pipeline_start_ns)
        total_ms = round(total_ns / 1_000_000.0, 3)

        return PipelineTimeline(
            uploaded_at=self.uploaded_at,
            processing_started_at=self.processing_started_at,
            processing_completed_at=now,
            total_duration_ms=total_ms,
            stages=tuple(ordered_records),
        )
