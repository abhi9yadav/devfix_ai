from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.agents.graph import execute_scan_workflow
from app.llm.capability_checker import capability_checker
from app.llm.circuit_breaker import circuit_breakers
from app.llm.exceptions import (
    InvalidAPIKeyError,
    RateLimitError,
    StreamingInterruptedError,
    UnsupportedCapabilityError,
)
from app.llm.gateway import LLMGateway
from app.llm.providers.base import BaseLLMProvider
from app.llm.rate_limiter import rate_limit_manager
from app.llm.registry import model_registry
from app.llm.schemas import LLMPreferences, LLMRequest, ModelMetadata, ModelPricing, ProviderName
from bson import ObjectId


class MockProvider(BaseLLMProvider):
    def __init__(
        self,
        provider_name: ProviderName,
        models: list[ModelMetadata],
        handler=None,
        stream_handler=None,
        configured: bool = True,
    ) -> None:
        super().__init__(api_key="test-key" if configured else "", base_url="https://example.invalid/v1")
        self.provider_name = provider_name
        self._models = models
        self._handler = handler
        self._stream_handler = stream_handler
        self._configured = configured
        self.calls: list[str] = []

    @property
    def is_configured(self) -> bool:
        return self._configured

    async def fetch_models(self) -> list[ModelMetadata]:
        return list(self._models)

    async def complete(self, *, model: str, messages: list[dict[str, Any]], **kwargs) -> dict[str, Any]:
        self.calls.append(model)
        if self._handler:
            return await self._handler(model, messages, kwargs)
        return {
            "content": '{"ok": true}',
            "tool_calls": [],
            "token_usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            "latency_ms": 42,
            "quota_headers": {},
        }

    async def stream_complete(self, *, model: str, messages: list[dict[str, Any]], **kwargs):
        self.calls.append(model)
        if self._stream_handler:
            async for chunk in self._stream_handler(model, messages, kwargs):
                yield chunk
            return
        yield "hello "
        yield "world"


def _free_model(provider: ProviderName, model_id: str, tools: bool = True) -> ModelMetadata:
    return ModelMetadata(
        model_id=model_id,
        display_name=model_id,
        provider=provider,
        context_window=65536,
        max_output_tokens=4096,
        supports_tool_calling=tools,
        supports_structured_output=True,
        supports_streaming=True,
        is_free=True,
        pricing=ModelPricing(prompt=0.0, completion=0.0, unknown=False),
    )


@pytest.fixture(autouse=True)
def _reset_llm_state():
    circuit_breakers.reset_all()
    model_registry.clear()
    capability_checker._unsupported_cache.clear()
    rate_limit_manager._provider_stats["groq"] = rate_limit_manager._empty_provider_stats()
    rate_limit_manager._provider_stats["openrouter"] = rate_limit_manager._empty_provider_stats()
    rate_limit_manager._model_stats.clear()
    yield


@pytest.mark.asyncio
async def test_successful_groq_request():
    groq = MockProvider("groq", [_free_model("groq", "openai/gpt-oss-120b")])
    openrouter = MockProvider("openrouter", [_free_model("openrouter", "meta-llama/llama-3.3-70b-instruct:free")])
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})

    resp = await gw.generate(
        LLMRequest(messages=[{"role": "user", "content": "hi"}], agent_name="planner", json_mode=True)
    )
    assert resp.actual_provider == "groq"
    assert resp.actual_model == "openai/gpt-oss-120b"
    assert resp.structured_output == {"ok": True}
    assert resp.fallback_count == 0


@pytest.mark.asyncio
async def test_successful_openrouter_request():
    groq = MockProvider("groq", [], configured=False)
    openrouter = MockProvider("openrouter", [_free_model("openrouter", "qwen/qwen3:free")])
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})
    prefs = LLMPreferences(routing_mode="auto", provider_priority=["openrouter", "groq"])

    resp = await gw.generate(
        LLMRequest(messages=[{"role": "user", "content": "hi"}], agent_name="detector", json_mode=True),
        prefs=prefs,
    )
    assert resp.actual_provider == "openrouter"
    assert resp.actual_model == "qwen/qwen3:free"


