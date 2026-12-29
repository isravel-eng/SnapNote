
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "SnapNote API"
    APP_VERSION: str = "1.0.0"
    APP_ENV: str = "development"

    API_V1_PREFIX: str = "/api/v1"

    LOG_LEVEL: str = "INFO"

    STORAGE_ROOT: str = "storage"
    MAX_UPLOAD_SIZE_MB: int = 10
    MAX_IMAGE_WIDTH: int = 10000
    MAX_IMAGE_HEIGHT: int = 10000
    MAX_IMAGE_PIXELS: int = 40000000

    DEFAULT_OUTPUT_FORMAT: str = "JPEG"
    DEFAULT_COMPRESSION_QUALITY: int = 90
    DEFAULT_ENABLE_SEGMENTATION: bool = True

    ALLOWED_ORIGINS: str = "*"

    # Collections (multi-image review and batch processing)
    COLLECTION_MAX_IMAGES: int = 50
    COLLECTION_MAX_TOTAL_BYTES: int = 524288000
    UPLOAD_MAX_FILES_PER_REQUEST: int = 10
    COLLECTION_IDLE_TTL_HOURS: int = 72

    REVIEW_IMAGE_MAX_EDGE: int = 2048
    REVIEW_IMAGE_JPEG_QUALITY: int = 85

    PREVIEW_DEFAULT_MAX_EDGE: int = 1024
    PREVIEW_MIN_EDGE: int = 128
    PREVIEW_MAX_EDGE: int = 2048

    THUMBNAIL_DEFAULT_MAX_EDGE: int = 320
    THUMBNAIL_MIN_EDGE: int = 64
    THUMBNAIL_MAX_EDGE: int = 1024

    # Single worker by default: ~290 MB extra memory per 12 MP job was measured.
    BATCH_MAX_WORKERS: int = 1
    # "threaded" (production) or "inline" (deterministic, used by tests)
    BATCH_EXECUTION_MODE: str = "threaded"

    CORNER_MIN_EDGE_PX: float = 20.0
    CORNER_MIN_AREA_RATIO: float = 0.01
    CORNER_MIN_ANGLE_DEG: float = 25.0
    CORNER_MAX_ASPECT_RATIO: float = 20.0
    DETECTION_LOW_CONFIDENCE_AREA_RATIO: float = 0.10



    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False
    )

    @property
    def storage_path(self) -> Path:
        return Path(self.STORAGE_ROOT)

    @property
    def original_storage_path(self) -> Path:
        return self.storage_path / "originals"

    @property
    def processed_storage_path(self) -> Path:
        return self.storage_path / "processed"

    @property
    def metadata_storage_path(self) -> Path:
        return self.storage_path / "metadata"

    @property
    def collections_storage_path(self) -> Path:
        return self.storage_path / "collections"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
