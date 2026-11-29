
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


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