@pytest.mark.asyncio
async def test_invalid_api_key_marks_provider_and_falls_back():
    async def bad_key(model, messages, kwargs):
        raise InvalidAPIKeyError("Invalid API key", provider="groq")

    groq = MockProvider("groq", [_free_model("groq", "openai/gpt-oss-120b")], handler=bad_key)
    openrouter = MockProvider("openrouter", [_free_model("openrouter", "qwen/qwen3:free")])
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})

    resp = await gw.generate(LLMRequest(messages=[{"role": "user", "content": "hi"}]))
    assert resp.actual_provider == "openrouter"
    assert resp.fallback_count == 1
    assert circuit_breakers.get_snapshot("provider:groq").state == "OPEN"


@pytest.mark.asyncio
async def test_unsupported_tool_calling_routes_to_compatible_model():
    async def groq_handler(model, messages, kwargs):
        if model == "allam-2-7b":
            raise UnsupportedCapabilityError(
                "tools not supported", provider="groq", model=model, capability="tool_calling"
            )
        return {
            "content": "used tools",
            "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}],
            "token_usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10},
            "latency_ms": 20,
        }

    groq = MockProvider(
        "groq",
        [_free_model("groq", "allam-2-7b", tools=True), _free_model("groq", "openai/gpt-oss-120b", tools=True)],
        handler=groq_handler,
    )
    gw = LLMGateway({"groq": groq, "openrouter": MockProvider("openrouter", [], configured=False)})
    prefs = LLMPreferences(routing_mode="manual_fallback", preferred_provider="groq", preferred_model="allam-2-7b")

    resp = await gw.generate(
        LLMRequest(
            messages=[{"role": "user", "content": "read"}],
            agent_name="explorer",
            tools=[{"type": "function", "function": {"name": "read_file", "parameters": {}}}],
        ),
        prefs=prefs,
    )
    assert resp.actual_model == "openai/gpt-oss-120b"
    assert capability_checker.is_runtime_unsupported("groq", "allam-2-7b", "tool_calling") is True


@pytest.mark.asyncio
async def test_circuit_breaker_recovery_half_open_to_closed():
    await circuit_breakers.record_failure("provider:groq", cooldown_seconds=10, immediate_open=True)
    allowed, state = await circuit_breakers.allow_request("provider:groq")
    assert allowed is False
    assert state == "OPEN"

    # Simulate cooldown expiry
    circuit_breakers._entries["provider:groq"].cooldown_until = datetime.now(UTC) - timedelta(seconds=1)
    allowed2, state2 = await circuit_breakers.allow_request("provider:groq")
    assert allowed2 is True
    assert state2 == "HALF_OPEN"

    await circuit_breakers.record_success("provider:groq")
    assert circuit_breakers.get_snapshot("provider:groq").state == "CLOSED"


@pytest.mark.asyncio
async def test_streaming_interruption_resets_and_restarts_cleanly():
    async def broken_stream(model, messages, kwargs):
        yield "partial-broken-"
        raise StreamingInterruptedError("socket drop", provider="groq", model=model)

    groq = MockProvider("groq", [_free_model("groq", "openai/gpt-oss-120b")], stream_handler=broken_stream)
    openrouter = MockProvider("openrouter", [_free_model("openrouter", "qwen/qwen3:free")])
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})

    events = []
    async for ev in gw.stream(LLMRequest(messages=[{"role": "user", "content": "stream"}], stream=True)):
        events.append(ev)

    types = [e["type"] for e in events]
    assert "reset" in types
    assert events[-1]["type"] == "done"
    assert events[-1]["provider"] == "openrouter"
    # Verify final chunks after reset come purely from openrouter without concatenation
    reset_idx = types.index("reset")
    after_reset_text = "".join(e["content"] for e in events[reset_idx + 1 :] if e["type"] == "delta")
    assert after_reset_text == "hello world"


@pytest.mark.asyncio
async def test_concurrent_rate_limit_handling():
    async def rate_limited_groq(model, messages, kwargs):
        raise RateLimitError("TPD exhausted", provider="groq", model=model, scope="provider", retry_after_seconds=30)

    groq = MockProvider("groq", [_free_model("groq", "openai/gpt-oss-120b")], handler=rate_limited_groq)
    openrouter = MockProvider("openrouter", [_free_model("openrouter", "qwen/qwen3:free")])
    gw = LLMGateway({"groq": groq, "openrouter": openrouter})

    results = await asyncio.gather(
        gw.generate(LLMRequest(messages=[{"role": "user", "content": "1"}])),
        gw.generate(LLMRequest(messages=[{"role": "user", "content": "2"}])),
        gw.generate(LLMRequest(messages=[{"role": "user", "content": "3"}])),
    )
    assert all(r.actual_provider == "openrouter" for r in results)
    assert len(groq.calls) < 3


