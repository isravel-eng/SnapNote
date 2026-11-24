
from fastapi import APIRouter

from app.api.v1.endpoints import health, processing

api_router = APIRouter()

api_router.include_router(health.router)

api_router.include_router(
    processing.router,
    prefix="/processing"
)
