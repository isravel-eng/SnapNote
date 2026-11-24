
from fastapi import APIRouter, File, UploadFile
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.schemas.processing import ImageUploadResponse
from app.services.processing_service import process_upload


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
