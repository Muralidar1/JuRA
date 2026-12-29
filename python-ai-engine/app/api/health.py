"""
app/api/health.py

Liveness (GET /health) and readiness (GET /ready) endpoints.
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.models.contracts import HealthResponse, ReadinessResponse
from app.services.health_service import HealthService

router = APIRouter(tags=["Health"])


def get_health_service(request: Request) -> HealthService:
    """Resolve HealthService from app state (overridable in tests)."""
    return request.app.state.health_service


@router.get("/health", response_model=HealthResponse, status_code=status.HTTP_200_OK)
async def health_check(request: Request) -> HealthResponse:
    """Return liveness status indicating the FastAPI process is running."""
    settings = request.app.state.settings
    return HealthResponse(
        status="ok",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={
        status.HTTP_200_OK: {"model": ReadinessResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse},
    },
)
async def readiness_check(request: Request, response: Response) -> ReadinessResponse:
    """Check whether required dependencies (PostgreSQL, Qdrant) are available."""
    health_service = get_health_service(request)
    readiness = health_service.check_readiness()
    if not readiness.ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return readiness