@pytest.mark.asyncio
async def test_langgraph_checkpoint_pause_and_resume(fake_db, test_user, monkeypatch):
    # Ensure both providers are exhausted during initial scan -> session pauses with checkpoint
    async def always_429(model, messages, kwargs):
        raise RateLimitError("All exhausted", provider="groq", model=model, scope="provider", retry_after_seconds=60)

    exhausted_gw = LLMGateway(
        {
            "groq": MockProvider("groq", [_free_model("groq", "openai/gpt-oss-120b")], handler=always_429),
            "openrouter": MockProvider("openrouter", [], configured=False),
        }
    )
    monkeypatch.setattr("app.agents.graph.get_llm_gateway", lambda: exhausted_gw)

    repo_oid = ObjectId()
    session_oid = ObjectId()
    scan_oid = ObjectId()
    repo = {
        "id": str(repo_oid),
        "user_id": test_user["id"],
        "full_name": "devfix-demo/sample-buggy-app",
        "owner": "devfix-demo",
        "name": "sample-buggy-app",
        "repository_url": "https://github.com/devfix-demo/sample-buggy-app",
        "default_branch": "main",
        "is_demo": True,
    }
    await fake_db.repositories.insert_one({**repo, "_id": repo_oid})
    await fake_db.agent_sessions.insert_one(
        {
            "_id": session_oid,
            "user_id": test_user["id"],
            "repository_id": str(repo_oid),
            "request": "Scan demo",
            "status": "running",
        }
    )
    await fake_db.scans.insert_one(
        {"_id": scan_oid, "repository_id": str(repo_oid), "user_id": test_user["id"], "status": "running", "session_id": str(session_oid)}
    )

    await execute_scan_workflow(
        db=fake_db,
        user=test_user,
        repo=repo,
        scan_id=str(scan_oid),
        session_id=str(session_oid),
        user_request="Scan demo",
    )

    paused_doc = await fake_db.agent_sessions.find_one({"_id": session_oid})
    assert paused_doc["status"] == "paused"
    saved_state = paused_doc["graph_state"]

    # Now user switches to OpenRouter (or cooldown expires) and resumes from checkpoint
    healthy_gw = LLMGateway(
        {
            "groq": exhausted_gw.providers["groq"],
            "openrouter": MockProvider("openrouter", [_free_model("openrouter", "qwen/qwen3:free")]),
        }
    )
    monkeypatch.setattr("app.agents.graph.get_llm_gateway", lambda: healthy_gw)
    await fake_db.llm_preferences.update_one(
        {"user_id": test_user["id"]},
        {"$set": {"preferred_provider": "openrouter", "provider_priority": ["openrouter", "groq"]}},
        upsert=True,
    )

    await execute_scan_workflow(
        db=fake_db,
        user=test_user,
        repo=repo,
        scan_id=str(scan_oid),
        session_id=str(session_oid),
        user_request="Scan demo",
        resume_state=saved_state,
    )
    resumed_doc = await fake_db.agent_sessions.find_one({"_id": session_oid})
    assert resumed_doc["status"] in ("completed", "awaiting_issue_selection")


