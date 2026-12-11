from __future__ import annotations

from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Request, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.api.deps import get_current_user
from app.core.database import get_db
from app.schemas.user import ApiResponse, UserOut, UserUpdate, serialize_doc, utcnow
from app.services.audit import log_audit_event

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=ApiResponse[UserOut])
async def get_me(current_user: dict[str, Any] = Depends(get_current_user)) -> ApiResponse[UserOut]:
    return ApiResponse(data=UserOut(**current_user))


@router.patch("/me", response_model=ApiResponse[UserOut])
async def update_me(
    payload: UserUpdate,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[UserOut]:
    updates: dict[str, Any] = {"updated_at": utcnow()}
    if payload.name is not None:
        updates["name"] = payload.name
    if payload.avatar is not None:
        updates["avatar"] = payload.avatar
    if payload.preferences is not None:
        updates["preferences"] = payload.preferences.model_dump()

    await db.users.update_one(
        {"_id": ObjectId(current_user["id"])},
        {"$set": updates},
    )
    updated = await db.users.find_one({"_id": ObjectId(current_user["id"])})
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    await log_audit_event(
        user_id=current_user["id"],
        action="user.updated",
        resource_type="user",
        resource_id=current_user["id"],
        ip_address=request.client.host if request.client else "",
    )
    return ApiResponse(data=UserOut(**serialize_doc(updated)))  # type: ignore[arg-type]


@router.delete("/me", response_model=ApiResponse[dict[str, bool]])
async def delete_me(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    """Delete all user-owned data across collections."""
    uid = current_user["id"]
    await db.pull_requests.delete_many({"user_id": uid})
    await db.fixes.delete_many({"user_id": uid})
    await db.agent_sessions.delete_many({"user_id": uid})
    await db.issues.delete_many({"user_id": uid})
    await db.scans.delete_many({"user_id": uid})
    await db.repositories.delete_many({"user_id": uid})
    await db.github_connections.delete_many({"user_id": uid})
    await db.github_oauth_states.delete_many({"user_id": uid})
    await db.demo_sessions.delete_many({"user_id": uid})
    await db.user_llm_providers.delete_many({"user_id": uid})
    await db.llm_preferences.delete_many({"user_id": uid})
    await db.llm_usage.delete_many({"user_id": uid})
    await db.audit_logs.delete_many({"user_id": uid})
    await db.users.delete_one({"_id": ObjectId(uid)})
    return ApiResponse(data={"deleted": True}, message="Account and associated data deleted")
