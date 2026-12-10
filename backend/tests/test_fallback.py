from __future__ import annotations

import pytest
from app.llm.capability_checker import capability_checker
from app.llm.circuit_breaker import circuit_breakers
from app.llm.exceptions import (
    AllModelsExhaustedError,
    PrivacyPolicyBlockedError,
    RateLimitError,
)
from app.llm.gateway import LLMGateway
from app.llm.rate_limiter import rate_limit_manager
from app.llm.registry import model_registry
from app.llm.schemas import LLMPreferences, LLMRequest
from tests.test_llm_gateway import MockProvider, _free_model


@pytest.fixture(autouse=True)
def _reset():
    circuit_breakers.reset_all()
    model_registry.clear()
    capability_checker._unsupported_cache.clear()
    rate_limit_manager._provider_stats["groq"] = rate_limit_manager._empty_provider_stats()
    rate_limit_manager._provider_stats["openrouter"] = rate_limit_manager._empty_provider_stats()
    rate_limit_manager._model_stats.clear()
    yield


@pytest.mark.asyncio
async def test_groq_rate_limit_falls_back_to_openrouter():
    async def groq_429(model, messages, kwargs):
        raise RateLimitError("Rate limit", provider="groq", model=model, scope="provider", retry_after_seconds=30)

    groq = MockProvider("groq", [_free_model("groq", "openai/gpt-oss-120b")], handler=groq_429)
    openrouter = MockProvider("openrouter", [_free_model("openrouter", "meta-llama/llama-3.3-70b-instruct:free")])
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})

    resp = await gw.generate(LLMRequest(messages=[{"role": "user", "content": "test"}]))
    assert resp.actual_provider == "openrouter"
    assert resp.fallback_count == 1


@pytest.mark.asyncio
async def test_openrouter_rate_limit_falls_back_to_groq():
    async def or_429(model, messages, kwargs):
        raise RateLimitError("OpenRouter 429", provider="openrouter", model=model, scope="provider")

    groq = MockProvider("groq", [_free_model("groq", "openai/gpt-oss-120b")])
    openrouter = MockProvider("openrouter", [_free_model("openrouter", "qwen/qwen3:free")], handler=or_429)
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})
    prefs = LLMPreferences(routing_mode="auto", provider_priority=["openrouter", "groq"])

    resp = await gw.generate(LLMRequest(messages=[{"role": "user", "content": "test"}]), prefs=prefs)
    assert resp.actual_provider == "groq"
    assert resp.fallback_count == 1


@pytest.mark.asyncio
async def test_same_provider_model_fallback():
    async def groq_first_fails(model, messages, kwargs):
        if model == "openai/gpt-oss-120b":
            raise RateLimitError("Model limit", provider="groq", model=model, scope="model")
        return {
            "content": '{"ok": true}',
            "tool_calls": [],
            "token_usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10},
            "latency_ms": 15,
        }

    groq = MockProvider(
        "groq",
        [_free_model("groq", "openai/gpt-oss-120b"), _free_model("groq", "openai/gpt-oss-20b")],
        handler=groq_first_fails,
    )
    openrouter = MockProvider("openrouter", [_free_model("openrouter", "qwen/qwen3:free")])
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})
    prefs = LLMPreferences(
        routing_mode="manual_fallback",
        preferred_provider="groq",
        preferred_model="openai/gpt-oss-120b",
        fallback_strategy="same_provider_first",
    )

    resp = await gw.generate(LLMRequest(messages=[{"role": "user", "content": "test"}]), prefs=prefs)
    assert resp.actual_provider == "groq"
    assert resp.actual_model == "openai/gpt-oss-20b"


@pytest.mark.asyncio
async def test_provider_wide_quota_exhaustion_skips_other_models_on_same_provider():
    async def groq_daily_limit(model, messages, kwargs):
        raise RateLimitError("Daily TPD exhausted", provider="groq", model=model, scope="provider")

    groq = MockProvider(
        "groq",
        [_free_model("groq", "openai/gpt-oss-120b"), _free_model("groq", "openai/gpt-oss-20b")],
        handler=groq_daily_limit,
    )
    openrouter = MockProvider("openrouter", [_free_model("openrouter", "qwen/qwen3:free")])
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})

    resp = await gw.generate(LLMRequest(messages=[{"role": "user", "content": "test"}]))
    assert resp.actual_provider == "openrouter"
    # Should skip second groq model once provider-wide quota exhaustion was detected
    assert len(groq.calls) == 1


@pytest.mark.asyncio
async def test_both_providers_exhausted_raises():
    async def all_429(model, messages, kwargs):
        raise RateLimitError("Exhausted", provider="groq", model=model, scope="provider")

    groq = MockProvider("groq", [_free_model("groq", "openai/gpt-oss-120b")], handler=all_429)
    openrouter = MockProvider("openrouter", [_free_model("openrouter", "qwen/qwen3:free")], handler=all_429)
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})

    with pytest.raises(AllModelsExhaustedError):
        await gw.generate(LLMRequest(messages=[{"role": "user", "content": "test"}]))


@pytest.mark.asyncio
async def test_manual_selection_and_strict_manual_mode():
    async def fail_selected(model, messages, kwargs):
        raise RateLimitError("Selected limit", provider="groq", model=model, scope="model")

    groq = MockProvider("groq", [_free_model("groq", "openai/gpt-oss-20b")], handler=fail_selected)
    openrouter = MockProvider("openrouter", [_free_model("openrouter", "qwen/qwen3:free")])
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})

    # Strict manual must NOT silently switch to openrouter
    strict_prefs = LLMPreferences(
        routing_mode="strict_manual",
        preferred_provider="groq",
        preferred_model="openai/gpt-oss-20b",
        auto_fallback=False,
    )
    with pytest.raises(RateLimitError):
        await gw.generate(LLMRequest(messages=[{"role": "user", "content": "test"}]), prefs=strict_prefs)
    assert len(openrouter.calls) == 0


@pytest.mark.asyncio
async def test_privacy_policy_blocks_disallowed_provider_fallback():
    async def groq_fail(model, messages, kwargs):
        raise RateLimitError("Exhausted", provider="groq", model=model, scope="provider")

    groq = MockProvider("groq", [_free_model("groq", "openai/gpt-oss-120b")], handler=groq_fail)
    openrouter = MockProvider("openrouter", [_free_model("openrouter", "qwen/qwen3:free")])
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})
    prefs = LLMPreferences(
        routing_mode="auto",
        allowed_providers=["groq"],
    )

    with pytest.raises(AllModelsExhaustedError):
        await gw.generate(LLMRequest(messages=[{"role": "user", "content": "test"}]), prefs=prefs)
    assert len(openrouter.calls) == 0

    strict_disallowed = LLMPreferences(
        routing_mode="strict_manual",
        preferred_provider="openrouter",
        preferred_model="qwen/qwen3:free",
        allowed_providers=["groq"],
    )
    with pytest.raises(PrivacyPolicyBlockedError):
        await gw.generate(LLMRequest(messages=[{"role": "user", "content": "test"}]), prefs=strict_disallowed)
