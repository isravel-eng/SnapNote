"""Collection-based multi-image review, batch processing and PPTX export routes."""

from typing import Literal

from fastapi import APIRouter, Body, File, Form, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.constants import PPTX_MEDIA_TYPE
from app.core.exceptions import SnapNoteError
from app.schemas.collections import (
    ApprovalRequest,
    ApprovalResponseSchema,
    CollectionDeleteResponseSchema,
    CollectionViewSchema,
    CreateCollectionRequest,
    FinalizeRequest,
    ImageDetailResponseSchema,
    PreviewRequest,
    ProcessRequest,
    ProcessResponseSchema,
    ProgressResponseSchema,
    RejectResponseSchema,
    UploadResponseSchema,
)
from app.services.collection_export_service import (
    build_collection_pptx,
    remove_temp_file,
)
from app.services.collection_review_service import (
    approve_image,
    get_original_asset,
    get_review_image_asset,
    get_thumbnail_asset,
    register_uploads,
    reject_image,
    render_preview,
)
from app.services.collection_service import (
    create_collection,
    delete_collection,
    finalize_collection,
    get_collection_view,
    get_image_detail,
    get_progress,
    start_processing,
)


router = APIRouter()

_NO_STORE = {"Cache-Control": "no-store"}


@router.post(
    "",
    response_model=CollectionViewSchema,
    status_code=201,
    tags=["Collections"],
    summary="Create a new image-processing collection",
)
async def create_collection_endpoint(
    payload: CreateCollectionRequest | None = Body(default=None),
):
    result = await run_in_threadpool(create_collection, payload)
    return JSONResponse(status_code=201, content=result, headers=_NO_STORE)


@router.get(
    "/{collection_id}",
    response_model=CollectionViewSchema,
    tags=["Collections"],
    summary="Retrieve collection state, counts, ordered images and export info",
)
async def get_collection_endpoint(
    collection_id: str,
    view: Literal["summary", "full"] = Query(
        default="summary",
        description="Use 'summary' for overview/grid or 'full' to include per-image timelines and stages.",
    ),
):
    result = await run_in_threadpool(get_collection_view, collection_id, view)
    return JSONResponse(status_code=200, content=result, headers=_NO_STORE)


@router.delete(
    "/{collection_id}",
    response_model=CollectionDeleteResponseSchema,
    tags=["Collections"],
    summary="Delete a collection and all associated images and artifacts",
)
async def delete_collection_endpoint(collection_id: str):
    result = await run_in_threadpool(delete_collection, collection_id)
    return JSONResponse(status_code=200, content=result, headers=_NO_STORE)


@router.get(
    "/{collection_id}/progress",
    response_model=ProgressResponseSchema,
    tags=["Collections"],
    summary="Poll review and batch-processing progress for a collection",
)
async def get_collection_progress_endpoint(collection_id: str):
    result = await run_in_threadpool(get_progress, collection_id)
    return JSONResponse(status_code=200, content=result, headers=_NO_STORE)


@router.post(
    "/{collection_id}/images",
    response_model=UploadResponseSchema,
    status_code=201,
    tags=["Collections"],
    summary="Upload one or more images into a collection for corner detection and review",
)
async def upload_collection_images_endpoint(
    collection_id: str,
    files: list[UploadFile] = File(...),
    client_upload_ids: list[str] | None = Form(
        default=None,
        description="Optional per-file idempotency keys in the same order as 'files'.",
    ),
):
    if not files:
        raise SnapNoteError(
            "At least one file is required.",
            status_code=400,
            code="NO_FILES_PROVIDED",
        )

    max_files = int(settings.UPLOAD_MAX_FILES_PER_REQUEST)
    if len(files) > max_files:
        for upload in files:
            await upload.close()
        raise SnapNoteError(
            f"At most {max_files} files per request.",
            status_code=400,
            code="TOO_MANY_FILES",
            details={"max_files": max_files, "received": len(files)},
        )

    if client_upload_ids is not None and len(client_upload_ids) != len(files):
        for upload in files:
            await upload.close()
        raise SnapNoteError(
            "client_upload_ids must match the number of files.",
            status_code=400,
            code="CLIENT_IDS_MISMATCH",
            details={"files": len(files), "client_upload_ids": len(client_upload_ids)},
        )

    max_bytes = int(settings.MAX_UPLOAD_SIZE_MB) * 1024 * 1024
    prepared_files: list[tuple[str, bytes]] = []
    try:
        for upload in files:
            content = await upload.read(max_bytes + 1)
            prepared_files.append((upload.filename or "uploaded_image", content))
    finally:
        for upload in files:
            await upload.close()

    normalized_ids: list[str | None] = (
        [item.strip() or None for item in client_upload_ids]
        if client_upload_ids is not None
        else [None] * len(prepared_files)
    )

    payload, http_status = await run_in_threadpool(
        register_uploads,
        collection_id,
        prepared_files,
        normalized_ids,
    )
    return JSONResponse(status_code=http_status, content=payload, headers=_NO_STORE)


