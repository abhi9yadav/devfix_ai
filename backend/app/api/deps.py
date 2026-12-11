from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Depends, Header, HTTPException, Query, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import get_settings
from app.core.database import get_db
from app.core.firebase import verify_firebase_token
from app.schemas.user import UserPreferences, serialize_doc, utcnow


def is_demo_user(user: dict[str, Any] | None) -> bool:
    return bool(user and user.get("user_type") == "demo")


async def _promote_demo_history_to_regular(uid: str, db: AsyncIOMotorDatabase) -> None:
    """Clear TTL expirations on demo records when a visitor upgrades to a permanent account."""
    for coll_name in ("repositories", "scans", "issues", "agent_sessions", "fixes", "pull_requests"):
        cursor = db[coll_name].find({"user_id": uid})
        docs = await cursor.to_list(length=500)
        for doc in docs:
            if "expires_at" in doc:
                await db[coll_name].update_one(
                    {"_id": doc["_id"]},
                    {"$unset": {"expires_at": ""}},
                )
    await db.demo_sessions.delete_many({"user_id": uid})


def _parse_iso_dt(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=UTC)
    if isinstance(raw, str) and raw:
        try:
            dt = datetime.fromisoformat(raw)
            return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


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

    settings = get_settings()
    fb_meta = decoded.get("firebase") or {}
    sign_in_provider = str(fb_meta.get("sign_in_provider") or "").lower()
    is_anonymous = sign_in_provider == "anonymous"

    if is_anonymous and not settings.demo_mode_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Interactive demo mode is disabled on this server.",
        )

    identities = fb_meta.get("identities", {})
    github_ids = identities.get("github.com") or []
    github_uid: int | None = None
    if isinstance(github_ids, list) and github_ids:
        try:
            github_uid = int(github_ids[0])
        except (TypeError, ValueError):
            github_uid = None

    existing = await db.users.find_one({"firebase_uid": firebase_uid})
    if existing:
        existing_type = existing.get("user_type") or "regular"
        if existing_type == "demo" and not is_anonymous:
            # Visitor upgraded/linked anonymous Firebase session to a permanent account
            now = utcnow()
            updates: dict[str, Any] = {
                "user_type": "regular",
                "demo_expires_at": None,
                "is_admin": False,
                "name": decoded.get("name") or decoded.get("email", "Developer").split("@")[0],
                "email": decoded.get("email") or existing.get("email") or "",
                "avatar": decoded.get("picture") or existing.get("avatar") or "",
                "updated_at": now,
            }
            if github_uid:
                updates["github_uid"] = github_uid
            await db.users.update_one({"_id": existing["_id"]}, {"$set": updates})
            await _promote_demo_history_to_regular(str(existing["_id"]), db)
            existing.update(updates)
            return serialize_doc(existing)  # type: ignore[return-value]

        if existing_type == "demo":
            exp_dt = _parse_iso_dt(existing.get("demo_expires_at"))
            if exp_dt and exp_dt < utcnow():
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Demo session expired. Please start a fresh demo session.",
                )

        if github_uid and existing.get("github_uid") != github_uid:
            await db.users.update_one(
                {"_id": existing["_id"]},
                {"$set": {"github_uid": github_uid, "updated_at": utcnow()}},
            )
            existing["github_uid"] = github_uid
        existing.setdefault("user_type", existing_type)
        existing.setdefault("is_admin", False)
        return serialize_doc(existing)  # type: ignore[return-value]

    now = utcnow()
    user_type = "demo" if is_anonymous else "regular"
    demo_expires = (
        now + timedelta(hours=settings.demo_session_ttl_hours) if is_anonymous else None
    )
    user_doc = {
        "firebase_uid": firebase_uid,
        "name": "Demo Visitor"
        if is_anonymous
        else (decoded.get("name") or decoded.get("email", "Developer").split("@")[0]),
        "email": "" if is_anonymous else (decoded.get("email") or ""),
        "avatar": "" if is_anonymous else (decoded.get("picture") or ""),
        "github_uid": github_uid,
        "user_type": user_type,
        "is_admin": False,
        "demo_expires_at": demo_expires,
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


async def require_regular_user(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Block privileged or credential-modifying actions for temporary demo sessions."""
    if is_demo_user(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo sessions cannot perform this action. Create a permanent account to continue.",
        )
    return current_user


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
