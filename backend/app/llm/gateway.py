from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from typing import Any

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import scrub_secret_from_text
from app.llm.capability_checker import capability_checker
from app.llm.exceptions import (
    AllModelsExhaustedError,
    BillingRestrictionError,
    ContextOverflowError,
    InvalidAPIKeyError,
    InvalidStructuredOutputError,
    LLMGatewayError,
    MalformedRequestError,
    ModelUnavailableError,
    PermissionRestrictionError,
    PrivacyPolicyBlockedError,
    RateLimitError,
    UnsupportedCapabilityError,
)
from app.llm.providers.base import BaseLLMProvider
from app.llm.providers.groq_provider import GroqProvider
from app.llm.providers.openrouter_provider import OpenRouterProvider
from app.llm.rate_limiter import rate_limit_manager
from app.llm.registry import model_registry
from app.llm.router import LLMRouter
from app.llm.schemas import (
    FallbackAttempt,
    LLMPreferences,
    LLMRequest,
    LLMResponse,
    ModelMetadata,
    ProviderName,
)
from app.llm.usage_tracker import compute_estimated_cost, usage_tracker
from app.schemas.user import utcnow
from app.services.custom_provider_service import custom_provider_service
from app.services.events import event_bus

logger = logging.getLogger(__name__)


def parse_structured_json(text: str) -> Any:
    """Parse JSON cleanly even if an LLM wraps output in markdown fences."""
    cleaned = (text or "").strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start_obj = cleaned.find("{")
        start_arr = cleaned.find("[")
        candidates = [idx for idx in (start_obj, start_arr) if idx != -1]
        if not candidates:
            raise
        start = min(candidates)
        end = max(cleaned.rfind("}"), cleaned.rfind("]"))
        if end > start:
            return json.loads(cleaned[start : end + 1])
        raise


