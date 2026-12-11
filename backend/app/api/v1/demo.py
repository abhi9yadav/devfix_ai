from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field

from app.api.deps import get_current_user, is_demo_user
from app.core.database import get_db
from app.schemas.agent import PullRequestOut
from app.schemas.user import ApiResponse
from app.services.demo_service import demo_service

router = APIRouter(prefix="/demo", tags=["Demo Workspace"])


class DemoPullRequestCreate(BaseModel):
    fix_id: str
    title: str | None = Field(default=None, max_length=250)
    body: str | None = Field(default=None, max_length=10000)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first
    return request.client.host if request.client else ""


@router.post("/initialize", response_model=ApiResponse[dict[str, Any]])
async def initialize_demo_workspace(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    data = await demo_service.initialize_demo_session(
        current_user, db, client_ip=_client_ip(request)
    )
    return ApiResponse(data=data)


@router.get("/session", response_model=ApiResponse[dict[str, Any]])
async def get_demo_session(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    data = await demo_service.initialize_demo_session(
        current_user, db, client_ip=_client_ip(request)
    )
    return ApiResponse(data=data)


@router.post("/reset", response_model=ApiResponse[dict[str, Any]])
async def reset_demo_workspace(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    if not is_demo_user(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only temporary demo sessions can be reset via /demo/reset.",
        )
    data = await demo_service.reset_demo_workspace(
        current_user, db, client_ip=_client_ip(request)
    )
    return ApiResponse(data=data, message="Demo workspace reset to a clean state")


@router.get("/repository", response_model=ApiResponse[dict[str, Any]])
async def get_demo_repository(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    data = await demo_service.get_demo_repository_snapshot(current_user, db)
    return ApiResponse(data=data)


@router.post("/example-fix", response_model=ApiResponse[dict[str, Any]])
async def create_or_get_demo_example_fix(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    data = await demo_service.get_or_create_example_fix(
        current_user, db, client_ip=_client_ip(request)
    )
    return ApiResponse(data=data)


@router.post("/pull-requests", response_model=ApiResponse[PullRequestOut])
async def create_demo_pull_request(
    payload: DemoPullRequestCreate,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[PullRequestOut]:
    pr_doc = await demo_service.create_simulated_demo_pr(
        user=current_user,
        fix_id=payload.fix_id,
        title=payload.title,
        body=payload.body,
        db=db,
        client_ip=_client_ip(request),
    )
    return ApiResponse(
        data=PullRequestOut(**pr_doc),
        message="Simulated Demo Pull Request created (no external GitHub writes executed).",
    )
