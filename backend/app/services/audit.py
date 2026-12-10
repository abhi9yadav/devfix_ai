from __future__ import annotations

from typing import Any

from app.core.database import get_db
from app.schemas.user import utcnow


async def log_audit_event(
    *,
    user_id: str,
    action: str,
    resource_type: str,
    resource_id: str = "",
    metadata: dict[str, Any] | None = None,
    ip_address: str = "",
) -> None:
    """Persist security-relevant user/agent actions to audit_logs."""
    try:
        db = get_db()
        await db.audit_logs.insert_one(
            {
                "user_id": user_id,
                "action": action,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "metadata": metadata or {},
                "ip_address": ip_address,
                "created_at": utcnow(),
            }
        )
    except Exception:
        # Audit failure should never silently crash critical error handlers
        pass
