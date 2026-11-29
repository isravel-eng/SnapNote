
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import SnapNoteError
from app.core.logging import configure_logging

from contextlib import asynccontextmanager
from app.storage.local_storage import initialize_storage


configure_logging()

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_storage()
    yield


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
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": {
                "message": exc.message
            }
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

