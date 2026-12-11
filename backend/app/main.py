from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import llm_routes
from app.api.v1 import agents, dashboard, demo, fixes, github, repositories, scans, system, users
from app.core.config import get_settings
from app.core.database import close_db, connect_db
from app.core.firebase import init_firebase
from app.middleware.security import RateLimitMiddleware, SecurityHeadersMiddleware

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info("Starting %s in %s mode", settings.app_name, settings.environment)
    if settings.environment == "production":
        issues = settings.validate_production_config()
        if issues:
            raise RuntimeError(
                "Mandatory production configuration missing or invalid: " + "; ".join(issues)
            )
    init_firebase()
    await connect_db()
    yield
    await close_db()
    logger.info("Shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="DevFix AI API",
        version="1.0.0",
        description="Autonomous Software Engineering Agent API for bug detection, patch generation, validation, and PR creation.",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RateLimitMiddleware, max_requests_per_minute=settings.rate_limit_per_minute)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.resolved_cors_origins,
        allow_origin_regex=settings.resolved_cors_origin_regex,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Cache-Control", "Last-Event-ID"],
    )

    # System routes (/health, /ready)
    app.include_router(system.router)

    # Versioned v1 routes
    app.include_router(users.router, prefix=settings.api_v1_prefix)
    app.include_router(github.router, prefix=settings.api_v1_prefix)
    app.include_router(repositories.router, prefix=settings.api_v1_prefix)
    app.include_router(scans.router, prefix=settings.api_v1_prefix)
    app.include_router(agents.router, prefix=settings.api_v1_prefix)
    app.include_router(fixes.router, prefix=settings.api_v1_prefix)
    app.include_router(dashboard.router, prefix=settings.api_v1_prefix)
    app.include_router(demo.router, prefix=settings.api_v1_prefix)
    app.include_router(llm_routes.router, prefix=settings.api_v1_prefix)

    return app


app = create_app()