def test_llm_api_endpoints(client, monkeypatch):
    gw = LLMGateway(
        {
            "groq": MockProvider("groq", [_free_model("groq", "openai/gpt-oss-120b")]),
            "openrouter": MockProvider("openrouter", [_free_model("openrouter", "qwen/qwen3:free")]),
        }
    )
    monkeypatch.setattr("app.api.llm_routes.get_llm_gateway", lambda: gw)

    provs = client.get("/api/v1/llm/providers")
    assert provs.status_code == 200
    assert len(provs.json()["data"]) == 2

    mods = client.get("/api/v1/llm/models?provider=groq")
    assert mods.status_code == 200
    assert mods.json()["data"][0]["model_id"] == "openai/gpt-oss-120b"

    patch_resp = client.patch(
        "/api/v1/llm/preferences",
        json={"routing_mode": "manual_fallback", "preferred_provider": "openrouter", "preferred_model": "qwen/qwen3:free"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["data"]["preferred_provider"] == "openrouter"

    health = client.get("/api/v1/llm/health")
    assert health.status_code == 200


@pytest.mark.asyncio
async def test_no_duplicate_external_side_effects_on_pr_or_llm_retry(
    client, fake_db, test_user, monkeypatch
):
    uid = test_user["id"]
    repo_oid = ObjectId()
    issue_oid = ObjectId()
    fix_oid = ObjectId()
    session_oid = ObjectId()

    fake_db.repositories.docs.append(
        {
            "_id": repo_oid,
            "user_id": uid,
            "owner": "acme",
            "name": "repo",
            "full_name": "acme/repo",
            "repository_url": "https://github.com/acme/repo",
            "default_branch": "main",
            "is_demo": False,
        }
    )
    fake_db.issues.docs.append({"_id": issue_oid, "user_id": uid, "repository_id": str(repo_oid), "title": "Bug"})
    fake_db.fixes.docs.append(
        {
            "_id": fix_oid,
            "user_id": uid,
            "repository_id": str(repo_oid),
            "issue_id": str(issue_oid),
            "session_id": str(session_oid),
            "base_commit_sha": "sha1",
            "file_path": "app.py",
            "file_sha": "b1",
            "original_code": "a",
            "modified_code": "b",
            "unified_diff": "diff",
            "changed_files": [],
            "fix_explanation": "fix",
            "validation_results": {"passed": True, "checks": [], "retry_count": 0, "summary": "ok"},
            "review_results": {"approved": True, "risk_level": "low", "summary": "ok"},
            "approval_status": "approved",
            "created_at": "2026-01-01T00:00:00+00:00",
        }
    )

    pr_calls = 0

    async def mock_sha(repo, user_id, db):
        return "sha1"

    async def mock_tool(name, args, ctx):
        nonlocal pr_calls
        if name == "check_repository_permissions":
            return {"ok": True, "data": {"can_push": True}}
        if name == "create_branch":
            return {"ok": True, "data": {"ref": "refs/heads/b"}}
        if name == "commit_changes":
            return {"ok": True, "data": {"commit_sha": "c1"}}
        if name == "create_pull_request":
            pr_calls += 1
            return {"ok": True, "data": {"pr_number": 9, "pr_url": "https://github.com/acme/repo/pull/9"}}
        return {"ok": True, "data": {}}

    monkeypatch.setattr("app.api.v1.fixes.fetch_repo_head_sha", mock_sha)
    monkeypatch.setattr("app.api.v1.fixes.tool_registry.execute", mock_tool)

    r1 = client.post(f"/api/v1/fixes/{fix_oid}/pull-request")
    r2 = client.post(f"/api/v1/fixes/{fix_oid}/pull-request")
    assert r1.status_code == 200
    assert r2.status_code == 200
    # Second PR call must return the persisted PR without duplicating branch/commit/PR creation
    assert pr_calls == 1


def test_openrouter_wrapped_400_provider_error_triggers_fallback_and_utc_serialize():
    import httpx
    from app.llm.exceptions import ProviderUnavailableError
    from app.llm.providers.openrouter_provider import OpenRouterProvider
    from app.schemas.user import serialize_doc
    from openai import APIStatusError

    prov = OpenRouterProvider(api_key="test-key")
    req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    resp = httpx.Response(400, request=req)
    exc = APIStatusError(
        "Error code: 400 - Provider returned error",
        response=resp,
        body={"error": {"message": "Provider returned error", "code": 400, "metadata": {"raw": "upstream timeout"}}},
    )
    classified = prov._classify_api_error(exc, "some/free-model:free")
    assert isinstance(classified, ProviderUnavailableError)
    assert classified.retryable is True

    naive_dt = datetime(2026, 12, 9, 16, 50, 0)
    serialized = serialize_doc({"started_at": naive_dt})
    assert serialized["started_at"].endswith("+00:00")


@pytest.mark.skipif(not os.getenv("RUN_LIVE_LLM_TESTS"), reason="Optional live integration test")
@pytest.mark.asyncio
async def test_optional_live_llm_gateway_integration():
    gw = LLMGateway()
    resp = await gw.generate(
        LLMRequest(messages=[{"role": "user", "content": "Reply with JSON {\"ok\": true}"}], json_mode=True)
    )
    assert resp.actual_provider in ("groq", "openrouter")
