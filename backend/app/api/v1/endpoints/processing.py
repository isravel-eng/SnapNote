
from fastapi import APIRouter, File, UploadFile
from fastapi.responses import FileResponse

from starlette.concurrency import run_in_threadpool

from app.core.config import settings

from app.schemas.processing import (
    ImageUploadResponse,
    ImageMetadataResponse,
    ImageDeleteResponse
)

from app.services.processing_service import (
    process_upload,
    get_image_metadata,
    get_original_image,
    delete_image,
    FORMAT_MEDIA_TYPES
)


router = APIRouter()


@router.post(
    "/upload",
    response_model=ImageUploadResponse,
    status_code=201,
    tags=["Processing"]
)
async def upload_image(
    file: UploadFile = File(...)
):

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    try:
        content = await file.read(max_bytes + 1)

    finally:
        await file.close()

    result = await run_in_threadpool(
        process_upload,
        content,
        file.filename or "uploaded_image"
    )

    return result


@router.get(
    "/{image_id}",
    response_model=ImageMetadataResponse,
    tags=["Processing"]
)
async def retrieve_image_metadata(
    image_id: str
):

    metadata = await run_in_threadpool(
        get_image_metadata,
        image_id
    )

    return ImageMetadataResponse(
        success=True,
        status="retrieved",
        image=metadata
    )


@router.get(
    "/{image_id}/original",
    tags=["Processing"]
)
async def retrieve_original_image(
    image_id: str
):

    original_path, metadata = await run_in_threadpool(
        get_original_image,
        image_id
    )

    return FileResponse(
        path=original_path,
        media_type=FORMAT_MEDIA_TYPES[metadata.format],
        filename=metadata.original_filename
    )


@router.delete(
    "/{image_id}",
    response_model=ImageDeleteResponse,
    tags=["Processing"]
)
async def remove_image(
    image_id: str
):

    await run_in_threadpool(
        delete_image,
        image_id
    )

    return ImageDeleteResponse(
        success=True,
        status="deleted",
        image_id=image_id,
        message="Image and metadata deleted successfully."
    )
