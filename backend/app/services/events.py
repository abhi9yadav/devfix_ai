from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any


class SessionEventBus:
    """In-memory pub/sub for real-time Server-Sent Events per agent session."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)
        self._cancelled: set[str] = set()

    def mark_cancelled(self, session_id: str) -> None:
        self._cancelled.add(session_id)

    def is_cancelled(self, session_id: str) -> bool:
        return session_id in self._cancelled

    def clear_cancelled(self, session_id: str) -> None:
        self._cancelled.discard(session_id)

    async def publish(self, session_id: str, event_type: str, data: dict[str, Any]) -> None:
        payload = {"event": event_type, "data": data}
        for queue in list(self._subscribers.get(session_id, set())):
            await queue.put(payload)

    async def subscribe(self, session_id: str) -> AsyncIterator[str]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers[session_id].add(queue)
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: {msg['event']}\ndata: {json.dumps(msg['data'], default=str)}\n\n"
                    if msg["event"] in ("session_completed", "error") and msg["data"].get("terminal"):
                        break
                except TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            self._subscribers[session_id].discard(queue)
            if not self._subscribers[session_id]:
                self._subscribers.pop(session_id, None)


event_bus = SessionEventBus()
