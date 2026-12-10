from __future__ import annotations

import pytest
from app.llm.capability_checker import capability_checker
from app.llm.circuit_breaker import circuit_breakers
from app.llm.exceptions import ModelUnavailableError
from app.llm.gateway import LLMGateway
from app.llm.registry import model_registry
from app.llm.schemas import LLMPreferences, LLMRequest
from tests.test_llm_gateway import MockProvider, _free_model


@pytest.fixture(autouse=True)
def _reset():
    circuit_breakers.reset_all()
    model_registry.clear()
    yield


def test_normalize_groq_filters_non_chat_models():
    whisper = capability_checker.normalize_groq_model({"id": "whisper-large-v3", "active": True})
    guard = capability_checker.normalize_groq_model({"id": "meta-llama/llama-prompt-guard-2-22m", "active": True})
    chat = capability_checker.normalize_groq_model({"id": "openai/gpt-oss-120b", "context_window": 131072, "active": True})

    assert whisper is None
    assert guard is None
    assert chat is not None
    assert chat.is_free is True
    assert chat.context_window == 131072
    assert chat.supports_tool_calling is True


def test_normalize_openrouter_pricing_and_capabilities():
    free_or = capability_checker.normalize_openrouter_model(
        {
            "id": "qwen/qwen3:free",
            "name": "Qwen 3 Free",
            "context_length": 32768,
            "pricing": {"prompt": "0", "completion": "0"},
            "supported_parameters": ["tools", "response_format"],
        }
    )
    unknown_price = capability_checker.normalize_openrouter_model(
        {
            "id": "mystery/model",
            "context_length": 32768,
        }
    )
    assert free_or is not None
    assert free_or.is_free is True
    assert free_or.supports_tool_calling is True
    assert unknown_price is not None
    assert unknown_price.is_free is False


@pytest.mark.asyncio
async def test_model_removal_404_invalidates_and_falls_back():
    async def removed_handler(model, messages, kwargs):
        if model == "deprecated-model":
            raise ModelUnavailableError("Model removed", provider="groq", model=model)
        return {
            "content": '{"ok": true}',
            "tool_calls": [],
            "token_usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10},
            "latency_ms": 10,
        }

    groq = MockProvider(
        "groq",
        [_free_model("groq", "deprecated-model"), _free_model("groq", "openai/gpt-oss-120b")],
        handler=removed_handler,
    )
    gw = LLMGateway({"groq": groq, "openrouter": MockProvider("openrouter", [], configured=False)})
    prefs = LLMPreferences(
        routing_mode="manual_fallback",
        preferred_provider="groq",
        preferred_model="deprecated-model",
    )
    resp = await gw.generate(LLMRequest(messages=[{"role": "user", "content": "hi"}]), prefs=prefs)
    assert resp.actual_model == "openai/gpt-oss-120b"
    assert model_registry.is_stale("groq") is True
