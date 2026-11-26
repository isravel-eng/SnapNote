
from pydantic import BaseModel, Field


class ImageUploadMetadata(BaseModel):
    image_id: str
    original_filename: str
    format: str
    width: int
    height: int
    channels: int = 3
    size_bytes: int = Field(ge=0)


class ImageUploadResponse(BaseModel):
    success: bool
    status: str
    image: ImageUploadMetadata


class ImageMetadataResponse(BaseModel):
    success: bool
    status: str
    image: ImageUploadMetadata


class ImageDeleteResponse(BaseModel):
    success: bool
    status: str
    image_id: str
    message: str
