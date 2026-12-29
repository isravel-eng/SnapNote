from typing import Any


class SnapNoteError(Exception):
    """Application error rendered as the SnapNote error envelope.

    ``code`` and ``details`` are optional and additive: errors raised without
    them keep the original ``{"success": false, "error": {"message": ...}}`` body.
    """

    def __init__(
        self,
        message: str,
        status_code: int = 500,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None
    ):
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details

        super().__init__(message)