@router.get(
    "/{collection_id}/images/{image_id}",
    response_model=ImageDetailResponseSchema,
    tags=["Collections"],
    summary="Retrieve full review, detection and processing details for one collection image",
)
async def get_collection_image_detail_endpoint(collection_id: str, image_id: str):
    result = await run_in_threadpool(get_image_detail, collection_id, image_id)
    return JSONResponse(status_code=200, content=result, headers=_NO_STORE)


@router.get(
    "/{collection_id}/images/{image_id}/original",
    tags=["Collections"],
    summary="Download the preserved original image before or after processing",
)
async def get_collection_image_original_endpoint(collection_id: str, image_id: str):
    path, media_type, filename = await run_in_threadpool(
        get_original_asset,
        collection_id,
        image_id,
    )
    return FileResponse(
        path=path,
        media_type=media_type,
        filename=filename,
    )


@router.get(
    "/{collection_id}/images/{image_id}/review-image",
    tags=["Collections"],
    summary="Retrieve the EXIF-upright review JPEG used for interactive corner editing",
)
async def get_collection_review_image_endpoint(collection_id: str, image_id: str):
    path, headers = await run_in_threadpool(
        get_review_image_asset,
        collection_id,
        image_id,
    )
    return FileResponse(
        path=path,
        media_type="image/jpeg",
        headers=headers,
    )


@router.post(
    "/{collection_id}/images/{image_id}/preview",
    tags=["Collections"],
    summary="Generate a stateless rectified preview JPEG for candidate four-corner coordinates",
)
async def preview_collection_image_endpoint(
    collection_id: str,
    image_id: str,
    payload: PreviewRequest,
    max_edge: int | None = Query(
        default=None,
        description="Maximum longest edge in pixels for the returned preview JPEG.",
    ),
):
    resolved_max_edge = (
        int(settings.PREVIEW_DEFAULT_MAX_EDGE) if max_edge is None else max_edge
    )
    if (
        resolved_max_edge < int(settings.PREVIEW_MIN_EDGE)
        or resolved_max_edge > int(settings.PREVIEW_MAX_EDGE)
    ):
        raise SnapNoteError(
            f"max_edge must be between {settings.PREVIEW_MIN_EDGE} and {settings.PREVIEW_MAX_EDGE}.",
            status_code=400,
            code="INVALID_MAX_EDGE",
        )

    jpeg_bytes, headers = await run_in_threadpool(
        render_preview,
        collection_id,
        image_id,
        payload,
        resolved_max_edge,
    )
    return Response(content=jpeg_bytes, media_type="image/jpeg", headers=headers)


@router.put(
    "/{collection_id}/images/{image_id}/approval",
    response_model=ApprovalResponseSchema,
    tags=["Collections"],
    summary="Approve an image with detected or manually adjusted corners (no warp performed yet)",
)
async def approve_collection_image_endpoint(
    collection_id: str,
    image_id: str,
    payload: ApprovalRequest,
):
    result = await run_in_threadpool(approve_image, collection_id, image_id, payload)
    return JSONResponse(status_code=200, content=result, headers=_NO_STORE)


@router.delete(
    "/{collection_id}/images/{image_id}",
    response_model=RejectResponseSchema,
    tags=["Collections"],
    summary="Reject and purge an image before finalization while preserving collection order",
)
async def reject_collection_image_endpoint(collection_id: str, image_id: str):
    result = await run_in_threadpool(reject_image, collection_id, image_id)
    return JSONResponse(status_code=200, content=result, headers=_NO_STORE)


