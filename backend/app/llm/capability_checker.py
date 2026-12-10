from __future__ import annotations

from typing import Any

from app.llm.schemas import AgentTaskRequirements, ModelMetadata, ModelPricing

# Explicit free-plan chat model allowlist for Groq.
# Availability in /models alone does not guarantee free-tier inference or chat suitability.
GROQ_FREE_TIER_CHAT_ALLOWLIST: set[str] = {
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
    "qwen/qwen3-32b",
    "qwen-qwq-32b",
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "llama3-70b-8192",
    "llama3-8b-8192",
    "meta-llama/llama-4-scout-17b-16e-instruct",
    "meta-llama/llama-4-maverick-17b-128e-instruct",
    "deepseek-r1-distill-llama-70b",
    "gemma2-9b-it",
    "mixtral-8x7b-32768",
    "allam-2-7b",
}

NON_CHAT_TOKENS = (
    "whisper",
    "orpheus",
    "guard",
    "safeguard",
    "tts",
    "embed",
    "moderation",
    "vision-preview",
)

# Documented capability hints (supplemented by runtime capability cache)
TOOL_CALLING_KNOWN_SUPPORTED = (
    "gpt-oss",
    "qwen3",
    "qwen2.5",
    "llama-3.3",
    "llama-3.1",
    "llama-4",
    "mistral",
    "codestral",
    "gemini",
    "deepseek-chat",
    "claude",
    "gpt-4",
    "gpt-4o",
    "o3",
    "o4",
)

STRUCTURED_OUTPUT_KNOWN_SUPPORTED = (
    "gpt-oss",
    "qwen3",
    "qwen2.5",
    "llama-3.3",
    "llama-3.1",
    "llama-4",
    "gemini",
    "mistral",
    "codestral",
    "deepseek-chat",
    "claude",
    "gpt-4",
    "gpt-4o",
    "o3",
    "o4",
)

CODING_SUITABLE_HINTS = (
    "coder",
    "codestral",
    "claude",
    "gpt-4",
    "gpt-oss",
    "o3",
    "o4",
    "deepseek",
    "gemini",
    "qwen",
    "llama-3.3",
    "llama-4",
    "mistral",
)


