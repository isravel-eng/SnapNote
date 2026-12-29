
from fastapi import APIRouter

from app.api.v1.endpoints import collections, health, processing

api_router = APIRouter()

api_router.include_router(health.router)

api_router.include_router(
    processing.router,
    prefix="/processing"
)

api_router.include_router(
    collections.router,
    prefix="/collections"
)
