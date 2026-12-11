from __future__ import annotations

import logging
from typing import Any

import certifi
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_client: AsyncIOMotorClient | None = None
_db: AsyncIOMotorDatabase | None = None


async def connect_db() -> AsyncIOMotorDatabase:
    global _client, _db
    if _db is not None:
        return _db
    settings = get_settings()
    client_kwargs: dict[str, Any] = {
        "serverSelectionTimeoutMS": 5000,
        "connectTimeoutMS": 5000,
    }
    if settings.mongodb_uri.startswith("mongodb+srv://") or "tls=true" in settings.mongodb_uri.lower():
        client_kwargs["tlsCAFile"] = certifi.where()
    _client = AsyncIOMotorClient(
        settings.mongodb_uri,
        **client_kwargs,
    )
    _db = _client[settings.mongodb_database]
    await init_indexes(_db)
    logger.info("Connected to MongoDB database '%s'", settings.mongodb_database)
    return _db


async def close_db() -> None:
    global _client, _db
    if _client is not None:
        _client.close()
        _client = None
        _db = None


def get_db() -> AsyncIOMotorDatabase:
    if _db is None:
        raise RuntimeError("Database has not been initialized")
    return _db


async def ping_db() -> bool:
    try:
        db = get_db()
        await db.command("ping")
        return True
    except Exception as exc:
        logger.warning("MongoDB ping failed: %s", exc)
        return False


async def init_indexes(db: AsyncIOMotorDatabase) -> None:
    """Ensure required indexes exist for all collections."""
    try:
        await db.users.create_index([("firebase_uid", ASCENDING)], unique=True)
        await db.users.create_index([("email", ASCENDING)])

        await db.github_connections.create_index([("user_id", ASCENDING)], unique=True)
        await db.github_connections.create_index([("github_user_id", ASCENDING)])
        await db.github_connections.create_index([("installation_id", ASCENDING)])
        await db.github_oauth_states.create_index([("nonce", ASCENDING)], unique=True)
        await db.github_oauth_states.create_index([("expires_at", ASCENDING)])

        await db.repositories.create_index(
            [("user_id", ASCENDING), ("full_name", ASCENDING)], unique=True
        )
        await db.repositories.create_index([("user_id", ASCENDING)])

        await db.scans.create_index([("repository_id", ASCENDING), ("started_at", DESCENDING)])
        await db.scans.create_index([("user_id", ASCENDING)])

        await db.issues.create_index([("repository_id", ASCENDING), ("status", ASCENDING)])
        await db.issues.create_index([("scan_id", ASCENDING)])
        await db.issues.create_index([("user_id", ASCENDING), ("severity", ASCENDING)])

        await db.agent_sessions.create_index([("user_id", ASCENDING), ("started_at", DESCENDING)])
        await db.agent_sessions.create_index([("repository_id", ASCENDING)])

        await db.fixes.create_index([("issue_id", ASCENDING)])
        await db.fixes.create_index([("session_id", ASCENDING)])
        await db.fixes.create_index([("user_id", ASCENDING)])

        await db.pull_requests.create_index([("repository_id", ASCENDING)])
        await db.pull_requests.create_index([("fix_id", ASCENDING)], unique=True)

        await db.audit_logs.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
        await db.llm_preferences.create_index([("user_id", ASCENDING)], unique=True)
        await db.llm_usage.create_index([("user_id", ASCENDING), ("timestamp", DESCENDING)])
        await db.llm_usage.create_index([("session_id", ASCENDING)])
        await db.llm_usage.create_index([("provider_config_id", ASCENDING), ("timestamp", DESCENDING)])
        await db.user_llm_providers.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
        await db.user_llm_providers.create_index(
            [("user_id", ASCENDING), ("enabled", ASCENDING), ("fallback_priority", ASCENDING)]
        )

        # Demo sessions & automatic TTL cleanup of expired demo workspace records
        await db.demo_sessions.create_index([("user_id", ASCENDING)], unique=True)
        await db.demo_sessions.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)
        await db.demo_ip_usage.create_index([("ip_hash", ASCENDING)], unique=True)
        await db.demo_ip_usage.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)
        for coll_name in ("repositories", "scans", "issues", "agent_sessions", "fixes", "pull_requests"):
            await db[coll_name].create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)
    except Exception as exc:
        logger.warning("Index creation skipped or failed: %s", exc)
