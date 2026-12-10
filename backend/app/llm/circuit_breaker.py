from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.llm.schemas import CircuitState


@dataclass
class BreakerEntry:
    state: CircuitState = "CLOSED"
    failure_count: int = 0
    opened_at: datetime | None = None
    cooldown_until: datetime | None = None
    half_open_in_flight: bool = False


class CircuitBreakerManager:
    """Thread/async-safe circuit breaker per provider and per provider:model route."""

    def __init__(self, failure_threshold: int = 2) -> None:
        self.failure_threshold = failure_threshold
        self._entries: dict[str, BreakerEntry] = {}
        self._lock = asyncio.Lock()

    def _entry(self, key: str) -> BreakerEntry:
        if key not in self._entries:
            self._entries[key] = BreakerEntry()
        return self._entries[key]

    async def allow_request(self, key: str) -> tuple[bool, CircuitState]:
        async with self._lock:
            entry = self._entry(key)
            now = datetime.now(UTC)
            if entry.state == "CLOSED":
                return True, "CLOSED"

            if entry.state == "OPEN":
                if entry.cooldown_until and now >= entry.cooldown_until:
                    entry.state = "HALF_OPEN"
                    entry.half_open_in_flight = True
                    return True, "HALF_OPEN"
                return False, "OPEN"

            # HALF_OPEN: allow only one recovery probe at a time
            if not entry.half_open_in_flight:
                entry.half_open_in_flight = True
                return True, "HALF_OPEN"
            return False, "HALF_OPEN"

    async def record_success(self, key: str) -> CircuitState:
        async with self._lock:
            entry = self._entry(key)
            prev = entry.state
            entry.state = "CLOSED"
            entry.failure_count = 0
            entry.opened_at = None
            entry.cooldown_until = None
            entry.half_open_in_flight = False
            return prev

    async def record_failure(self, key: str, cooldown_seconds: int = 60, immediate_open: bool = False) -> CircuitState:
        async with self._lock:
            entry = self._entry(key)
            now = datetime.now(UTC)
            entry.failure_count += 1
            entry.half_open_in_flight = False

            if immediate_open or entry.state == "HALF_OPEN" or entry.failure_count >= self.failure_threshold:
                entry.state = "OPEN"
                entry.opened_at = now
                entry.cooldown_until = now + timedelta(seconds=max(5, cooldown_seconds))
            return entry.state

    def get_snapshot(self, key: str) -> BreakerEntry:
        entry = self._entry(key)
        now = datetime.now(UTC)
        if entry.state == "OPEN" and entry.cooldown_until and now >= entry.cooldown_until:
            entry.state = "HALF_OPEN"
        return entry

    def reset_all(self) -> None:
        self._entries.clear()


circuit_breakers = CircuitBreakerManager()
