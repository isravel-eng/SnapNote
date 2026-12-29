import json
import os
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.core.config import settings
from app.core.constants import ALLOWED_IMAGE_EXTENSIONS, ALLOWED_VARIANTS
from app.core.exceptions import SnapNoteError
from app.utils.validators import validate_image_id


FIXED_VARIANT_EXTENSIONS: dict[str, str] = {
    "rectified": "png",
    "enhanced": "png",
    "segmented": "png",
}

COMPRESSED_SEARCH_EXTENSIONS: tuple[str, ...] = ("jpg", "png", "webp")


def _validate_extension(extension: str) -> str:
    if not isinstance(extension, str):
        raise SnapNoteError("Invalid file extension.", status_code=400)
    normalized = extension.lower().lstrip(".")
    if normalized not in ALLOWED_IMAGE_EXTENSIONS:
        raise SnapNoteError("Unsupported file extension.", status_code=400)
    return normalized


def _validate_variant(variant: str) -> str:
    if not isinstance(variant, str) or variant not in ALLOWED_VARIANTS:
        raise SnapNoteError(
            "Unsupported image variant. Use 'rectified', 'enhanced', 'segmented', or 'compressed'.",
            status_code=400
        )
    return variant


def _ensure_within_base(base_dir: Path, target_path: Path) -> Path:
    resolved_base = base_dir.resolve()
    resolved_target = target_path.resolve()
    try:
        resolved_target.relative_to(resolved_base)
    except ValueError as exc:
        raise SnapNoteError("Invalid storage path.", status_code=400) from exc
    return target_path


def _resolve_variant_filename(variant: str, extension: str | None = None) -> str:
    validated_variant = _validate_variant(variant)
    if validated_variant in FIXED_VARIANT_EXTENSIONS:
        fixed_ext = FIXED_VARIANT_EXTENSIONS[validated_variant]
        if extension is not None and _validate_extension(extension) != fixed_ext:
            raise SnapNoteError(
                f"Variant '{validated_variant}' must use '.{fixed_ext}' extension.",
                status_code=400
            )
        return f"{validated_variant}.{fixed_ext}"

    target_ext = _validate_extension(extension) if extension is not None else "jpg"
    return f"compressed.{target_ext}"


def initialize_storage() -> None:
    """Create canonical storage directories if they do not exist."""
    settings.original_storage_path.mkdir(parents=True, exist_ok=True)
    settings.processed_storage_path.mkdir(parents=True, exist_ok=True)
    settings.metadata_storage_path.mkdir(parents=True, exist_ok=True)
    settings.collections_storage_path.mkdir(parents=True, exist_ok=True)


def get_relative_storage_path(path: Path) -> str:
    """Return a forward-slash path relative to STORAGE_ROOT without exposing absolute host paths."""
    resolved_root = settings.storage_path.resolve()
    resolved_path = path.resolve()
    try:
        return resolved_path.relative_to(resolved_root).as_posix()
    except ValueError as exc:
        raise SnapNoteError("Storage path is outside storage root.", status_code=500) from exc


def _atomic_write(destination: Path, content: bytes) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None

    try:
        with NamedTemporaryFile(
            mode="wb",
            dir=destination.parent,
            delete=False
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(content)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        os.replace(temporary_path, destination)

    except Exception:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()
        raise


def atomic_write_bytes(destination: Path, content: bytes) -> None:
    """Public wrapper of the atomic write mechanism (temp file + fsync + replace)."""
    _atomic_write(destination, content)


def save_original(
    image_id: str,
    extension: str,
    content: bytes
) -> Path:
    """Atomically store raw original upload bytes without alteration."""
    validated_id = validate_image_id(image_id)
    validated_ext = _validate_extension(extension)
    destination = _ensure_within_base(
        settings.original_storage_path,
        settings.original_storage_path / f"{validated_id}.{validated_ext}"
    )
    _atomic_write(destination, content)
    return destination


def save_processed(
    image_id: str,
    variant: str,
    content: bytes,
    extension: str | None = None
) -> Path:
    """Atomically store a processed image variant under processed/{image_id}/."""
    validated_id = validate_image_id(image_id)
    filename = _resolve_variant_filename(variant, extension)
    variant_dir = _ensure_within_base(
        settings.processed_storage_path,
        settings.processed_storage_path / validated_id
    )
    destination = _ensure_within_base(variant_dir, variant_dir / filename)
    _atomic_write(destination, content)
    return destination


def save_metadata(
    image_id: str,
    metadata: dict
) -> Path:
    """Atomically persist processing metadata JSON for an image ID."""
    validated_id = validate_image_id(image_id)
    destination = _ensure_within_base(
        settings.metadata_storage_path,
        settings.metadata_storage_path / f"{validated_id}.json"
    )
    content = json.dumps(metadata, indent=4).encode("utf-8")
    _atomic_write(destination, content)
    return destination


def get_metadata(image_id: str) -> dict | None:
    """Read persisted metadata JSON for an image ID, or return None if missing."""
    validated_id = validate_image_id(image_id)
    path = _ensure_within_base(
        settings.metadata_storage_path,
        settings.metadata_storage_path / f"{validated_id}.json"
    )
    if not path.is_file():
        return None

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def get_original_path(
    image_id: str,
    extension: str
) -> Path | None:
    """Return path to stored original file if present, otherwise None."""
    validated_id = validate_image_id(image_id)
    validated_ext = _validate_extension(extension)
    path = _ensure_within_base(
        settings.original_storage_path,
        settings.original_storage_path / f"{validated_id}.{validated_ext}"
    )
    if not path.is_file():
        return None
    return path


def get_variant_path(
    image_id: str,
    variant: str,
    extension: str | None = None
) -> Path | None:
    """Return path to a stored processed variant if present, otherwise None."""
    validated_id = validate_image_id(image_id)
    validated_variant = _validate_variant(variant)
    variant_dir = _ensure_within_base(
        settings.processed_storage_path,
        settings.processed_storage_path / validated_id
    )

    if validated_variant in FIXED_VARIANT_EXTENSIONS or extension is not None:
        filename = _resolve_variant_filename(validated_variant, extension)
        candidate = _ensure_within_base(variant_dir, variant_dir / filename)
        return candidate if candidate.is_file() else None

    for ext in COMPRESSED_SEARCH_EXTENSIONS:
        candidate = _ensure_within_base(variant_dir, variant_dir / f"compressed.{ext}")
        if candidate.is_file():
            return candidate
    return None


def delete_original(
    image_id: str,
    extension: str
) -> None:
    """Delete the stored original file for an image ID if it exists."""
    validated_id = validate_image_id(image_id)
    validated_ext = _validate_extension(extension)
    path = _ensure_within_base(
        settings.original_storage_path,
        settings.original_storage_path / f"{validated_id}.{validated_ext}"
    )
    if path.exists():
        path.unlink()


def delete_processed(image_id: str) -> None:
    """Delete all processed variant files and directory for an image ID."""
    validated_id = validate_image_id(image_id)
    variant_dir = _ensure_within_base(
        settings.processed_storage_path,
        settings.processed_storage_path / validated_id
    )
    if variant_dir.exists():
        shutil.rmtree(variant_dir)


def delete_metadata(image_id: str) -> None:
    """Delete the stored metadata JSON file for an image ID if it exists."""
    validated_id = validate_image_id(image_id)
    path = _ensure_within_base(
        settings.metadata_storage_path,
        settings.metadata_storage_path / f"{validated_id}.json"
    )
    if path.exists():
        path.unlink()
