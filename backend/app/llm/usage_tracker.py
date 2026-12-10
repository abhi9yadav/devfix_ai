from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
from typing import Any

from app.core.database import get_db
from app.llm.schemas import ModelPricing


def compute_estimated_cost(
    pricing: ModelPricing | None,
    input_tokens: int,
    output_tokens: int,
) -> float | None:
    """Estimate USD cost strictly when verified numeric pricing exists; never fabricate pricing."""
    if not pricing or pricing.unknown:
        return None
    if pricing.prompt is None or pricing.completion is None:
        return None
    cost = (input_tokens * float(pricing.prompt)) + (output_tokens * float(pricing.completion))
    return round(cost, 6)


class UsageTracker:
    """Persists sanitized LLM usage logs and fallback history without storing source code or prompts."""

    def __init__(self, memory_limit: int = 200) -> None:
        self._recent_logs: deque[dict[str, Any]] = deque(maxlen=memory_limit)
        self._fallback_events: deque[dict[str, Any]] = deque(maxlen=memory_limit)

    async def record_usage(
        self,
        *,
        user_id: str,
        session_id: str,
        agent_name: str,
        provider: str,
        model: str,
        request_status: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        latency_ms: int = 0,
        error_code: str = "",
        fallback_reason: str = "",
        provider_config_id: str = "",
        credential_source: str = "built_in",
        estimated_cost_usd: float | None = None,
    ) -> None:
        entry = {
            "user_id": user_id,
            "session_id": session_id,
            "agent_name": agent_name,
            "provider": provider,
            "provider_config_id": provider_config_id,
            "credential_source": credential_source,
            "model": model,
            "request_status": request_status,
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "latency_ms": int(latency_ms),
            "estimated_cost_usd": estimated_cost_usd,
            "is_estimated": estimated_cost_usd is not None,
            "error_code": error_code,
            "fallback_reason": fallback_reason[:200] if fallback_reason else "",
            "timestamp": datetime.now(UTC),
        }
        self._recent_logs.appendleft({**entry, "timestamp": entry["timestamp"].isoformat()})
        if fallback_reason:
            self._fallback_events.appendleft({**entry, "timestamp": entry["timestamp"].isoformat()})

        try:
            db = get_db()
            await db.llm_usage.insert_one(entry)
        except Exception:
            pass

    async def get_usage_logs(self, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        try:
            db = get_db()
            docs = (
                await db.llm_usage.find({"user_id": user_id})
                .sort("timestamp", -1)
                .to_list(length=limit)
            )
            if docs:
                out = []
                for d in docs:
                    item = {k: v for k, v in d.items() if k != "_id"}
                    if isinstance(item.get("timestamp"), datetime):
                        item["timestamp"] = item["timestamp"].isoformat()
                    out.append(item)
                return out
        except Exception:
            pass
        return [d for d in self._recent_logs if not user_id or d.get("user_id") == user_id][:limit]

    async def get_fallback_history(self, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        try:
            db = get_db()
            docs = (
                await db.llm_usage.find({"user_id": user_id, "fallback_reason": {"$ne": ""}})
                .sort("timestamp", -1)
                .to_list(length=limit)
            )
            if docs:
                out = []
                for d in docs:
                    item = {k: v for k, v in d.items() if k != "_id"}
                    if isinstance(item.get("timestamp"), datetime):
                        item["timestamp"] = item["timestamp"].isoformat()
                    out.append(item)
                return out
        except Exception:
            pass
        return [d for d in self._fallback_events if not user_id or d.get("user_id") == user_id][:limit]

    async def get_provider_usage_summary(self, user_id: str) -> dict[str, dict[str, Any]]:
        logs = await self.get_usage_logs(user_id, limit=500)
        summary: dict[str, dict[str, Any]] = {}
        for row in logs:
            key = str(row.get("provider_config_id") or row.get("provider") or "")
            if not key:
                continue
            bucket = summary.setdefault(
                key,
                {
                    "requests": 0,
                    "successful": 0,
                    "failed": 0,
                    "rate_limited": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_latency_ms": 0,
                    "estimated_cost_usd": 0.0,
                    "has_cost_data": False,
                },
            )
            bucket["requests"] += 1
            status = row.get("request_status")
            if status == "success":
                bucket["successful"] += 1
            elif status == "rate_limited":
                bucket["rate_limited"] += 1
            else:
                bucket["failed"] += 1
            bucket["input_tokens"] += int(row.get("input_tokens") or 0)
            bucket["output_tokens"] += int(row.get("output_tokens") or 0)
            bucket["total_latency_ms"] += int(row.get("latency_ms") or 0)
            if row.get("estimated_cost_usd") is not None:
                bucket["estimated_cost_usd"] = round(
                    bucket["estimated_cost_usd"] + float(row["estimated_cost_usd"]), 6
                )
                bucket["has_cost_data"] = True

        for bucket in summary.values():
            reqs = bucket["requests"]
            bucket["avg_latency_ms"] = round(bucket["total_latency_ms"] / reqs, 1) if reqs else 0.0
            if not bucket["has_cost_data"]:
                bucket["estimated_cost_usd"] = None
        return summary


usage_tracker = UsageTracker()
