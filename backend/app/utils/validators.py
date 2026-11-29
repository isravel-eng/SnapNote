
from app.core.config import settings
from app.core.exceptions import SnapNoteError


def validate_upload_size(content: bytes) -> None:
    max_size = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    if not content:
        raise SnapNoteError(
            "Uploaded file is empty.",
            status_code=400
        )

    if len(content) > max_size:
        raise SnapNoteError(
            f"Maximum upload size is {settings.MAX_UPLOAD_SIZE_MB} MB.",
            status_code=413
        )
