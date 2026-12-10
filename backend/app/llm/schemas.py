from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

BuiltinProviderName = Literal["groq", "openrouter"]
ProviderName = str
CredentialSource = Literal["built_in", "personal", "hybrid"]
RoutingPolicy = Literal["built_in_auto", "personal_only", "hybrid_auto"]
RoutingMode = Literal["auto", "manual_fallback", "strict_manual"]
FallbackStrategy = Literal["same_provider_first", "cross_provider_first"]
AgentRole = Literal[
    "planner",
    "explorer",
    "detector",
    "fixer",
    "validator",
    "reviewer",
    "github",
]
CircuitState = Literal["CLOSED", "OPEN", "HALF_OPEN"]


class ModelPricing(BaseModel):
    prompt: float | None = None
    completion: float | None = None
    currency: str = "USD"
    unknown: bool = False


class ModelMetadata(BaseModel):
    model_id: str
    display_name: str
    provider: ProviderName
    provider_config_id: str = ""
    provider_display_name: str = ""
    provider_type: str = ""
    credential_source: CredentialSource = "built_in"
    api_protocol: str = "openai_compatible"
    context_window: int = 8192
    max_output_tokens: int = 4096
    supports_tool_calling: bool = False
    supports_structured_output: bool = False
    supports_streaming: bool = True
    coding_suitable: bool = True
    is_free: bool = False
    pricing: ModelPricing = Field(default_factory=ModelPricing)
    availability: Literal["available", "cooldown", "unavailable", "restricted"] = "available"
    cooldown_until: datetime | None = None
    last_updated: datetime = Field(default_factory=lambda: datetime.now(UTC))
    raw_capabilities: dict[str, Any] = Field(default_factory=dict)

    @property
    def unique_key(self) -> str:
        scope = self.provider_config_id or self.provider
        return f"{scope}:{self.model_id}"


class AgentTaskRequirements(BaseModel):
    role: AgentRole
    needs_reasoning: bool = True
    needs_tool_calling: bool = False
    needs_structured_output: bool = False
    min_context_window: int = 8192
    min_output_tokens: int = 1024
    prefer_low_latency: bool = False


class AgentModelOverride(BaseModel):
    provider: ProviderName
    model_id: str
    provider_config_id: str = ""
    credential_source: Literal["built_in", "personal"] = "built_in"


class LLMPreferences(BaseModel):
    user_id: str = ""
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


class LLMRequest(BaseModel):
    messages: list[dict[str, Any]]
    agent_name: AgentRole = "detector"
    tools: list[dict[str, Any]] | None = None
    json_mode: bool = False
    json_schema: dict[str, Any] | None = None
    temperature: float = 0.1
    max_tokens: int = 2500
    stream: bool = False
    estimated_input_tokens: int = 0
    session_id: str = ""
    user_id: str = ""
    is_private_repo: bool = False
    allow_paid_override: bool = False


class FallbackAttempt(BaseModel):
    provider: ProviderName
    provider_config_id: str = ""
    model: str
    reason: str
    error_code: str = ""
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class LLMResponse(BaseModel):
    content: str = ""
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    structured_output: Any = None
    actual_provider: ProviderName
    actual_model: str
    provider_config_id: str = ""
    credential_source: CredentialSource = "built_in"
    token_usage: dict[str, int] = Field(
        default_factory=lambda: {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    )
    estimated_cost_usd: float | None = None
    latency_ms: int = 0
    fallback_count: int = 0
    fallback_history: list[FallbackAttempt] = Field(default_factory=list)
    execution_metadata: dict[str, Any] = Field(default_factory=dict)


class ProviderHealthSnapshot(BaseModel):
    provider: ProviderName
    configured: bool
    circuit_state: CircuitState = "CLOSED"
    requests_attempted: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    rate_limit_failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    avg_latency_ms: float = 0.0
    last_error: str | None = None
    last_successful_request: datetime | None = None
    remaining_quota: dict[str, Any] | None = None
    cooldown_until: datetime | None = None
    daily_request_count: int = 0


class ModelHealthSnapshot(BaseModel):
    provider: ProviderName
    model_id: str
    circuit_state: CircuitState = "CLOSED"
    requests_attempted: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    rate_limit_failures: int = 0
    avg_latency_ms: float = 0.0
    last_error: str | None = None
    last_successful_request: datetime | None = None
    cooldown_until: datetime | None = None
    remaining_quota: dict[str, Any] | None = None