@router.get(
    "/{collection_id}/images/{image_id}/thumbnail",
    tags=["Collections"],
    summary="Retrieve a JPEG thumbnail for the collection gallery grid",
)
async def get_collection_image_thumbnail_endpoint(
    collection_id: str,
    image_id: str,
    max_edge: int | None = Query(
        default=None,
        description="Maximum longest edge in pixels for the thumbnail JPEG.",
    ),
):
    resolved_max_edge = (
        int(settings.THUMBNAIL_DEFAULT_MAX_EDGE) if max_edge is None else max_edge
    )
    if (
        resolved_max_edge < int(settings.THUMBNAIL_MIN_EDGE)
        or resolved_max_edge > int(settings.THUMBNAIL_MAX_EDGE)
    ):
        raise SnapNoteError(
            f"max_edge must be between {settings.THUMBNAIL_MIN_EDGE} and {settings.THUMBNAIL_MAX_EDGE}.",
            status_code=400,
            code="INVALID_MAX_EDGE",
        )

    path = await run_in_threadpool(
        get_thumbnail_asset,
        collection_id,
        image_id,
        resolved_max_edge,
    )
    return FileResponse(
        path=path,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.post(
    "/{collection_id}/finalize",
    response_model=CollectionViewSchema,
    tags=["Collections"],
    summary="Finalize collection review so batch processing can start",
)
async def finalize_collection_endpoint(
    collection_id: str,
    payload: FinalizeRequest | None = Body(default=None),
):
    request = payload if payload is not None else FinalizeRequest()
    result = await run_in_threadpool(finalize_collection, collection_id, request)
    return JSONResponse(status_code=200, content=result, headers=_NO_STORE)


@router.post(
    "/{collection_id}/process",
    response_model=ProcessResponseSchema,
    status_code=202,
    tags=["Collections"],
    summary="Start batch processing for all approved images (or retry failed images)",
)
async def process_collection_endpoint(
    collection_id: str,
    payload: ProcessRequest | None = Body(default=None),
):
    request = payload if payload is not None else ProcessRequest()
    result, http_status = await run_in_threadpool(
        start_processing,
        collection_id,
        request,
    )
    return JSONResponse(status_code=http_status, content=result, headers=_NO_STORE)


@router.get(
    "/{collection_id}/download/pptx",
    tags=["Export"],
    summary="Download a 16:9 PowerPoint presentation containing all processed compressed images",
    description=(
        "Builds a single-image-per-slide PowerPoint (.pptx) from the final "
        "**compressed** variants of all successfully processed approved images, "
        "in their original upload order. Aspect ratio is preserved with contain-fit "
        "positioning and no cropping. Partial exports are permitted by default and "
        "flagged via response headers unless ``require_complete=true`` is passed."
    ),
    response_class=FileResponse,
    responses={
        200: {
            "content": {PPTX_MEDIA_TYPE: {}},
            "description": "PowerPoint presentation returned as a downloadable attachment.",
        },
        400: {"description": "Invalid collection ID."},
        404: {"description": "Collection not found."},
        409: {
            "description": "Collection not ready, incomplete (when require_complete=true), or no exportable images."
        },
        500: {"description": "PPTX export failure."},
    },
)
async def download_collection_pptx_endpoint(
    collection_id: str,
    require_complete: bool = Query(
        default=False,
        description="If true, return 409 EXPORT_INCOMPLETE when any approved image failed or is missing.",
    ),
):
    result = await run_in_threadpool(
        build_collection_pptx,
        collection_id,
        require_complete,
    )
    filename = result["filename"]
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-SnapNote-Slide-Count": str(result["slide_count"]),
        "X-SnapNote-Export-Partial": "true" if result["partial"] else "false",
        "X-SnapNote-Excluded-Count": str(result["excluded_count"]),
    }
    return FileResponse(
        path=result["path"],
        media_type=PPTX_MEDIA_TYPE,
        filename=filename,
        headers=headers,
        background=BackgroundTask(remove_temp_file, str(result["path"])),
    )
