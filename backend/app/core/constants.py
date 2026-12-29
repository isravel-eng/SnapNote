from typing import Final

API_VERSION: Final[str] = "v1"

HEALTH_STATUS: Final[str] = "healthy"

SUPPORTED_IMAGE_FORMATS: Final[set[str]] = {
    "JPEG",
    "PNG",
    "WEBP",
}

FORMAT_EXTENSIONS: Final[dict[str, str]] = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp",
}

FORMAT_MEDIA_TYPES: Final[dict[str, str]] = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}

EXTENSION_MEDIA_TYPES: Final[dict[str, str]] = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}

ALLOWED_IMAGE_EXTENSIONS: Final[frozenset[str]] = frozenset(
    FORMAT_EXTENSIONS.values()
)

ALLOWED_VARIANTS: Final[frozenset[str]] = frozenset({
    "rectified",
    "enhanced",
    "segmented",
    "compressed",
})

DEFAULT_COMPRESSION_QUALITY: Final[int] = 90

PPTX_MEDIA_TYPE: Final[str] = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation"
)
