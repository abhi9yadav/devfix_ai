from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.llm.schemas import (
    AgentModelOverride,
    CredentialSource,
    FallbackStrategy,
    ProviderName,
    RoutingMode,
    RoutingPolicy,
)


class LLMPreferencesDocument(BaseModel):
    user_id: str
    routing_mode: RoutingMode = "auto"
    routing_policy: RoutingPolicy = "built_in_auto"
    credential_source: CredentialSource = "built_in"
    selected_provider_config_id: str = ""
    selected_model_id: str = ""
    fallback_provider_ids: list[str] = Field(default_factory=list)
    preferred_provider: ProviderName = "groq"
    preferred_model: str = ""
    auto_fallback: bool = True
    fallback_strategy: FallbackStrategy = "same_provider_first"
    free_only: bool = True
    allow_paid_models: bool = False
    provider_priority: list[ProviderName] = Field(default_factory=lambda: ["groq", "openrouter"])
    allowed_providers: list[ProviderName] = Field(default_factory=lambda: ["groq", "openrouter"])
    external_ai_disclosure_accepted: bool = True
    agent_model_overrides: dict[str, AgentModelOverride] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class LLMPreferencesUpdate(BaseModel):
    routing_mode: RoutingMode | None = None
    routing_policy: RoutingPolicy | None = None
    credential_source: CredentialSource | None = None
    selected_provider_config_id: str | None = Field(default=None, max_length=120)
    selected_model_id: str | None = Field(default=None, max_length=200)
    fallback_provider_ids: list[str] | None = None
    preferred_provider: ProviderName | None = None
    preferred_model: str | None = Field(default=None, max_length=200)
    auto_fallback: bool | None = None
    fallback_strategy: FallbackStrategy | None = None
    free_only: bool | None = None
    allow_paid_models: bool | None = None
    provider_priority: list[ProviderName] | None = None
    allowed_providers: list[ProviderName] | None = None
    external_ai_disclosure_accepted: bool | None = None
    agent_model_overrides: dict[str, AgentModelOverride] | None = None


class ProviderTestRequest(BaseModel):
    provider: Literal["groq", "openrouter"]
