"""Pure collection/image state definitions, transitions and progress arithmetic."""

from typing import Any, Final


COLLECTION_STATUSES: Final[tuple[str, ...]] = (
    "created",
    "reviewing",
    "ready_for_processing",
    "processing",
    "completed",
    "partially_completed",
    "failed",
)

REVIEW_STATUSES: Final[tuple[str, ...]] = ("in_review", "approved", "rejected")

PROCESSING_STATUSES: Final[tuple[str, ...]] = (
    "not_started",
    "queued",
    "processing",
    "completed",
    "failed",
    "skipped",
)

REVIEWABLE_STATUSES: Final[frozenset[str]] = frozenset({"created", "reviewing"})
FINISHED_STATUSES: Final[frozenset[str]] = frozenset(
    {"completed", "partially_completed", "failed"}
)
POST_REVIEW_STATUSES: Final[frozenset[str]] = frozenset(
    {"ready_for_processing", "processing"} | FINISHED_STATUSES
)

# Allowed collection transitions: source -> targets
COLLECTION_TRANSITIONS: Final[dict[str, frozenset[str]]] = {
    "created": frozenset({"reviewing"}),
    "reviewing": frozenset({"reviewing", "ready_for_processing"}),
    "ready_for_processing": frozenset({"processing"}),
    "processing": frozenset({"completed", "partially_completed", "failed"}),
    "completed": frozenset(),
    "partially_completed": frozenset({"processing"}),
    "failed": frozenset({"processing"}),
}


def can_transition(source: str, target: str) -> bool:
    return target in COLLECTION_TRANSITIONS.get(source, frozenset())


def compute_counts(records: list[dict[str, Any]]) -> dict[str, int]:
    """Counts derived from per-image records (never stored, so they cannot drift)."""
    counts = {
        "uploaded": len(records),
        "in_review": 0,
        "approved": 0,
        "rejected": 0,
        "queued": 0,
        "processing": 0,
        "completed": 0,
        "failed": 0,
    }
    for record in records:
        review_status = record.get("review_status")
        if review_status == "in_review":
            counts["in_review"] += 1
        elif review_status == "rejected":
            counts["rejected"] += 1
        elif review_status == "approved":
            counts["approved"] += 1
            processing_status = record.get("processing_status")
            if processing_status in ("queued", "processing", "completed", "failed"):
                counts[processing_status] += 1
    return counts


def review_progress(counts: dict[str, int]) -> dict[str, Any]:
    reviewed = counts["approved"] + counts["rejected"]
    total = counts["uploaded"]
    return {
        "reviewed": reviewed,
        "total": total,
        "label": f"{reviewed} / {total} images reviewed",
        "all_reviewed": total > 0 and counts["in_review"] == 0,
    }


def processing_progress(counts: dict[str, int]) -> dict[str, Any]:
    """Progress over approved images. in_flight is always queued + processing."""
    total = counts["approved"]
    in_flight = counts["queued"] + counts["processing"]
    finished_items = counts["completed"] + counts["failed"]
    percent = round(finished_items / total * 100.0, 1) if total > 0 else 0.0
    return {
        "total": total,
        "queued": counts["queued"],
        "processing": counts["processing"],
        "in_flight": in_flight,
        "completed": counts["completed"],
        "failed": counts["failed"],
        "percent": percent,
        "finished": total > 0 and in_flight == 0 and finished_items == total,
    }


def derive_terminal_status(counts: dict[str, int]) -> str | None:
    """Final collection status once no approved image is queued or processing."""
    if counts["queued"] + counts["processing"] > 0:
        return None
    approved = counts["approved"]
    if approved == 0:
        return "failed"
    if counts["completed"] == approved:
        return "completed"
    if counts["completed"] >= 1 and counts["failed"] >= 1:
        return "partially_completed"
    return "failed"


def display_positions(records: list[dict[str, Any]]) -> dict[str, int | None]:
    """1-based rank among non-rejected images, keyed by image_id (None if rejected)."""
    positions: dict[str, int | None] = {}
    rank = 0
    for record in records:
        if record.get("review_status") == "rejected":
            positions[record["image_id"]] = None
        else:
            rank += 1
            positions[record["image_id"]] = rank
    return positions
