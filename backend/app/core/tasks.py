from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any

logger = logging.getLogger(__name__)

_background_tasks: set[asyncio.Task[Any]] = set()


def spawn_background_task(coro: Coroutine[Any, Any, Any], *, name: str | None = None) -> asyncio.Task[Any]:
    """Schedule a background coroutine while holding a strong reference until completion."""
    task = asyncio.create_task(coro, name=name)
    _background_tasks.add(task)

    def _on_done(completed: asyncio.Task[Any]) -> None:
        _background_tasks.discard(completed)
        if completed.cancelled():
            return
        exc = completed.exception()
        if exc is not None:
            logger.exception("Unhandled error in background task '%s'", completed.get_name(), exc_info=exc)

    task.add_done_callback(_on_done)
    return task