class CapabilityChecker:
    """Evaluates model capabilities, free-tier eligibility, and runtime capability caches."""

    def __init__(self) -> None:
        # Runtime cache of confirmed unsupported capabilities: {(provider, model_id): set[capability]}
        self._unsupported_cache: dict[tuple[str, str], set[str]] = {}

    def mark_unsupported(self, provider: str, model_id: str, capability: str) -> None:
        key = (provider, model_id)
        self._unsupported_cache.setdefault(key, set()).add(capability)

    def is_runtime_unsupported(self, provider: str, model_id: str, capability: str) -> bool:
        return capability in self._unsupported_cache.get((provider, model_id), set())

    def is_chat_model(self, model_id: str) -> bool:
        lower = model_id.lower()
        return not any(tok in lower for tok in NON_CHAT_TOKENS)

    def is_groq_free_eligible(self, model_id: str) -> bool:
        if not self.is_chat_model(model_id):
            return False
        if model_id in GROQ_FREE_TIER_CHAT_ALLOWLIST:
            return True
        # Allow minor version tags of allowlisted families
        return any(model_id.startswith(base) for base in GROQ_FREE_TIER_CHAT_ALLOWLIST)

    def parse_openrouter_pricing(self, raw_model: dict[str, Any]) -> tuple[ModelPricing, bool]:
        pricing_raw = raw_model.get("pricing")
        if not isinstance(pricing_raw, dict):
            return ModelPricing(unknown=True), False

        prompt_raw = pricing_raw.get("prompt")
        comp_raw = pricing_raw.get("completion")
        if prompt_raw is None or comp_raw is None:
            return ModelPricing(unknown=True), False

        try:
            prompt_cost = float(prompt_raw)
            comp_cost = float(comp_raw)
        except (TypeError, ValueError):
            return ModelPricing(unknown=True), False

        model_id = str(raw_model.get("id", ""))
        zero_cost = prompt_cost == 0.0 and comp_cost == 0.0
        # Require explicit zero-cost pricing; unknown pricing is treated as ineligible.
        is_free = zero_cost and (":free" in model_id or zero_cost)
        return ModelPricing(prompt=prompt_cost, completion=comp_cost, unknown=False), is_free

    def normalize_groq_model(self, raw_model: dict[str, Any]) -> ModelMetadata | None:
        model_id = str(raw_model.get("id", "")).strip()
        if not model_id or not self.is_chat_model(model_id):
            return None

        ctx_window = int(raw_model.get("context_window") or 131072)
        max_out = int(raw_model.get("max_completion_tokens") or min(ctx_window // 2, 16384))
        lower = model_id.lower()

        supports_tools = any(tok in lower for tok in TOOL_CALLING_KNOWN_SUPPORTED)
        supports_struct = any(tok in lower for tok in STRUCTURED_OUTPUT_KNOWN_SUPPORTED)

        if self.is_runtime_unsupported("groq", model_id, "tool_calling"):
            supports_tools = False
        if self.is_runtime_unsupported("groq", model_id, "structured_output"):
            supports_struct = False

        is_free = self.is_groq_free_eligible(model_id)
        return ModelMetadata(
            model_id=model_id,
            display_name=model_id,
            provider="groq",
            context_window=ctx_window,
            max_output_tokens=max_out,
            supports_tool_calling=supports_tools,
            supports_structured_output=supports_struct,
            supports_streaming=True,
            is_free=is_free,
            pricing=ModelPricing(prompt=0.0, completion=0.0, unknown=not is_free),
            availability="available" if raw_model.get("active", True) else "unavailable",
            raw_capabilities={"owned_by": raw_model.get("owned_by", "groq")},
        )

    def normalize_openrouter_model(self, raw_model: dict[str, Any]) -> ModelMetadata | None:
        model_id = str(raw_model.get("id", "")).strip()
        if not model_id or not self.is_chat_model(model_id):
            return None

        pricing, is_free = self.parse_openrouter_pricing(raw_model)
        ctx_window = int(raw_model.get("context_length") or 8192)
        top_provider = raw_model.get("top_provider") or {}
        max_out = int(top_provider.get("max_completion_tokens") or min(ctx_window // 2, 8192))

        supported_params = [str(p).lower() for p in (raw_model.get("supported_parameters") or [])]
        lower = model_id.lower()

        if supported_params:
            supports_tools = "tools" in supported_params or "tool_choice" in supported_params
            supports_struct = (
                "response_format" in supported_params or "structured_outputs" in supported_params
            )
        else:
            supports_tools = any(tok in lower for tok in TOOL_CALLING_KNOWN_SUPPORTED)
            supports_struct = any(tok in lower for tok in STRUCTURED_OUTPUT_KNOWN_SUPPORTED)

        if self.is_runtime_unsupported("openrouter", model_id, "tool_calling"):
            supports_tools = False
        if self.is_runtime_unsupported("openrouter", model_id, "structured_output"):
            supports_struct = False

        return ModelMetadata(
            model_id=model_id,
            display_name=str(raw_model.get("name") or model_id),
            provider="openrouter",
            context_window=ctx_window,
            max_output_tokens=max_out,
            supports_tool_calling=supports_tools,
            supports_structured_output=supports_struct,
            supports_streaming=True,
            is_free=is_free,
            pricing=pricing,
            availability="available",
            raw_capabilities={"supported_parameters": supported_params},
        )

    def normalize_custom_model(
        self,
        raw_model: dict[str, Any] | str,
        *,
        provider_type: str,
        provider_config_id: str,
        provider_display_name: str,
        api_protocol: str,
        is_free: bool = False,
        explicit_capabilities: dict[str, Any] | None = None,
    ) -> ModelMetadata | None:
        if isinstance(raw_model, str):
            model_id = raw_model.strip()
            raw_dict: dict[str, Any] = {"id": model_id}
        else:
            raw_dict = raw_model
            model_id = str(
                raw_dict.get("model_id") or raw_dict.get("id") or raw_dict.get("name") or ""
            ).strip()
        if not model_id or not self.is_chat_model(model_id):
            return None

        lower = model_id.lower()
        # Reject audio/image-only/moderation models returned by OpenAI-style /models
        if any(
            bad in lower
            for bad in (
                "dall-e",
                "gpt-image",
                "sora",
                "realtime",
                "transcribe",
                "babbage",
                "davinci",
                "embedding",
            )
        ):
            return None

        pricing = ModelPricing(unknown=True)
        discovered_free = is_free
        if provider_type == "openrouter" and isinstance(raw_dict.get("pricing"), dict):
            pricing, or_free = self.parse_openrouter_pricing(raw_dict)
            discovered_free = is_free or or_free
        elif provider_type == "groq":
            discovered_free = is_free or self.is_groq_free_eligible(model_id)
            if discovered_free:
                pricing = ModelPricing(prompt=0.0, completion=0.0, unknown=False)

        ctx_window = int(
            raw_dict.get("context_window")
            or raw_dict.get("context_length")
            or raw_dict.get("input_token_limit")
            or (200000 if provider_type == "anthropic" else 128000 if provider_type in ("openai", "gemini") else 32768)
        )
        max_out = int(
            raw_dict.get("max_output_tokens")
            or raw_dict.get("max_completion_tokens")
            or raw_dict.get("output_token_limit")
            or min(ctx_window // 2, 8192)
        )

        caps = explicit_capabilities or {}
        supported_params = [str(p).lower() for p in (raw_dict.get("supported_parameters") or [])]
        if "supports_tool_calling" in raw_dict:
            supports_tools = bool(raw_dict["supports_tool_calling"])
        elif "tool_calling" in caps:
            supports_tools = bool(caps["tool_calling"])
        elif supported_params:
            supports_tools = "tools" in supported_params or "tool_choice" in supported_params
        else:
            supports_tools = any(tok in lower for tok in TOOL_CALLING_KNOWN_SUPPORTED)

        if "supports_structured_output" in raw_dict:
            supports_struct = bool(raw_dict["supports_structured_output"])
        elif "structured_output" in caps:
            supports_struct = bool(caps["structured_output"])
        elif supported_params:
            supports_struct = "response_format" in supported_params or "structured_outputs" in supported_params
        else:
            supports_struct = any(tok in lower for tok in STRUCTURED_OUTPUT_KNOWN_SUPPORTED)

        scope_key = provider_config_id or provider_type
        if self.is_runtime_unsupported(scope_key, model_id, "tool_calling"):
            supports_tools = False
        if self.is_runtime_unsupported(scope_key, model_id, "structured_output"):
            supports_struct = False

        coding_suitable = bool(
            raw_dict.get(
                "coding_suitable",
                any(tok in lower for tok in CODING_SUITABLE_HINTS),
            )
        )

        return ModelMetadata(
            model_id=model_id,
            display_name=str(raw_dict.get("display_name") or raw_dict.get("name") or model_id),
            provider=provider_type,
            provider_config_id=provider_config_id,
            provider_display_name=provider_display_name,
            provider_type=provider_type,
            credential_source="personal",
            api_protocol=api_protocol,
            context_window=ctx_window,
            max_output_tokens=max_out,
            supports_tool_calling=supports_tools,
            supports_structured_output=supports_struct,
            supports_streaming=bool(raw_dict.get("supports_streaming", True)),
            coding_suitable=coding_suitable,
            is_free=discovered_free,
            pricing=pricing,
            availability="available",
            raw_capabilities={"owned_by": raw_dict.get("owned_by", provider_type)},
        )

    def is_compatible(
        self,
        model: ModelMetadata,
        req: AgentTaskRequirements,
        *,
        free_only: bool = True,
        estimated_tokens: int = 0,
    ) -> tuple[bool, str]:
        if model.availability in ("unavailable", "restricted"):
            return False, f"Model availability is {model.availability}"
        if free_only and not model.is_free:
            return False, "Blocked by FREE_ONLY_MODE (paid or unknown pricing)"
        scope_key = model.provider_config_id or model.provider
        if req.needs_tool_calling and (
            not model.supports_tool_calling
            or self.is_runtime_unsupported(scope_key, model.model_id, "tool_calling")
            or self.is_runtime_unsupported(model.provider, model.model_id, "tool_calling")
        ):
            return False, "Model does not support tool calling"
        if req.needs_structured_output and (
            not model.supports_structured_output
            or self.is_runtime_unsupported(scope_key, model.model_id, "structured_output")
            or self.is_runtime_unsupported(model.provider, model.model_id, "structured_output")
        ):
            return False, "Model does not support structured output"
        required_ctx = max(req.min_context_window, estimated_tokens + req.min_output_tokens)
        if model.context_window < required_ctx:
            return False, f"Context window {model.context_window} < required {required_ctx}"
        return True, "compatible"


capability_checker = CapabilityChecker()
