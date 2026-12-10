from __future__ import annotations

import json
import logging
from typing import Any

import firebase_admin
from firebase_admin import auth as firebase_auth
from firebase_admin import credentials

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_initialized = False


def init_firebase() -> None:
    global _initialized
    if _initialized or firebase_admin._apps:
        _initialized = True
        return

    settings = get_settings()
    cred: credentials.Base | None = None

    if settings.firebase_service_account_json:
        info = json.loads(settings.firebase_service_account_json)
        cred = credentials.Certificate(info)
    elif settings.resolved_service_account_path:
        cred = credentials.Certificate(str(settings.resolved_service_account_path))

    if cred is not None:
        options = {"projectId": settings.firebase_project_id} if settings.firebase_project_id else None
        firebase_admin.initialize_app(cred, options=options)
        _initialized = True
        logger.info("Firebase Admin SDK initialized")
    else:
        logger.warning("Firebase Admin credentials not found; token verification will fail unless mocked in tests")


def verify_firebase_token(id_token: str) -> dict[str, Any]:
    init_firebase()
    return firebase_auth.verify_id_token(id_token, check_revoked=False)
