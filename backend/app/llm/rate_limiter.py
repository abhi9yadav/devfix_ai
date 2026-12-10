from __future__ import annotations

import asyncio
import random
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import get_settings
from app.core.database import get_db
from app.llm.circuit_breaker import circuit_breakers
from app.llm.schemas import ModelHealthSnapshot, ProviderHealthSnapshot, ProviderName


class RateLimitAndHealthManager:
    """Tracks per-provider and per-model health, cooldowns, quotas, and concurrency."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._semaphores: dict[str, asyncio.Semaphore] = {}
        self._provider_stats: dict[ProviderName, dict[str, Any]] = {
            "groq": self._empty_provider_stats(),
            "openrouter": self._empty_provider_stats(),
        }
        self._model_stats: dict[str, dict[str, Any]] = {}

    @staticmethod
    def _empty_provider_stats() -> dict[str, Any]:
        return {
            "requests_attempted": 0,
            "successful_requests": 0,
            "failed_requests": 0,
            "rate_limit_failures": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_latency_ms": 0,
            "last_error": None,
            "last_successful_request": None,
            "remaining_quota": None,
            "cooldown_until": None,
            "daily_request_count": 0,
            "daily_date": datetime.now(UTC).date().isoformat(),
        }

    @staticmethod
    def _empty_model_stats() -> dict[str, Any]:
        return {
            "requests_attempted": 0,
            "successful_requests": 0,
            "failed_requests": 0,
            "rate_limit_failures": 0,
            "total_latency_ms": 0,
            "last_error": None,
            "last_successful_request": None,
            "remaining_quota": None,
            "cooldown_until": None,
        }

    def get_semaphore(self, provider: ProviderName) -> asyncio.Semaphore:
        limit = get_settings().llm_max_concurrent_requests
        if provider not in self._semaphores:
            self._semaphores[provider] = asyncio.Semaphore(limit)
        return self._semaphores[provider]

    @staticmethod
    def route_key(provider: str, model_id: str) -> str:
        return f"{provider}:{model_id}"

    @staticmethod
    def compute_backoff_with_jitter(attempt: int, base_seconds: float = 0.5, cap_seconds: float = 6.0) -> float:
        exp = min(cap_seconds, base_seconds * (2 ** max(0, attempt)))
        return round(random.uniform(exp * 0.5, exp), 3)

    async def can_use_route(self, provider: ProviderName, model_id: str) -> tuple[bool, str]:
        prov_ok, prov_state = await circuit_breakers.allow_request(f"provider:{provider}")
        if not prov_ok:
            return False, f"Provider {provider} circuit {prov_state}"

        rkey = self.route_key(provider, model_id)
        mod_ok, mod_state = await circuit_breakers.allow_request(rkey)
        if not mod_ok:
            return False, f"Model {model_id} circuit {mod_state}"

        async with self._lock:
            now = datetime.now(UTC)
            p_cd = self._provider_stats.setdefault(provider, self._empty_provider_stats()).get("cooldown_until")
            if p_cd and now < p_cd:
                return False, f"Provider {provider} in cooldown until {p_cd.isoformat()}"
            m_cd = self._model_stats.get(rkey, {}).get("cooldown_until")
            if m_cd and now < m_cd:
                return False, f"Model {model_id} in cooldown until {m_cd.isoformat()}"
        return True, "eligible"

    async def record_attempt(self, provider: ProviderName, model_id: str) -> None:
        rkey = self.route_key(provider, model_id)
        async with self._lock:
            p = self._provider_stats.setdefault(provider, self._empty_provider_stats())
            today = datetime.now(UTC).date().isoformat()
            if p["daily_date"] != today:
                p["daily_date"] = today
                p["daily_request_count"] = 0
            p["requests_attempted"] += 1
            p["daily_request_count"] += 1

            m = self._model_stats.setdefault(rkey, self._empty_model_stats())
            m["requests_attempted"] += 1

    async def record_success(
        self,
        provider: ProviderName,
        model_id: str,
        *,
        input_tokens: int,
        output_tokens: int,
        latency_ms: int,
        quota_headers: dict[str, Any] | None = None,
    ) -> bool:
        """Record success and return True if circuit recovered from OPEN/HALF_OPEN."""
        rkey = self.route_key(provider, model_id)
        prev_p = await circuit_breakers.record_success(f"provider:{provider}")
        await circuit_breakers.record_success(rkey)
        now = datetime.now(UTC)

        async with self._lock:
            p = self._provider_stats.setdefault(provider, self._empty_provider_stats())
            p["successful_requests"] += 1
            p["input_tokens"] += input_tokens
            p["output_tokens"] += output_tokens
            p["total_latency_ms"] += latency_ms
            p["last_successful_request"] = now
            p["cooldown_until"] = None
            if quota_headers:
                p["remaining_quota"] = quota_headers

            m = self._model_stats.setdefault(rkey, self._empty_model_stats())
            m["successful_requests"] += 1
            m["total_latency_ms"] += latency_ms
            m["last_successful_request"] = now
            m["cooldown_until"] = None
            if quota_headers:
                m["remaining_quota"] = quota_headers

        await self._persist_shared_health(provider, model_id)
        return prev_p in ("OPEN", "HALF_OPEN")

    async def record_failure(
        self,
        provider: ProviderName,
        model_id: str,
        *,
        error_message: str,
        is_rate_limit: bool = False,
        scope: str = "model",
        cooldown_seconds: int = 60,
        open_circuit: bool = False,
    ) -> None:
        rkey = self.route_key(provider, model_id)
        now = datetime.now(UTC)
        cd_until = now + timedelta(seconds=cooldown_seconds) if (is_rate_limit or open_circuit) else None

        if scope in ("provider", "account") and (is_rate_limit or open_circuit):
            await circuit_breakers.record_failure(
                f"provider:{provider}", cooldown_seconds=cooldown_seconds, immediate_open=True
            )
        elif open_circuit or is_rate_limit:
            await circuit_breakers.record_failure(
                rkey, cooldown_seconds=cooldown_seconds, immediate_open=is_rate_limit or open_circuit
            )

        async with self._lock:
            p = self._provider_stats.setdefault(provider, self._empty_provider_stats())
            p["failed_requests"] += 1
            if is_rate_limit:
                p["rate_limit_failures"] += 1
            p["last_error"] = error_message[:300]
            if scope in ("provider", "account") and cd_until:
                p["cooldown_until"] = cd_until

            m = self._model_stats.setdefault(rkey, self._empty_model_stats())
            m["failed_requests"] += 1
            if is_rate_limit:
                m["rate_limit_failures"] += 1
            m["last_error"] = error_message[:300]
            if cd_until:
                m["cooldown_until"] = cd_until

        await self._persist_shared_health(provider, model_id)

    async def update_provider_quota(self, provider: ProviderName, quota_info: dict[str, Any] | None) -> None:
        if not quota_info:
            return
        async with self._lock:
            self._provider_stats.setdefault(provider, self._empty_provider_stats())["remaining_quota"] = quota_info

    def get_model_avg_latency(self, provider: ProviderName, model_id: str) -> float:
        m = self._model_stats.get(self.route_key(provider, model_id))
        if not m or m["successful_requests"] == 0:
            return 0.0
        return round(m["total_latency_ms"] / m["successful_requests"], 1)

    def get_model_recent_failures(self, provider: ProviderName, model_id: str) -> int:
        m = self._model_stats.get(self.route_key(provider, model_id))
        return int(m["failed_requests"]) if m else 0

    def get_provider_snapshots(self) -> list[ProviderHealthSnapshot]:
        settings = get_settings()
        configured_map: dict[ProviderName, bool] = {
            "groq": bool(settings.resolved_groq_api_key),
            "openrouter": bool(settings.resolved_openrouter_api_key),
        }
        out: list[ProviderHealthSnapshot] = []
        for prov in ("groq", "openrouter"):
            p = self._provider_stats[prov]
            b = circuit_breakers.get_snapshot(f"provider:{prov}")
            succ = p["successful_requests"]
            avg_lat = round(p["total_latency_ms"] / succ, 1) if succ else 0.0
            out.append(
                ProviderHealthSnapshot(
                    provider=prov,
                    configured=configured_map[prov],
                    circuit_state=b.state,
                    requests_attempted=p["requests_attempted"],
                    successful_requests=succ,
                    failed_requests=p["failed_requests"],
                    rate_limit_failures=p["rate_limit_failures"],
                    input_tokens=p["input_tokens"],
                    output_tokens=p["output_tokens"],
                    avg_latency_ms=avg_lat,
                    last_error=p["last_error"],
                    last_successful_request=p["last_successful_request"],
                    remaining_quota=p["remaining_quota"],
                    cooldown_until=p["cooldown_until"] or b.cooldown_until,
                    daily_request_count=p["daily_request_count"],
                )
            )
        return out

    def get_model_snapshots(self) -> list[ModelHealthSnapshot]:
        out: list[ModelHealthSnapshot] = []
        for rkey, m in self._model_stats.items():
            prov_str, model_id = rkey.rsplit(":", 1)
            b = circuit_breakers.get_snapshot(rkey)
            succ = m["successful_requests"]
            avg_lat = round(m["total_latency_ms"] / succ, 1) if succ else 0.0
            out.append(
                ModelHealthSnapshot(
                    provider=prov_str,
                    model_id=model_id,
                    circuit_state=b.state,
                    requests_attempted=m["requests_attempted"],
                    successful_requests=succ,
                    failed_requests=m["failed_requests"],
                    rate_limit_failures=m["rate_limit_failures"],
                    avg_latency_ms=avg_lat,
                    last_error=m["last_error"],
                    last_successful_request=m["last_successful_request"],
                    cooldown_until=m["cooldown_until"] or b.cooldown_until,
                    remaining_quota=m["remaining_quota"],
                )
            )
        return out

    async def _persist_shared_health(self, provider: ProviderName, model_id: str) -> None:
        """Persist shared provider/model health in MongoDB atomically when DB is active."""
        try:
            db = get_db()
            p = self._provider_stats.setdefault(provider, self._empty_provider_stats())
            rkey = self.route_key(provider, model_id)
            m = self._model_stats.get(rkey, {})
            await db.provider_health.update_one(
                {"_id": f"provider:{provider}"},
                {
                    "$set": {
                        "provider": provider,
                        "requests_attempted": p["requests_attempted"],
                        "successful_requests": p["successful_requests"],
                        "failed_requests": p["failed_requests"],
                        "rate_limit_failures": p["rate_limit_failures"],
                        "last_error": p["last_error"],
                        "cooldown_until": p["cooldown_until"],
                        "updated_at": datetime.now(UTC),
                    }
                },
                upsert=True,
            )
            await db.provider_health.update_one(
                {"_id": rkey},
                {
                    "$set": {
                        "provider": provider,
                        "model_id": model_id,
                        "requests_attempted": m.get("requests_attempted", 0),
                        "failed_requests": m.get("failed_requests", 0),
                        "cooldown_until": m.get("cooldown_until"),
                        "updated_at": datetime.now(UTC),
                    }
                },
                upsert=True,
            )
        except Exception:
            pass


rate_limit_manager = RateLimitAndHealthManager()
