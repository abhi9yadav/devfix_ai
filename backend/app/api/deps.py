from __future__ import annotations

from typing import Any

from fastapi import Depends, Header, HTTPException, Query, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.database import get_db
from app.core.firebase import verify_firebase_token
from app.schemas.user import UserPreferences, serialize_doc, utcnow


async def _resolve_user_from_token(token: str, db: AsyncIOMotorDatabase) -> dict[str, Any]:
    try:
        decoded = verify_firebase_token(token)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired authentication token: {exc}",
        ) from exc

    firebase_uid = decoded.get("uid")
    if not firebase_uid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing user identifier",
        )

    identities = decoded.get("firebase", {}).get("identities", {})
    github_ids = identities.get("github.com") or []
    github_uid: int | None = None
    if isinstance(github_ids, list) and github_ids:
        try:
            github_uid = int(github_ids[0])
        except (TypeError, ValueError):
            github_uid = None

    existing = await db.users.find_one({"firebase_uid": firebase_uid})
    if existing:
        if github_uid and existing.get("github_uid") != github_uid:
            await db.users.update_one(
                {"_id": existing["_id"]},
                {"$set": {"github_uid": github_uid, "updated_at": utcnow()}},
            )
            existing["github_uid"] = github_uid
        return serialize_doc(existing)  # type: ignore[return-value]

    now = utcnow()
    user_doc = {
        "firebase_uid": firebase_uid,
        "name": decoded.get("name") or decoded.get("email", "Developer").split("@")[0],
        "email": decoded.get("email") or "",
        "avatar": decoded.get("picture") or "",
        "github_uid": github_uid,
        "preferences": UserPreferences().model_dump(),
        "created_at": now,
        "updated_at": now,
    }
    res = await db.users.insert_one(user_doc)
    user_doc["_id"] = res.inserted_id
    return serialize_doc(user_doc)  # type: ignore[return-value]


async def get_current_user(
    authorization: str | None = Header(default=None),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer authentication token",
        )
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Empty Bearer authentication token",
        )
    return await _resolve_user_from_token(token, db)


async def get_current_user_sse(
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Allow EventSource connections to pass token via query param or Bearer header."""
    resolved = None
    if authorization and authorization.startswith("Bearer "):
        resolved = authorization.split(" ", 1)[1].strip()
    elif token:
        resolved = token.strip()
    if not resolved:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token required for stream",
        )
    return await _resolve_user_from_token(resolved, db)
