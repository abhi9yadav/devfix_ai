from __future__ import annotations

import pytest
from app.llm.circuit_breaker import circuit_breakers
from app.llm.exceptions import AllModelsExhaustedError, PaidModelBlockedError
from app.llm.gateway import LLMGateway
from app.llm.registry import model_registry
from app.llm.schemas import LLMPreferences, LLMRequest, ModelMetadata, ModelPricing
from tests.test_llm_gateway import MockProvider


@pytest.fixture(autouse=True)
def _reset():
    circuit_breakers.reset_all()
    model_registry.clear()
    yield


def _paid_openrouter_model(model_id: str) -> ModelMetadata:
    return ModelMetadata(
        model_id=model_id,
        display_name=model_id,
        provider="openrouter",
        context_window=128000,
        max_output_tokens=8192,
        supports_tool_calling=True,
        supports_structured_output=True,
        is_free=False,
        pricing=ModelPricing(prompt=0.000003, completion=0.000015, unknown=False),
    )


@pytest.mark.asyncio
async def test_free_only_mode_never_routes_to_paid_openrouter_models():
    groq = MockProvider("groq", [], configured=False)
    openrouter = MockProvider("openrouter", [_paid_openrouter_model("anthropic/claude-3.5-sonnet")])
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})
    prefs = LLMPreferences(routing_mode="auto", free_only=True, allow_paid_models=False)

    with pytest.raises(AllModelsExhaustedError):
        await gw.generate(LLMRequest(messages=[{"role": "user", "content": "hi"}]), prefs=prefs)
    assert len(openrouter.calls) == 0


@pytest.mark.asyncio
async def test_free_only_mode_blocks_strict_manual_paid_model():
    openrouter = MockProvider("openrouter", [_paid_openrouter_model("openai/gpt-4o")])
    gw = LLMGateway({"groq": MockProvider("groq", [], configured=False), "openrouter": openrouter})
    prefs = LLMPreferences(
        routing_mode="strict_manual",
        preferred_provider="openrouter",
        preferred_model="openai/gpt-4o",
        free_only=True,
        allow_paid_models=False,
        auto_fallback=False,
    )
    with pytest.raises(PaidModelBlockedError):
        await gw.generate(LLMRequest(messages=[{"role": "user", "content": "hi"}]), prefs=prefs)
    assert len(openrouter.calls) == 0


@pytest.mark.asyncio
async def test_paid_model_allowed_only_after_explicit_opt_in():
    openrouter = MockProvider("openrouter", [_paid_openrouter_model("openai/gpt-4o")])
    gw = LLMGateway({"groq": MockProvider("groq", [], configured=False), "openrouter": openrouter})
    prefs = LLMPreferences(
        routing_mode="strict_manual",
        preferred_provider="openrouter",
        preferred_model="openai/gpt-4o",
        free_only=False,
        allow_paid_models=True,
        auto_fallback=False,
    )
    resp = await gw.generate(
        LLMRequest(messages=[{"role": "user", "content": "hi"}], allow_paid_override=True),
        prefs=prefs,
    )
    assert resp.actual_provider == "openrouter"
    assert resp.actual_model == "openai/gpt-4o"
