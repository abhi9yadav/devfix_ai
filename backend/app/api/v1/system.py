from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.database import ping_db

router = APIRouter(tags=["System"])


@router.get("/health")
async def health() -> dict[str, str]:
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.environment,
    }


@router.get("/ready")
async def ready() -> JSONResponse:
    db_ok = await ping_db()
    settings = get_settings()
    status_code = 200 if db_ok else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ready" if db_ok else "degraded",
            "database": "connected" if db_ok else "disconnected",
            "llm_configured": bool(settings.resolved_llm_api_key),
            "github_app_configured": settings.github_app_configured,
            "github_oauth_configured": settings.github_app_configured or settings.github_oauth_configured,
        },
    )
