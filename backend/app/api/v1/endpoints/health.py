"""Health check endpoint for operational readiness and liveness."""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.api.deps import get_cached_settings
from app.core.config import Settings
from app.db.database import check_db_health
from app.models.domain import utc_now
from app.models.schemas import HealthCheckResponse

router = APIRouter(tags=["Health"])


@router.get(
    "/healthz",
    response_model=HealthCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Application Health Check",
    description="Returns operational status and connectivity without exposing internal secrets.",
)
async def get_healthz(
    settings: Settings = Depends(get_cached_settings),
) -> JSONResponse:
    """Verify application liveness and SQLite connectivity."""
    db_ok = await check_db_health(settings.db_path)
    current_time = utc_now()

    response_payload = {
        "status": "ok" if db_ok else "degraded",
        "environment": settings.app_env,
        "database": "connected" if db_ok else "unhealthy",
        "version": "0.1.0",
        "timestamp": current_time.isoformat(),
    }

    http_status = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=http_status, content=response_payload)
