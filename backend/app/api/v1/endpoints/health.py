
from fastapi import APIRouter

from app.core.config import settings
from app.core.constants import HEALTH_STATUS
from app.schemas.responses import HealthResponse


router = APIRouter()


@router.get(
    "/health",
    response_model=HealthResponse,
    tags=["Health"]
)
async def health_check():

    return HealthResponse(
        success=True,
        status=HEALTH_STATUS,
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV
    )
