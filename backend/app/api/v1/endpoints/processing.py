import os

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.constants import FORMAT_MEDIA_TYPES
from app.schemas.processing import (
    ImageDeleteResponse,
    ImageMetadataResponse,
    ImageUploadResponse,
)
from app.services.export_service import generate_pdf_export, get_image_export
from app.services.processing_service import (
    build_pipeline_config,
    delete_image,
    get_image_metadata_response,
    get_original_image,
    get_processed_variant,
    process_upload,
)


router = APIRouter()


@router.post(
    "/upload",
    response_model=ImageUploadResponse,
    status_code=201,
    tags=["Processing"],
    summary="Upload and process a board image",
)
async def upload_image(
    file: UploadFile = File(...),
    manual_corners: str | None = Form(
        default=None,
        description="Optional JSON array of 4 [x, y] corners in TL, TR, BR, BL order."
    ),
    enable_segmentation: bool | None = Form(
        default=None,
        description="Enable optional diagnostic segmentation and morphology stage."
    ),
    output_format: str | None = Form(
        default=None,
        description="Target compressed output format: JPEG, PNG, or WEBP."
    ),
    compression_quality: int | None = Form(
        default=None,
        description="Compression quality (1-100) for JPEG or WEBP outputs."
    ),
):
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    try:
        content = await file.read(max_bytes + 1)
    finally:
        await file.close()

    config = build_pipeline_config(
        manual_corners=manual_corners,
        enable_segmentation=enable_segmentation,
        output_format=output_format,
        compression_quality=compression_quality,
    )

    return await run_in_threadpool(
        process_upload,
        content,
        file.filename or "uploaded_image",
        config,
    )


@router.get(
    "/{image_id}",
    response_model=ImageMetadataResponse,
    tags=["Processing"],
    summary="Retrieve image processing metadata, timeline, and output URLs",
)
async def retrieve_image_metadata(image_id: str):
    return await run_in_threadpool(
        get_image_metadata_response,
        image_id,
    )


@router.get(
    "/{image_id}/original",
    tags=["Processing"],
    summary="Download the preserved original image",
)
async def retrieve_original_image(image_id: str):
    original_path, metadata = await run_in_threadpool(
        get_original_image,
        image_id,
    )

    return FileResponse(
        path=original_path,
        media_type=FORMAT_MEDIA_TYPES[metadata.format],
        filename=metadata.original_filename,
    )


async def _serve_processed_variant(image_id: str, variant: str) -> FileResponse:
    variant_path, media_type, filename = await run_in_threadpool(
        get_processed_variant,
        image_id,
        variant,
    )
    return FileResponse(
        path=variant_path,
        media_type=media_type,
        filename=filename,
    )


@router.get(
    "/{image_id}/rectified",
    tags=["Processing"],
    summary="Download the rectified board PNG image",
)
async def retrieve_rectified_image(image_id: str):
    return await _serve_processed_variant(image_id, "rectified")


@router.get(
    "/{image_id}/enhanced",
    tags=["Processing"],
    summary="Download the enhanced full-colour PNG image",
)
async def retrieve_enhanced_image(image_id: str):
    return await _serve_processed_variant(image_id, "enhanced")


@router.get(
    "/{image_id}/segmented",
    tags=["Processing"],
    summary="Download the optional single-channel diagnostic segmentation PNG",
)
async def retrieve_segmented_image(image_id: str):
    return await _serve_processed_variant(image_id, "segmented")


@router.get(
    "/{image_id}/compressed",
    tags=["Processing"],
    summary="Download the compressed enhanced image",
)
async def retrieve_compressed_image(image_id: str):
    return await _serve_processed_variant(image_id, "compressed")


@router.get(
    "/{image_id}/download/image",
    tags=["Export"],
    summary="Download the compressed image as an attachment",
    description=(
        "Returns the final **compressed** variant of a processed image as a "
        "downloadable attachment. The file is served without re-encoding using "
        "the original MIME type (JPEG, PNG, or WEBP). The download filename "
        "follows the pattern ``SnapNote_{image_id}.{ext}``."
    ),
    responses={
        200: {"description": "Compressed image file returned as an attachment."},
        400: {"description": "Invalid image ID."},
        404: {"description": "Image or compressed variant not found."},
        500: {"description": "Unexpected export failure."},
    },
)
async def download_image(image_id: str):
    """Download the compressed image as a file attachment."""
    variant_path, media_type, download_filename = await run_in_threadpool(
        get_image_export,
        image_id,
    )
    return FileResponse(
        path=variant_path,
        media_type=media_type,
        filename=download_filename,
        headers={
            "Content-Disposition": f'attachment; filename="{download_filename}"'
        },
    )


@router.get(
    "/{image_id}/download/pdf",
    tags=["Export"],
    summary="Download a single-page image-based PDF of the compressed image",
    description=(
        "Generates and returns a single-page image-based PDF from the final "
        "**compressed** variant. The image's aspect ratio and orientation are "
        "preserved. Transparency is flattened onto a white background. "
        "The PDF is **not** searchable — it contains no OCR text layer. "
        "The download filename follows the pattern ``SnapNote_{image_id}.pdf``."
    ),
    response_class=FileResponse,
    responses={
        200: {
            "content": {"application/pdf": {}},
            "description": "Single-page image-based PDF returned as an attachment.",
        },
        400: {"description": "Invalid image ID."},
        404: {"description": "Image or compressed variant not found."},
        500: {"description": "PDF generation failure or unexpected error."},
    },
)
async def download_pdf(image_id: str):
    """Generate and download a single-page image-based PDF of the compressed image."""
    tmp_path, download_filename = await run_in_threadpool(
        generate_pdf_export,
        image_id,
    )
    return FileResponse(
        path=tmp_path,
        media_type="application/pdf",
        filename=download_filename,
        headers={
            "Content-Disposition": f'attachment; filename="{download_filename}"'
        },
        background=BackgroundTask(os.unlink, str(tmp_path)),
    )


@router.get(
    "/{image_id}/{variant}",
    tags=["Processing"],
    include_in_schema=False,
)
async def retrieve_unknown_variant(image_id: str, variant: str):
    return await _serve_processed_variant(image_id, variant)


@router.delete(
    "/{image_id}",
    response_model=ImageDeleteResponse,
    tags=["Processing"],
    summary="Delete an image and all associated processed files and metadata",
)
async def remove_image(image_id: str):
    await run_in_threadpool(
        delete_image,
        image_id,
    )

    return ImageDeleteResponse(
        success=True,
        status="deleted",
        image_id=image_id,
        message="Image and metadata deleted successfully.",
    )
