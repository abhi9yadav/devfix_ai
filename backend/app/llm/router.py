from __future__ import annotations

import logging
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import get_settings
from app.llm.capability_checker import capability_checker
from app.llm.exceptions import (
    InvalidAPIKeyError,
    PaidModelBlockedError,
    PrivacyPolicyBlockedError,
    UnsupportedCapabilityError,
)
from app.llm.fallback import fallback_planner
from app.llm.providers.base import BaseLLMProvider
from app.llm.rate_limiter import rate_limit_manager
from app.llm.registry import AGENT_TASK_REQUIREMENTS, model_registry
from app.llm.schemas import (
    AgentTaskRequirements,
    LLMPreferences,
    LLMRequest,
    ModelMetadata,
    ProviderName,
)
from app.services.custom_provider_service import custom_provider_service

logger = logging.getLogger(__name__)


class LLMRouter:
    """Dynamically discovers models, evaluates task requirements, and selects eligible routes."""

    def __init__(self, providers: dict[ProviderName, BaseLLMProvider]) -> None:
        self.providers = providers

    async def ensure_catalog(self, force_refresh: bool = False) -> dict[ProviderName, list[ModelMetadata]]:
        catalog: dict[ProviderName, list[ModelMetadata]] = {"groq": [], "openrouter": []}
        for prov_name, prov in self.providers.items():
            if not prov.is_configured:
                continue
            if force_refresh or model_registry.is_stale(prov_name) or not model_registry.get_models(prov_name):
                try:
                    models = await prov.fetch_models()
                    await model_registry.set_models(prov_name, models)
                    quota = await prov.fetch_account_quota()
                    await rate_limit_manager.update_provider_quota(prov_name, quota)
                except InvalidAPIKeyError as exc:
                    logger.warning("Provider %s API key invalid during catalog fetch: %s", prov_name, exc)
                except Exception as exc:
                    logger.warning("Failed to refresh model catalog for %s: %s", prov_name, exc)
            catalog[prov_name] = model_registry.get_models(prov_name)
        return catalog

    def build_requirements(self, request: LLMRequest) -> AgentTaskRequirements:
        base = AGENT_TASK_REQUIREMENTS.get(request.agent_name, AGENT_TASK_REQUIREMENTS["detector"])
        req = base.model_copy()
        if request.tools:
            req.needs_tool_calling = True
        if request.json_mode or request.json_schema:
            req.needs_structured_output = True
        return req

    def estimate_tokens(self, request: LLMRequest) -> int:
        if request.estimated_input_tokens > 0:
            return request.estimated_input_tokens
        total_chars = sum(len(str(m.get("content") or "")) for m in request.messages)
        if request.tools:
            total_chars += len(str(request.tools))
        return max(256, total_chars // 4)

    async def select_candidates(
        self,
        request: LLMRequest,
        prefs: LLMPreferences,
        *,
        force_refresh: bool = False,
    ) -> list[ModelMetadata]:
        settings = get_settings()
        catalog = await self.ensure_catalog(force_refresh=force_refresh)
        req = self.build_requirements(request)
        est_tokens = self.estimate_tokens(request)

        # Enforce paid-model block explicitly in strict manual mode too
        effective_prefs = prefs.model_copy()
        if request.allow_paid_override and prefs.allow_paid_models:
            effective_prefs.free_only = False

        if effective_prefs.routing_mode == "strict_manual" or (
            effective_prefs.routing_mode == "manual_fallback" and not effective_prefs.auto_fallback
        ):
            prov_name = effective_prefs.preferred_provider
            if prov_name not in effective_prefs.allowed_providers:
                raise PrivacyPolicyBlockedError(
                    f"Provider '{prov_name}' is disallowed by your privacy policy.",
                    provider=prov_name,
                )
            target_id = effective_prefs.preferred_model or (
                settings.groq_default_model if prov_name == "groq" else settings.openrouter_default_model
            )
            found = next((m for m in catalog.get(prov_name, []) if m.model_id == target_id), None)
            if not found:
                # If no exact match in cache, check after refresh once
                if not force_refresh:
                    catalog = await self.ensure_catalog(force_refresh=True)
                    found = next((m for m in catalog.get(prov_name, []) if m.model_id == target_id), None)
            if not found:
                return []
            if effective_prefs.free_only and not found.is_free:
                raise PaidModelBlockedError(
                    f"Model '{found.model_id}' on {prov_name} is not eligible under FREE_ONLY_MODE.",
                    provider=prov_name,
                    model=found.model_id,
                )
            ok, reason = capability_checker.is_compatible(
                found,
                req,
                free_only=effective_prefs.free_only,
                estimated_tokens=est_tokens,
            )
            if not ok:
                cap = "tool_calling" if "tool" in reason.lower() else "structured_output"
                raise UnsupportedCapabilityError(
                    f"Selected model '{found.model_id}' is incompatible: {reason}",
                    provider=prov_name,
                    model=found.model_id,
                    capability=cap,
                )
            can_use, cd_reason = await rate_limit_manager.can_use_route(prov_name, found.model_id)
            if not can_use:
                return []
            return [found]

        raw_candidates = fallback_planner.build_candidates(
            catalog=catalog,
            prefs=effective_prefs,
            req=req,
            estimated_tokens=est_tokens,
            groq_default=settings.groq_default_model or settings.llm_model,
            openrouter_default=settings.openrouter_default_model,
        )

        eligible: list[ModelMetadata] = []
        for cand in raw_candidates:
            prov_client = self.providers.get(cand.provider)
            if not prov_client or not prov_client.is_configured:
                continue
            can_use, _ = await rate_limit_manager.can_use_route(cand.provider, cand.model_id)
            if can_use:
                eligible.append(cand)
        return eligible

    def _model_from_custom_doc(
        self, doc: dict[str, Any], target_model_id: str | None = None
    ) -> list[ModelMetadata]:
        cid = str(doc["_id"])
        out: list[ModelMetadata] = []
        for raw in doc.get("models") or []:
            item = dict(raw)
            item["provider_config_id"] = cid
            item["provider_display_name"] = doc.get("display_name", doc.get("provider_type", ""))
            item["provider_type"] = doc.get("provider_type", "")
            item["credential_source"] = "personal"
            item["api_protocol"] = doc.get("api_protocol", "openai_compatible")
            out.append(ModelMetadata(**item))

        wanted = (target_model_id or doc.get("default_model_id") or "").strip()
        if wanted and not any(m.model_id == wanted for m in out):
            norm = capability_checker.normalize_custom_model(
                wanted,
                provider_type=doc.get("provider_type", "custom_openai"),
                provider_config_id=cid,
                provider_display_name=doc.get("display_name", doc.get("provider_type", "")),
                api_protocol=doc.get("api_protocol", "openai_compatible"),
                is_free=bool(doc.get("is_free", False)),
                explicit_capabilities=doc.get("capabilities") or {},
            )
            if norm:
                out.insert(0, norm)
        if wanted:
            out.sort(key=lambda m: (0 if m.model_id == wanted else 1))
        return out

    async def select_candidates_with_custom(
        self,
        request: LLMRequest,
        prefs: LLMPreferences,
        custom_docs: list[dict[str, Any]],
        db: AsyncIOMotorDatabase | None = None,
        *,
        force_refresh: bool = False,
    ) -> list[ModelMetadata]:
        """Resolve ordered built-in and user BYOK candidates under routing policy, privacy, and limits."""
        req = self.build_requirements(request)
        est_tokens = self.estimate_tokens(request)
        doc_by_id = {
            str(d["_id"]): d
            for d in custom_docs
            if d.get("enabled", True) and str(d.get("user_id", "")) == request.user_id
        }

        async def _filter_personal_doc(
            doc: dict[str, Any],
            target_model_id: str | None,
            *,
            strict: bool,
            for_fallback: bool,
        ) -> list[ModelMetadata]:
            cid = str(doc["_id"])
            if request.is_private_repo and not doc.get("external_consent_accepted", False):
                if strict:
                    raise PrivacyPolicyBlockedError(
                        f"Consent required before sending private repository code to '{doc.get('display_name')}'.",
                        provider=doc.get("provider_type", ""),
                    )
                return []

            if for_fallback:
                if not doc.get("allow_fallback", False):
                    return []
                is_free_doc = bool(doc.get("is_free", False))
                if not is_free_doc and not (
                    doc.get("allow_paid_fallback", False) and prefs.allow_paid_models
                ):
                    return []

            if db is not None:
                within_limits, limit_reason = await custom_provider_service.check_usage_limits(
                    doc, request.user_id, db
                )
                if not within_limits:
                    if strict:
                        raise PaidModelBlockedError(
                            limit_reason,
                            provider=doc.get("provider_type", ""),
                            model=target_model_id or doc.get("default_model_id", ""),
                        )
                    return []

            models = self._model_from_custom_doc(doc, target_model_id)
            if target_model_id:
                models = [m for m in models if m.model_id == target_model_id] or models[:1]

            eligible: list[ModelMetadata] = []
            scope_key = f"custom:{cid}"
            for m in models:
                ok, reason = capability_checker.is_compatible(
                    m, req, free_only=False, estimated_tokens=est_tokens
                )
                if not ok:
                    if strict:
                        cap = "tool_calling" if "tool" in reason.lower() else "structured_output"
                        raise UnsupportedCapabilityError(
                            f"Selected personal model '{m.model_id}' is incompatible: {reason}",
                            provider=m.provider,
                            model=m.model_id,
                            capability=cap,
                        )
                    continue
                can_use, _ = await rate_limit_manager.can_use_route(scope_key, m.model_id)
                if can_use:
                    eligible.append(m)
            return eligible

        # 1. Agent-level override pointing to a personal provider config
        agent_override = prefs.agent_model_overrides.get(request.agent_name)
        if agent_override and agent_override.provider_config_id:
            ov_doc = doc_by_id.get(agent_override.provider_config_id)
            if ov_doc:
                strict_flag = prefs.routing_mode == "strict_manual" or prefs.routing_policy == "personal_only"
                personal_ov = await _filter_personal_doc(
                    ov_doc,
                    agent_override.model_id,
                    strict=strict_flag,
                    for_fallback=False,
                )
                if personal_ov:
                    if strict_flag:
                        return personal_ov[:1]
                    built_ins = await self.select_candidates(request, prefs, force_refresh=force_refresh)
                    return [*personal_ov[:1], *built_ins]

        # 2. Personal Provider Mode: exclusively use selected user config & model
        if prefs.routing_policy == "personal_only" or prefs.credential_source == "personal":
            sel_id = prefs.selected_provider_config_id
            sel_doc = doc_by_id.get(sel_id) if sel_id else None
            if not sel_doc:
                return []
            target_mid = prefs.selected_model_id or sel_doc.get("default_model_id", "")
            strict_personal = prefs.routing_mode == "strict_manual" or not prefs.auto_fallback
            personal_cands = await _filter_personal_doc(
                sel_doc,
                target_mid,
                strict=strict_personal,
                for_fallback=False,
            )
            return personal_cands[:1] if strict_personal else personal_cands

        # 3. Hybrid Automatic Mode: selected personal/built-in + consented fallback personal providers
        if prefs.routing_policy == "hybrid_auto" or prefs.credential_source == "hybrid":
            ordered: list[ModelMetadata] = []
            seen: set[str] = set()

            def _append_unique(items: list[ModelMetadata]) -> None:
                for item in items:
                    k = f"{item.provider_config_id or item.provider}:{item.model_id}"
                    if k not in seen:
                        seen.add(k)
                        ordered.append(item)

            if prefs.selected_provider_config_id and prefs.selected_provider_config_id in doc_by_id:
                sel_doc = doc_by_id[prefs.selected_provider_config_id]
                sel_cands = await _filter_personal_doc(
                    sel_doc,
                    prefs.selected_model_id or sel_doc.get("default_model_id", ""),
                    strict=(prefs.routing_mode == "strict_manual"),
                    for_fallback=False,
                )
                _append_unique(sel_cands[:1])
                if prefs.routing_mode == "strict_manual":
                    return ordered

            built_ins = await self.select_candidates(request, prefs, force_refresh=force_refresh)
            # Build ordered list of explicitly consented fallback BYOK configs
            fallback_docs = sorted(
                [
                    d
                    for cid, d in doc_by_id.items()
                    if cid != prefs.selected_provider_config_id
                    and (not prefs.fallback_provider_ids or cid in prefs.fallback_provider_ids)
                ],
                key=lambda d: int(d.get("fallback_priority", 100)),
            )
            personal_fallbacks: list[ModelMetadata] = []
            for fdoc in fallback_docs:
                personal_fallbacks.extend(
                    await _filter_personal_doc(fdoc, None, strict=False, for_fallback=True)
                )

            if prefs.selected_provider_config_id:
                _append_unique(personal_fallbacks)
                _append_unique(built_ins)
            else:
                # Default hybrid: free built-ins first, then explicitly consented personal fallbacks
                _append_unique(built_ins)
                _append_unique(personal_fallbacks)
            return ordered

        # 4. Built-in Automatic Mode (default): unchanged existing behavior
        return await self.select_candidates(request, prefs, force_refresh=force_refresh)
