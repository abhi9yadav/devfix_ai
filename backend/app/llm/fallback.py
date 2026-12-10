from __future__ import annotations

from app.llm.capability_checker import capability_checker
from app.llm.rate_limiter import rate_limit_manager
from app.llm.schemas import (
    AgentTaskRequirements,
    LLMPreferences,
    ModelMetadata,
    ProviderName,
)


def score_model(
    model: ModelMetadata,
    req: AgentTaskRequirements,
    preferred_default_id: str = "",
) -> tuple[int, float, int]:
    """Higher score is better; returns tuple for deterministic sorting."""
    score = 0
    if model.model_id == preferred_default_id:
        score += 50
    if model.is_free:
        score += 20
    if req.needs_tool_calling and model.supports_tool_calling:
        score += 15
    if req.needs_structured_output and model.supports_structured_output:
        score += 15
    # Prefer balanced flagship models for reasoning roles
    if req.needs_reasoning and any(k in model.model_id.lower() for k in ("120b", "70b", "32b", "27b", "scout", "maverick", "r1")):
        score += 20
    if req.prefer_low_latency and any(k in model.model_id.lower() for k in ("20b", "8b", "instant", "flash", "mini")):
        score += 15

    failures = rate_limit_manager.get_model_recent_failures(model.provider, model.model_id)
    avg_lat = rate_limit_manager.get_model_avg_latency(model.provider, model.model_id)
    score -= failures * 10
    # Secondary sort by context_window (desc), negative avg latency (desc)
    return (score, float(model.context_window), -int(avg_lat))


class FallbackPlanner:
    """Builds ordered candidate model chains honoring routing mode, strategy, privacy, and free-only policy."""

    def build_candidates(
        self,
        *,
        catalog: dict[ProviderName, list[ModelMetadata]],
        prefs: LLMPreferences,
        req: AgentTaskRequirements,
        estimated_tokens: int = 0,
        groq_default: str = "",
        openrouter_default: str = "",
    ) -> list[ModelMetadata]:
        free_only = prefs.free_only and not prefs.allow_paid_models
        allowed_providers = [p for p in prefs.provider_priority if p in prefs.allowed_providers]
        for p in prefs.allowed_providers:
            if p not in allowed_providers:
                allowed_providers.append(p)

        # Agent-level override (if valid under privacy & free-only rules)
        override = prefs.agent_model_overrides.get(req.role)
        primary_prov: ProviderName = override.provider if override else prefs.preferred_provider
        primary_model_id: str = override.model_id if override else prefs.preferred_model

        def _eligible_for_provider(prov: ProviderName) -> list[ModelMetadata]:
            if prov not in prefs.allowed_providers:
                return []
            default_id = groq_default if prov == "groq" else openrouter_default
            items = []
            for m in catalog.get(prov, []):
                ok, _ = capability_checker.is_compatible(
                    m, req, free_only=free_only, estimated_tokens=estimated_tokens
                )
                if ok:
                    items.append(m)
            items.sort(key=lambda m: score_model(m, req, default_id), reverse=True)
            return items

        # 1. Strict manual mode: NEVER switch models silently
        if prefs.routing_mode == "strict_manual" or (
            prefs.routing_mode == "manual_fallback" and not prefs.auto_fallback
        ):
            target_id = primary_model_id or (
                groq_default if primary_prov == "groq" else openrouter_default
            )
            for m in catalog.get(primary_prov, []):
                if m.model_id == target_id:
                    return [m]
            return []

        # 2. Manual mode with fallback: try selected model first, then fallback strategy
        ordered: list[ModelMetadata] = []
        seen: set[tuple[str, str]] = set()

        def _add(m: ModelMetadata) -> None:
            key = (m.provider, m.model_id)
            if key not in seen:
                seen.add(key)
                ordered.append(m)

        if prefs.routing_mode == "manual_fallback" and primary_model_id:
            for m in catalog.get(primary_prov, []):
                if m.model_id == primary_model_id:
                    ok, _ = capability_checker.is_compatible(
                        m, req, free_only=free_only, estimated_tokens=estimated_tokens
                    )
                    if ok:
                        _add(m)
                    break

        provider_lists: dict[ProviderName, list[ModelMetadata]] = {
            p: _eligible_for_provider(p) for p in allowed_providers
        }

        if prefs.fallback_strategy == "cross_provider_first":
            # Interleave top model from each provider in priority order, then remaining models
            max_len = max((len(v) for v in provider_lists.values()), default=0)
            for idx in range(max_len):
                for p in allowed_providers:
                    plist = provider_lists.get(p, [])
                    if idx < len(plist):
                        _add(plist[idx])
        else:
            # same_provider_first: exhaust primary/priority provider models first, then next provider
            prov_order = list(allowed_providers)
            if primary_prov in prov_order and prefs.routing_mode == "manual_fallback":
                prov_order.remove(primary_prov)
                prov_order.insert(0, primary_prov)
            for p in prov_order:
                for m in provider_lists.get(p, []):
                    _add(m)

        return ordered


fallback_planner = FallbackPlanner()
