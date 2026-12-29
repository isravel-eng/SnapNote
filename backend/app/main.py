
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import SnapNoteError
from app.core.logging import configure_logging
from app.services.batch_runner import shutdown_runner
from app.services.collection_export_service import sweep_stale_exports
from app.services.collection_service import run_startup_recovery
from app.storage.local_storage import initialize_storage


configure_logging()

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_storage()
    run_startup_recovery()
    try:
        sweep_stale_exports()
    except Exception:
        logger.exception("Stale temp export sweep failed")
    try:
        yield
    finally:
        shutdown_runner()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="SnapNote Image Processing Backend",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)


app.include_router(
    api_router,
    prefix=settings.API_V1_PREFIX
)


@app.exception_handler(SnapNoteError)
async def snapnote_exception_handler(
    request: Request,
    exc: SnapNoteError
):
    error_body: dict = {"message": exc.message}
    if exc.code is not None:
        error_body["code"] = exc.code
    if exc.details is not None:
        error_body["details"] = exc.details

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": error_body,
        }
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError
):
    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "error": {
                "message": "Request validation failed.",
                "code": "VALIDATION_ERROR",
                "details": {
                    "errors": jsonable_encoder(exc.errors()),
                },
            },
        }
    )


@app.exception_handler(Exception)
async def general_exception_handler(
    request: Request,
    exc: Exception
):
    logger.exception(
        "Unhandled application error: %s",
        exc
    )

    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "error": {
                "message": "Internal server error"
            }
        }
    )


@app.get("/", tags=["Root"])
async def root():
    return {
        "success": True,
        "message": "SnapNote backend is running",
        "docs": "/docs"
    }