def _trim_messages_for_context(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Safely shrink large user messages when encountering context overflow."""
    trimmed: list[dict[str, Any]] = []
    for m in messages:
        copy_m = dict(m)
        if m.get("role") == "user" and isinstance(m.get("content"), str) and len(m["content"]) > 6000:
            copy_m["content"] = m["content"][:6000] + "\n...[truncated due to context window limit]"
        trimmed.append(copy_m)
    return trimmed


class LLMGateway:
    """Centralized multi-provider LLM gateway with routing, circuit breaking, fallback, and SSE telemetry."""

    def __init__(
        self,
        providers: dict[ProviderName, BaseLLMProvider] | None = None,
    ) -> None:
        self.providers: dict[ProviderName, BaseLLMProvider] = providers or {
            "groq": GroqProvider(),
            "openrouter": OpenRouterProvider(),
        }
        self.router = LLMRouter(self.providers)
        self._session_calls: dict[str, int] = {}

    async def _emit(self, session_id: str, event_type: str, data: dict[str, Any]) -> None:
        if session_id:
            await event_bus.publish(session_id, event_type, data)

    def _check_session_call_budget(self, session_id: str) -> None:
        if not session_id:
            return
        max_calls = get_settings().llm_max_calls_per_session
        current = self._session_calls.get(session_id, 0)
        if current >= max_calls:
            raise AllModelsExhaustedError(
                f"Session exceeded maximum LLM call limit ({max_calls}).",
                attempts=[{"reason": "session_call_budget_exceeded"}],
            )
        self._session_calls[session_id] = current + 1

    async def _load_user_custom_docs(
        self,
        user_id: str,
        db: AsyncIOMotorDatabase | None = None,
    ) -> list[dict[str, Any]]:
        if not user_id:
            return []
        try:
            active_db = db or get_db()
            return await active_db.user_llm_providers.find(
                {"user_id": user_id, "enabled": True}
            ).to_list(length=100)
        except Exception:
            return []

    async def has_configured_provider(
        self,
        user_id: str = "",
        db: AsyncIOMotorDatabase | None = None,
    ) -> bool:
        if any(p.is_configured for p in self.providers.values()):
            return True
        custom_docs = await self._load_user_custom_docs(user_id, db=db)
        return len(custom_docs) > 0

    @staticmethod
    def _route_scope(candidate: ModelMetadata) -> str:
        return (
            f"custom:{candidate.provider_config_id}"
            if candidate.provider_config_id
            else candidate.provider
        )

    async def generate(
        self,
        request: LLMRequest,
        prefs: LLMPreferences | None = None,
        db: AsyncIOMotorDatabase | None = None,
    ) -> LLMResponse:
        settings = get_settings()
        eff_prefs = prefs or LLMPreferences(
            routing_mode=settings.llm_routing_mode,
            preferred_provider=settings.llm_primary_provider,
            preferred_model=settings.groq_default_model or settings.llm_model,
            auto_fallback=settings.llm_auto_fallback,
            fallback_strategy=settings.llm_fallback_strategy,
            free_only=settings.llm_free_only,
        )

        self._check_session_call_budget(request.session_id)
        active_db: AsyncIOMotorDatabase | None = db
        if active_db is None and request.user_id:
            try:
                active_db = get_db()
            except Exception:
                active_db = None

        if request.user_id and active_db is not None:
            from app.services.demo_service import demo_service

            demo_live_ok, demo_reason = await demo_service.check_live_ai_allowed(
                request.user_id, active_db
            )
            if not demo_live_ok:
                await self._emit(
                    request.session_id,
                    "ALL_MODELS_EXHAUSTED",
                    {"agent": request.agent_name, "message": demo_reason},
                )
                raise AllModelsExhaustedError(
                    demo_reason,
                    attempts=[{"reason": "demo_llm_budget_or_policy"}],
                )
            await demo_service.record_demo_llm_call(request.user_id, active_db)

        custom_docs = await self._load_user_custom_docs(request.user_id, db=active_db)
        custom_map = {str(d["_id"]): d for d in custom_docs}

        if (
            custom_docs
            or eff_prefs.routing_policy != "built_in_auto"
            or eff_prefs.credential_source != "built_in"
            or eff_prefs.selected_provider_config_id
            or any(ov.provider_config_id for ov in eff_prefs.agent_model_overrides.values())
        ):
            candidates = await self.router.select_candidates_with_custom(
                request, eff_prefs, custom_docs, db=active_db
            )
        else:
            candidates = await self.router.select_candidates(request, eff_prefs)

        if not candidates:
            await self._emit(
                request.session_id,
                "ALL_MODELS_EXHAUSTED",
                {
                    "agent": request.agent_name,
                    "message": "No eligible models or providers available.",
                },
            )
            raise AllModelsExhaustedError(
                "No eligible models available under current routing, health, and policy constraints.",
                attempts=[],
            )

        max_attempts = (
            1
            if eff_prefs.routing_mode == "strict_manual" or not eff_prefs.auto_fallback
            else min(settings.llm_max_attempts, len(candidates) + 1)
        )

        attempts_history: list[FallbackAttempt] = []
        skipped_scopes: set[str] = set()
        working_messages = list(request.messages)
        attempted_count = 0

        for idx, candidate in enumerate(candidates):
            if attempted_count >= max_attempts:
                break
            scope_key = self._route_scope(candidate)
            if scope_key in skipped_scopes:
                continue

            ephemeral_adapter: BaseLLMProvider | None = None
            if candidate.provider_config_id:
                doc = custom_map.get(candidate.provider_config_id)
                if not doc or str(doc.get("user_id", "")) != request.user_id:
                    continue
                if request.is_private_repo and not doc.get("external_consent_accepted", False):
                    raise PrivacyPolicyBlockedError(
                        f"Consent required before sending private repository code to '{doc.get('display_name')}'.",
                        provider=candidate.provider,
                    )
                ephemeral_adapter = custom_provider_service.build_adapter(doc)
                prov_client = ephemeral_adapter
            else:
                prov_client = self.providers[candidate.provider]

            try:
                display_prov = candidate.provider_display_name or candidate.provider
                if idx > 0:
                    await self._emit(
                        request.session_id,
                        "FALLBACK_STARTED",
                        {
                            "agent": request.agent_name,
                            "provider": candidate.provider,
                            "provider_config_id": candidate.provider_config_id,
                            "model": candidate.model_id,
                            "reason": attempts_history[-1].reason if attempts_history else "fallback",
                            "message": f"[Gateway] Switching to {display_prov} / {candidate.model_id}",
                        },
                    )

                await self._emit(
                    request.session_id,
                    "MODEL_SELECTED",
                    {
                        "agent": request.agent_name,
                        "provider": candidate.provider,
                        "provider_config_id": candidate.provider_config_id,
                        "model": candidate.model_id,
                        "message": f"[{request.agent_name.title()}] Using {display_prov} / {candidate.model_id}",
                    },
                )

                attempted_count += 1
                result = await self._execute_single_candidate(
                    prov_client=prov_client,
                    candidate=candidate,
                    request=request,
                    messages=working_messages,
                )
                if idx > 0:
                    await self._emit(
                        request.session_id,
                        "FALLBACK_COMPLETED",
                        {
                            "agent": request.agent_name,
                            "provider": candidate.provider,
                            "provider_config_id": candidate.provider_config_id,
                            "model": candidate.model_id,
                            "fallback_count": len(attempts_history),
                        },
                    )
                await self._emit(
                    request.session_id,
                    "LLM_REQUEST_COMPLETED",
                    {
                        "agent": request.agent_name,
                        "provider": candidate.provider,
                        "provider_config_id": candidate.provider_config_id,
                        "model": candidate.model_id,
                        "token_usage": result["token_usage"],
                        "latency_ms": result["latency_ms"],
                        "message": f"[{request.agent_name.title()}] Request completed",
                    },
                )

                in_tok = result["token_usage"]["prompt_tokens"]
                out_tok = result["token_usage"]["completion_tokens"]
                est_cost = compute_estimated_cost(candidate.pricing, in_tok, out_tok)

                await usage_tracker.record_usage(
                    user_id=request.user_id,
                    session_id=request.session_id,
                    agent_name=request.agent_name,
                    provider=candidate.provider,
                    provider_config_id=candidate.provider_config_id,
                    credential_source=candidate.credential_source,
                    model=candidate.model_id,
                    request_status="success",
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    latency_ms=result["latency_ms"],
                    estimated_cost_usd=est_cost,
                    fallback_reason=attempts_history[-1].reason if attempts_history else "",
                )
                if candidate.provider_config_id and active_db is not None:
                    try:
                        await active_db.user_llm_providers.update_one(
                            {"_id": ObjectId(candidate.provider_config_id), "user_id": request.user_id},
                            {"$set": {"connection_status": "connected", "last_successful_request": utcnow(), "last_error": ""}},
                        )
                    except Exception:
                        pass

                return LLMResponse(
                    content=result["content"],
                    tool_calls=result["tool_calls"],
                    structured_output=result.get("structured_output"),
                    actual_provider=candidate.provider,
                    actual_model=candidate.model_id,
                    provider_config_id=candidate.provider_config_id,
                    credential_source=candidate.credential_source,
                    token_usage=result["token_usage"],
                    estimated_cost_usd=est_cost,
                    latency_ms=result["latency_ms"],
                    fallback_count=len(attempts_history),
                    fallback_history=attempts_history,
                    execution_metadata={
                        "routing_mode": eff_prefs.routing_mode,
                        "routing_policy": eff_prefs.routing_policy,
                        "credential_source": candidate.credential_source,
                        "free_only": eff_prefs.free_only,
                    },
                )

            except MalformedRequestError:
                raise

            except ContextOverflowError as exc:
                safe_reason = scrub_secret_from_text(str(exc), getattr(prov_client, "api_key", None))
                attempts_history.append(
                    FallbackAttempt(
                        provider=candidate.provider,
                        provider_config_id=candidate.provider_config_id,
                        model=candidate.model_id,
                        reason=safe_reason,
                        error_code=exc.error_code,
                    )
                )
                working_messages = _trim_messages_for_context(working_messages)
                await self._record_error_and_usage(request, candidate, exc)

            except RateLimitError as exc:
                safe_reason = scrub_secret_from_text(str(exc), getattr(prov_client, "api_key", None))
                attempts_history.append(
                    FallbackAttempt(
                        provider=candidate.provider,
                        provider_config_id=candidate.provider_config_id,
                        model=candidate.model_id,
                        reason=safe_reason,
                        error_code=exc.error_code,
                    )
                )
                if exc.scope in ("provider", "account"):
                    skipped_scopes.add(scope_key)
                await rate_limit_manager.record_failure(
                    scope_key,
                    candidate.model_id,
                    error_message=safe_reason,
                    is_rate_limit=True,
                    scope=exc.scope,
                    cooldown_seconds=exc.retry_after_seconds or settings.llm_default_cooldown_seconds,
                    open_circuit=True,
                )
                await self._emit(
                    request.session_id,
                    "MODEL_RATE_LIMITED",
                    {
                        "agent": request.agent_name,
                        "provider": candidate.provider,
                        "provider_config_id": candidate.provider_config_id,
                        "model": candidate.model_id,
                        "scope": exc.scope,
                        "retry_after_seconds": exc.retry_after_seconds,
                        "message": f"[Gateway] Rate limit exceeded on {candidate.provider}/{candidate.model_id}",
                    },
                )
                await usage_tracker.record_usage(
                    user_id=request.user_id,
                    session_id=request.session_id,
                    agent_name=request.agent_name,
                    provider=candidate.provider,
                    provider_config_id=candidate.provider_config_id,
                    credential_source=candidate.credential_source,
                    model=candidate.model_id,
                    request_status="rate_limited",
                    error_code=exc.error_code,
                    fallback_reason=safe_reason,
                )
                if eff_prefs.routing_mode == "strict_manual" or not eff_prefs.auto_fallback:
                    raise

            except (InvalidAPIKeyError, BillingRestrictionError, PermissionRestrictionError) as exc:
                safe_reason = scrub_secret_from_text(str(exc), getattr(prov_client, "api_key", None))
                skipped_scopes.add(scope_key)
                attempts_history.append(
                    FallbackAttempt(
                        provider=candidate.provider,
                        provider_config_id=candidate.provider_config_id,
                        model=candidate.model_id,
                        reason=safe_reason,
                        error_code=exc.error_code,
                    )
                )
                await rate_limit_manager.record_failure(
                    scope_key,
                    candidate.model_id,
                    error_message=safe_reason,
                    scope="provider",
                    cooldown_seconds=300,
                    open_circuit=True,
                )
                if candidate.provider_config_id and active_db is not None and isinstance(exc, InvalidAPIKeyError):
                    try:
                        await active_db.user_llm_providers.update_one(
                            {"_id": ObjectId(candidate.provider_config_id), "user_id": request.user_id},
                            {"$set": {"connection_status": "failed", "last_error": safe_reason[:300]}},
                        )
                    except Exception:
                        pass
                await self._emit(
                    request.session_id,
                    "PROVIDER_UNAVAILABLE",
                    {
                        "provider": candidate.provider,
                        "provider_config_id": candidate.provider_config_id,
                        "model": candidate.model_id,
                        "error_code": exc.error_code,
                        "message": safe_reason,
                    },
                )
                await self._record_error_and_usage(request, candidate, exc)
                if eff_prefs.routing_mode == "strict_manual" or not eff_prefs.auto_fallback:
                    raise

            except ModelUnavailableError as exc:
                if not candidate.provider_config_id:
                    await model_registry.mark_model_unavailable(candidate.provider, candidate.model_id)
                safe_reason = scrub_secret_from_text(str(exc), getattr(prov_client, "api_key", None))
                attempts_history.append(
                    FallbackAttempt(
                        provider=candidate.provider,
                        provider_config_id=candidate.provider_config_id,
                        model=candidate.model_id,
                        reason=safe_reason,
                        error_code=exc.error_code,
                    )
                )
                await self._record_error_and_usage(request, candidate, exc)
                if eff_prefs.routing_mode == "strict_manual" or not eff_prefs.auto_fallback:
                    raise

            except UnsupportedCapabilityError as exc:
                capability_checker.mark_unsupported(scope_key, candidate.model_id, exc.capability)
                safe_reason = scrub_secret_from_text(str(exc), getattr(prov_client, "api_key", None))
                attempts_history.append(
                    FallbackAttempt(
                        provider=candidate.provider,
                        provider_config_id=candidate.provider_config_id,
                        model=candidate.model_id,
                        reason=safe_reason,
                        error_code=exc.error_code,
                    )
                )
                await self._record_error_and_usage(request, candidate, exc)
                if eff_prefs.routing_mode == "strict_manual" or not eff_prefs.auto_fallback:
                    raise

            except LLMGatewayError as exc:
                safe_reason = scrub_secret_from_text(str(exc), getattr(prov_client, "api_key", None))
                attempts_history.append(
                    FallbackAttempt(
                        provider=candidate.provider,
                        provider_config_id=candidate.provider_config_id,
                        model=candidate.model_id,
                        reason=safe_reason,
                        error_code=exc.error_code,
                    )
                )
                await rate_limit_manager.record_failure(
                    scope_key,
                    candidate.model_id,
                    error_message=safe_reason,
                    scope="model",
                    cooldown_seconds=settings.llm_default_cooldown_seconds,
                    open_circuit=False,
                )
                await self._emit(
                    request.session_id,
                    "PROVIDER_UNAVAILABLE",
                    {
                        "provider": candidate.provider,
                        "provider_config_id": candidate.provider_config_id,
                        "model": candidate.model_id,
                        "error_code": exc.error_code,
                        "message": safe_reason,
                    },
                )
                await self._record_error_and_usage(request, candidate, exc)
                if eff_prefs.routing_mode == "strict_manual" or not eff_prefs.auto_fallback:
                    raise
                await asyncio.sleep(rate_limit_manager.compute_backoff_with_jitter(idx, 0.1, 0.5))
            finally:
                if ephemeral_adapter is not None:
                    await ephemeral_adapter.aclose()

        await self._emit(
            request.session_id,
            "ALL_MODELS_EXHAUSTED",
            {
                "agent": request.agent_name,
                "attempts": [a.model_dump() for a in attempts_history],
                "message": "All eligible models and providers are currently exhausted.",
            },
        )
        raise AllModelsExhaustedError(
            "All eligible models and providers failed or are in cooldown.",
            attempts=[a.model_dump() for a in attempts_history],
        )

    async def _execute_single_candidate(
        self,
        *,
        prov_client: BaseLLMProvider,
        candidate: ModelMetadata,
        request: LLMRequest,
        messages: list[dict[str, Any]],
    ) -> dict[str, Any]:
        scope_key = self._route_scope(candidate)
        sem = rate_limit_manager.get_semaphore(scope_key)
        await rate_limit_manager.record_attempt(scope_key, candidate.model_id)
        await self._emit(
            request.session_id,
            "LLM_REQUEST_STARTED",
            {
                "agent": request.agent_name,
                "provider": candidate.provider,
                "provider_config_id": candidate.provider_config_id,
                "model": candidate.model_id,
            },
        )

        async with sem:
            res = await prov_client.complete(
                model=candidate.model_id,
                messages=messages,
                tools=request.tools,
                json_mode=request.json_mode,
                temperature=request.temperature,
                max_tokens=min(request.max_tokens, candidate.max_output_tokens),
            )

        structured = None
        if request.json_mode or request.json_schema:
            try:
                structured = parse_structured_json(res["content"])
            except Exception as exc:
                repair_messages = [
                    *messages,
                    {"role": "assistant", "content": res["content"]},
                    {
                        "role": "user",
                        "content": f"Your previous response was not valid JSON ({exc}). Return ONLY valid JSON.",
                    },
                ]
                async with sem:
                    repair_res = await prov_client.complete(
                        model=candidate.model_id,
                        messages=repair_messages,
                        json_mode=False,
                        temperature=0.0,
                        max_tokens=min(request.max_tokens, candidate.max_output_tokens),
                    )
                try:
                    structured = parse_structured_json(repair_res["content"])
                    res["content"] = repair_res["content"]
                    res["token_usage"]["prompt_tokens"] += repair_res["token_usage"]["prompt_tokens"]
                    res["token_usage"]["completion_tokens"] += repair_res["token_usage"]["completion_tokens"]
                    res["token_usage"]["total_tokens"] += repair_res["token_usage"]["total_tokens"]
                except Exception as repair_exc:
                    raise InvalidStructuredOutputError(
                        f"Model returned invalid structured JSON: {repair_exc}",
                        provider=candidate.provider,
                        model=candidate.model_id,
                    ) from repair_exc

        recovered = await rate_limit_manager.record_success(
            scope_key,
            candidate.model_id,
            input_tokens=res["token_usage"]["prompt_tokens"],
            output_tokens=res["token_usage"]["completion_tokens"],
            latency_ms=res["latency_ms"],
            quota_headers=res.get("quota_headers"),
        )
        if recovered:
            await self._emit(
                request.session_id,
                "PROVIDER_RECOVERED",
                {
                    "provider": candidate.provider,
                    "provider_config_id": candidate.provider_config_id,
                    "model": candidate.model_id,
                },
            )
        res["structured_output"] = structured
        return res

    async def stream(
        self,
        request: LLMRequest,
        prefs: LLMPreferences | None = None,
        db: AsyncIOMotorDatabase | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream safely: restarts clean on a replacement model if a stream drops mid-generation."""
        settings = get_settings()
        eff_prefs = prefs or LLMPreferences(
            routing_mode=settings.llm_routing_mode,
            preferred_provider=settings.llm_primary_provider,
            preferred_model=settings.groq_default_model or settings.llm_model,
            auto_fallback=settings.llm_auto_fallback,
            fallback_strategy=settings.llm_fallback_strategy,
            free_only=settings.llm_free_only,
        )
        active_db: AsyncIOMotorDatabase | None = db
        if active_db is None and request.user_id:
            try:
                active_db = get_db()
            except Exception:
                active_db = None
        custom_docs = await self._load_user_custom_docs(request.user_id, db=active_db)
        custom_map = {str(d["_id"]): d for d in custom_docs}
        if (
            custom_docs
            or eff_prefs.routing_policy != "built_in_auto"
            or eff_prefs.credential_source != "built_in"
            or eff_prefs.selected_provider_config_id
        ):
            candidates = await self.router.select_candidates_with_custom(
                request, eff_prefs, custom_docs, db=active_db
            )
        else:
            candidates = await self.router.select_candidates(request, eff_prefs)

        if not candidates:
            raise AllModelsExhaustedError("No eligible streaming models available.", attempts=[])

        attempts: list[dict[str, Any]] = []
        for idx, candidate in enumerate(candidates):
            if idx > 0 and (eff_prefs.routing_mode == "strict_manual" or not eff_prefs.auto_fallback):
                break
            scope_key = self._route_scope(candidate)
            ephemeral_adapter: BaseLLMProvider | None = None
            if candidate.provider_config_id:
                doc = custom_map.get(candidate.provider_config_id)
                if not doc or str(doc.get("user_id", "")) != request.user_id:
                    continue
                ephemeral_adapter = custom_provider_service.build_adapter(doc)
                prov = ephemeral_adapter
            else:
                prov = self.providers[candidate.provider]
            emitted_any = False
            try:
                await rate_limit_manager.record_attempt(scope_key, candidate.model_id)
                yield {
                    "type": "start",
                    "provider": candidate.provider,
                    "provider_config_id": candidate.provider_config_id,
                    "model": candidate.model_id,
                    "restart": idx > 0,
                }
                async for delta in prov.stream_complete(
                    model=candidate.model_id,
                    messages=request.messages,
                    temperature=request.temperature,
                    max_tokens=min(request.max_tokens, candidate.max_output_tokens),
                ):
                    emitted_any = True
                    yield {
                        "type": "delta",
                        "content": delta,
                        "provider": candidate.provider,
                        "provider_config_id": candidate.provider_config_id,
                        "model": candidate.model_id,
                    }
                await rate_limit_manager.record_success(
                    scope_key,
                    candidate.model_id,
                    input_tokens=0,
                    output_tokens=0,
                    latency_ms=0,
                )
                yield {
                    "type": "done",
                    "provider": candidate.provider,
                    "provider_config_id": candidate.provider_config_id,
                    "model": candidate.model_id,
                }
                return
            except LLMGatewayError as exc:
                safe_err = scrub_secret_from_text(str(exc), getattr(prov, "api_key", None))
                attempts.append(
                    {"provider": candidate.provider, "model": candidate.model_id, "error": safe_err}
                )
                await rate_limit_manager.record_failure(
                    scope_key,
                    candidate.model_id,
                    error_message=safe_err,
                    is_rate_limit=isinstance(exc, RateLimitError),
                    open_circuit=isinstance(exc, RateLimitError),
                )
                if emitted_any:
                    yield {
                        "type": "reset",
                        "reason": safe_err,
                        "provider": candidate.provider,
                        "model": candidate.model_id,
                    }
                if eff_prefs.routing_mode == "strict_manual" or not eff_prefs.auto_fallback:
                    raise
            finally:
                if ephemeral_adapter is not None:
                    await ephemeral_adapter.aclose()
        raise AllModelsExhaustedError("All streaming candidates failed.", attempts=attempts)

    async def _record_error_and_usage(
        self, request: LLMRequest, candidate: ModelMetadata, exc: LLMGatewayError
    ) -> None:
        await usage_tracker.record_usage(
            user_id=request.user_id,
            session_id=request.session_id,
            agent_name=request.agent_name,
            provider=candidate.provider,
            provider_config_id=candidate.provider_config_id,
            credential_source=candidate.credential_source,
            model=candidate.model_id,
            request_status="failed",
            error_code=exc.error_code,
            fallback_reason=scrub_secret_from_text(str(exc)),
        )


_gateway_singleton: LLMGateway | None = None


def get_llm_gateway() -> LLMGateway:
    global _gateway_singleton
    if _gateway_singleton is None:
        _gateway_singleton = LLMGateway()
    return _gateway_singleton
