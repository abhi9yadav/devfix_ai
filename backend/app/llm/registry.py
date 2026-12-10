from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from app.core.config import get_settings
from app.llm.schemas import (
    AgentRole,
    AgentTaskRequirements,
    ModelMetadata,
    ProviderName,
)

# Logical requirements per LangGraph agent — decoupled from provider model IDs.
AGENT_TASK_REQUIREMENTS: dict[AgentRole, AgentTaskRequirements] = {
    "planner": AgentTaskRequirements(
        role="planner",
        needs_reasoning=True,
        needs_tool_calling=False,
        needs_structured_output=True,
        min_context_window=8192,
        min_output_tokens=1024,
        prefer_low_latency=True,
    ),
    "explorer": AgentTaskRequirements(
        role="explorer",
        needs_reasoning=False,
        needs_tool_calling=True,
        needs_structured_output=False,
        min_context_window=16384,
        min_output_tokens=1024,
        prefer_low_latency=True,
    ),
    "detector": AgentTaskRequirements(
        role="detector",
        needs_reasoning=True,
        needs_tool_calling=False,
        needs_structured_output=True,
        min_context_window=16384,
        min_output_tokens=2048,
        prefer_low_latency=False,
    ),
    "fixer": AgentTaskRequirements(
        role="fixer",
        needs_reasoning=True,
        needs_tool_calling=False,
        needs_structured_output=True,
        min_context_window=16384,
        min_output_tokens=3072,
        prefer_low_latency=False,
    ),
    "validator": AgentTaskRequirements(
        role="validator",
        needs_reasoning=False,
        needs_tool_calling=True,
        needs_structured_output=True,
        min_context_window=8192,
        min_output_tokens=1024,
        prefer_low_latency=True,
    ),
    "reviewer": AgentTaskRequirements(
        role="reviewer",
        needs_reasoning=True,
        needs_tool_calling=False,
        needs_structured_output=True,
        min_context_window=16384,
        min_output_tokens=1024,
        prefer_low_latency=False,
    ),
    "github": AgentTaskRequirements(
        role="github",
        needs_reasoning=False,
        needs_tool_calling=True,
        needs_structured_output=True,
        min_context_window=8192,
        min_output_tokens=1024,
        prefer_low_latency=True,
    ),
}


class ModelRegistry:
    """In-memory 30-minute cached catalog of dynamically discovered models."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._models_by_provider: dict[ProviderName, list[ModelMetadata]] = {
            "groq": [],
            "openrouter": [],
        }
        self._fetched_at: dict[ProviderName, datetime | None] = {
            "groq": None,
            "openrouter": None,
        }

    def is_stale(self, provider: ProviderName) -> bool:
        fetched = self._fetched_at.get(provider)
        if fetched is None:
            return True
        ttl = get_settings().llm_model_cache_ttl
        return datetime.now(UTC) >= fetched + timedelta(seconds=ttl)

    async def set_models(self, provider: ProviderName, models: list[ModelMetadata]) -> None:
        async with self._lock:
            self._models_by_provider[provider] = models
            self._fetched_at[provider] = datetime.now(UTC)

    async def mark_model_unavailable(self, provider: ProviderName, model_id: str) -> None:
        async with self._lock:
            for m in self._models_by_provider.get(provider, []):
                if m.model_id == model_id:
                    m.availability = "unavailable"
            # Force re-fetch on next check
            self._fetched_at[provider] = None

    def get_models(self, provider: ProviderName | None = None) -> list[ModelMetadata]:
        if provider:
            return list(self._models_by_provider.get(provider, []))
        return [
            *self._models_by_provider.get("groq", []),
            *self._models_by_provider.get("openrouter", []),
        ]

    def find_model(self, provider: ProviderName, model_id: str) -> ModelMetadata | None:
        for m in self._models_by_provider.get(provider, []):
            if m.model_id == model_id:
                return m
        return None

    def get_cache_status(self) -> dict[str, str | None]:
        return {
            prov: dt.isoformat() if dt else None
            for prov, dt in self._fetched_at.items()
        }

    def clear(self) -> None:
        self._models_by_provider = {"groq": [], "openrouter": []}
        self._fetched_at = {"groq": None, "openrouter": None}


model_registry = ModelRegistry()
