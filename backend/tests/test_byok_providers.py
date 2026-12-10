from __future__ import annotations

import json
import socket

import pytest
from app.agents.planner import run_planner
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import (
    decrypt_api_key_aes_gcm,
    encrypt_api_key_aes_gcm,
    mask_api_key,
    scrub_secret_from_text,
    validate_provider_base_url,
)
from app.llm.exceptions import (
    InvalidAPIKeyError,
    PrivacyPolicyBlockedError,
    RateLimitError,
    UnsupportedCapabilityError,
)
from app.llm.gateway import LLMGateway
from app.llm.providers.anthropic_provider import AnthropicProvider
from app.llm.providers.gemini_provider import GeminiProvider
from app.llm.schemas import LLMPreferences, LLMRequest
from app.main import create_app
from app.models.custom_provider import CustomProviderCreate, CustomProviderUpdate
from app.services.custom_provider_service import custom_provider_service
from app.tools.registry import ToolContext
from bson import ObjectId
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _mock_public_dns(monkeypatch):
    def fake_getaddrinfo(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr("app.core.security.socket.getaddrinfo", fake_getaddrinfo)


def test_aes_256_gcm_encryption_rotation_and_masking(monkeypatch):
    monkeypatch.setenv("LLM_ENCRYPTION_MASTER_KEY", "master-key-v1-secret")
    monkeypatch.setenv("LLM_ENCRYPTION_KEY_VERSION", "v1")
    get_settings.cache_clear()

    try:
        secret = "sk-proj-supersecret-key-9876"
        enc_v1, ver = encrypt_api_key_aes_gcm(secret)
        assert ver == "v1"
        assert enc_v1.startswith("v1:")
        assert secret not in enc_v1
        assert decrypt_api_key_aes_gcm(enc_v1) == secret
        assert mask_api_key(secret) == "sk-p••••••••9876"
        assert "sk-p" in scrub_secret_from_text(f"Error with {secret}", secret) or "[REDACTED_API_KEY]" in scrub_secret_from_text(f"Error with {secret}", secret)
        assert secret not in scrub_secret_from_text(f"Auth failed for {secret}", secret)

        # Rotate to v2 while retaining v1 in previous keys
        monkeypatch.setenv("LLM_ENCRYPTION_MASTER_KEY", "master-key-v2-secret")
        monkeypatch.setenv("LLM_ENCRYPTION_KEY_VERSION", "v2")
        monkeypatch.setenv("LLM_ENCRYPTION_PREVIOUS_KEYS", json.dumps({"v1": "master-key-v1-secret"}))
        get_settings.cache_clear()

        assert decrypt_api_key_aes_gcm(enc_v1) == secret
        enc_v2, ver2 = encrypt_api_key_aes_gcm(secret)
        assert ver2 == "v2"
        assert enc_v2.startswith("v2:")
        assert decrypt_api_key_aes_gcm(enc_v2) == secret
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://api.openai.com/v1",
        "https://localhost:8080/v1",
        "https://127.0.0.1/v1",
        "https://169.254.169.254/latest/meta-data",
        "https://internal.corp/v1",
        "https://user:pass@api.openai.com/v1",
        "https://evil-unapproved-host.example.com/v1",
    ],
)
def test_ssrf_protection_blocks_unsafe_and_unapproved_urls(bad_url: str):
    with pytest.raises(ValueError):
        validate_provider_base_url(bad_url, approved_hosts={"api.openai.com"}, verify_dns=False)


def test_ssrf_protection_blocks_dns_rebinding_to_private_ip(monkeypatch):
    def private_dns(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port))]

    monkeypatch.setattr("app.core.security.socket.getaddrinfo", private_dns)
    with pytest.raises(ValueError, match="restricted non-public address"):
        validate_provider_base_url("https://api.openai.com/v1", approved_hosts={"api.openai.com"}, verify_dns=True)


async def test_custom_provider_crud_masking_and_cross_user_isolation(client: TestClient, fake_db, test_user):
    # Create OpenAI BYOK provider via API
    create_resp = client.post(
        "/api/v1/llm/custom-providers",
        json={
            "display_name": "My Work OpenAI",
            "provider_type": "openai",
            "api_key": "sk-live-secret-abcdef1234",
            "default_model_id": "gpt-4o",
            "external_consent_accepted": True,
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()["data"]
    assert "sk-live-secret-abcdef1234" not in create_resp.text
    assert created["masked_api_key"] == "sk-l••••••••1234"
    cid = created["id"]

    # Update provider
    patch_resp = client.patch(
        f"/api/v1/llm/custom-providers/{cid}",
        json={"display_name": "Updated OpenAI", "default_model_id": "gpt-4o-mini"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["data"]["display_name"] == "Updated OpenAI"
    assert patch_resp.json()["data"]["default_model_id"] == "gpt-4o-mini"

    # Cross-user isolation: another user cannot read, edit, rotate, or delete test_user's provider
    app2 = create_app()
    app2.router.lifespan_context = None

    async def override_db():
        return fake_db

    async def override_other_user():
        return {"id": "other-user-999", "firebase_uid": "fb-other"}

    from app.api.deps import get_current_user

    app2.dependency_overrides[get_db] = override_db
    app2.dependency_overrides[get_current_user] = override_other_user
    other_client = TestClient(app2)

    assert other_client.get("/api/v1/llm/custom-providers").json()["data"] == []
    assert other_client.get(f"/api/v1/llm/custom-providers/{cid}").status_code == 404
    assert other_client.patch(f"/api/v1/llm/custom-providers/{cid}", json={"enabled": False}).status_code == 404
    assert other_client.delete(f"/api/v1/llm/custom-providers/{cid}").status_code == 404
    assert other_client.post(f"/api/v1/llm/custom-providers/{cid}/rotate-key").status_code == 404

    # Provider deletion clears selection cleanly
    client.patch(
        "/api/v1/llm/preferences",
        json={
            "routing_policy": "personal_only",
            "selected_provider_config_id": cid,
            "selected_model_id": "gpt-4o-mini",
        },
    )
    del_resp = client.delete(f"/api/v1/llm/custom-providers/{cid}")
    assert del_resp.status_code == 200
    assert len(fake_db.user_llm_providers.docs) == 0
    prefs = client.get("/api/v1/llm/preferences").json()["data"]
    assert prefs["selected_provider_config_id"] == ""
    assert prefs["routing_policy"] == "built_in_auto"


async def test_dynamic_discovery_and_manual_model_registration(fake_db, test_user, monkeypatch):
    uid = test_user["id"]
    created = await custom_provider_service.create_provider(
        uid,
        CustomProviderCreate(
            display_name="My OpenAI",
            provider_type="openai",
            api_key="sk-test-discover-5555",
            default_model_id="custom-exact-model",
            external_consent_accepted=True,
        ),
        fake_db,
        verify_dns=False,
    )

    async def mock_fetch_models(self):
        from app.llm.schemas import ModelMetadata

        return [
            ModelMetadata(
                model_id="gpt-4o",
                display_name="GPT-4o",
                provider="openai",
                provider_config_id=created.id,
                provider_display_name="My OpenAI",
                credential_source="personal",
                supports_tool_calling=True,
                supports_structured_output=True,
            )
        ]

    monkeypatch.setattr(
        "app.llm.providers.openai_compatible_provider.OpenAICompatibleProvider.fetch_models",
        mock_fetch_models,
    )
    refreshed = await custom_provider_service.refresh_models(created.id, uid, fake_db)
    model_ids = [m.model_id for m in refreshed]
    assert "gpt-4o" in model_ids
    assert "custom-exact-model" in model_ids  # Manual model preserved alongside discovered models


async def test_invalid_credentials_never_expose_secret_and_mark_failed(fake_db, test_user, monkeypatch):
    uid = test_user["id"]
    secret_key = "sk-ant-invalid-secret-9999"
    created = await custom_provider_service.create_provider(
        uid,
        CustomProviderCreate(
            display_name="My Anthropic",
            provider_type="anthropic",
            api_key=secret_key,
            default_model_id="claude-sonnet-4-20250514",
            external_consent_accepted=True,
        ),
        fake_db,
        verify_dns=False,
    )

    async def mock_bad_fetch(self):
        raise InvalidAPIKeyError(f"401 Unauthorized for key {secret_key}", provider="anthropic")

    monkeypatch.setattr(AnthropicProvider, "fetch_models", mock_bad_fetch)
    res = await custom_provider_service.test_connection(created.id, uid, fake_db)
    assert res["ok"] is False
    assert secret_key not in res["error"]
    doc = await fake_db.user_llm_providers.find_one({"_id": ObjectId(created.id)})
    assert doc["connection_status"] == "failed"
    assert secret_key not in doc["last_error"]


async def test_unsupported_capability_and_private_repo_consent_enforcement(fake_db, test_user):
    uid = test_user["id"]
    # 1. Provider without tool calling and WITHOUT private consent
    created = await custom_provider_service.create_provider(
        uid,
        CustomProviderCreate(
            display_name="Basic Gemini",
            provider_type="gemini",
            api_key="AIza-test-key-1234",
            default_model_id="gemini-basic",
            is_free=False,
            capabilities={"tool_calling": False, "structured_output": False, "streaming": True},
            external_consent_accepted=False,
        ),
        fake_db,
        verify_dns=False,
    )

    gw = LLMGateway(providers={})
    prefs = LLMPreferences(
        user_id=uid,
        routing_mode="strict_manual",
        routing_policy="personal_only",
        credential_source="personal",
        selected_provider_config_id=created.id,
        selected_model_id="gemini-basic",
        auto_fallback=False,
    )

    # Private repo without consent must be blocked cleanly
    with pytest.raises(PrivacyPolicyBlockedError):
        await gw.generate(
            LLMRequest(
                messages=[{"role": "user", "content": "scan"}],
                agent_name="detector",
                user_id=uid,
                is_private_repo=True,
            ),
            prefs=prefs,
            db=fake_db,
        )

    # Grant consent -> now unsupported tool calling in strict manual must raise UnsupportedCapabilityError
    await custom_provider_service.update_provider(
        created.id, uid, CustomProviderUpdate(external_consent_accepted=True), fake_db, verify_dns=False
    )
    with pytest.raises(UnsupportedCapabilityError):
        await gw.generate(
            LLMRequest(
                messages=[{"role": "user", "content": "inspect"}],
                agent_name="explorer",
                tools=[{"type": "function", "function": {"name": "read_file", "parameters": {}}}],
                user_id=uid,
            ),
            prefs=prefs,
            db=fake_db,
        )


async def test_paid_fallback_blocked_and_consented_hybrid_fallback_works(fake_db, test_user, monkeypatch):
    uid = test_user["id"]
    # Paid OpenAI config with allow_fallback=True but allow_paid_fallback=False initially
    paid_cfg = await custom_provider_service.create_provider(
        uid,
        CustomProviderCreate(
            display_name="Paid OpenAI",
            provider_type="openai",
            api_key="sk-paid-key-1111",
            default_model_id="gpt-4o",
            is_free=False,
            allow_fallback=True,
            allow_paid_fallback=False,
            capabilities={"tool_calling": True, "structured_output": True, "streaming": True},
            external_consent_accepted=True,
        ),
        fake_db,
        verify_dns=False,
    )

    class FailingFreeGroq:
        provider_name = "groq"
        is_configured = True

        async def fetch_models(self):
            from app.llm.schemas import ModelMetadata

            return [
                ModelMetadata(
                    model_id="openai/gpt-oss-120b",
                    display_name="gpt-oss-120b",
                    provider="groq",
                    supports_tool_calling=True,
                    supports_structured_output=True,
                    is_free=True,
                )
            ]

        async def fetch_account_quota(self):
            return None

        async def complete(self, **kwargs):
            raise RateLimitError("Groq exhausted", provider="groq", model="openai/gpt-oss-120b", scope="provider")

    gw = LLMGateway(providers={"groq": FailingFreeGroq()})  # type: ignore[dict-item]
    hybrid_prefs = LLMPreferences(
        user_id=uid,
        routing_mode="auto",
        routing_policy="hybrid_auto",
        credential_source="hybrid",
        fallback_provider_ids=[paid_cfg.id],
        free_only=True,
        allow_paid_models=False,
        provider_priority=["groq"],
        allowed_providers=["groq"],
    )

    # Because paid fallback is NOT authorized, Groq exhaustion must NOT fall back to paid OpenAI!
    from app.llm.exceptions import AllModelsExhaustedError

    with pytest.raises(AllModelsExhaustedError):
        await gw.generate(
            LLMRequest(messages=[{"role": "user", "content": "hi"}], user_id=uid),
            prefs=hybrid_prefs,
            db=fake_db,
        )

    # Now user explicitly authorizes paid fallback + allow_paid_models=True
    await custom_provider_service.update_provider(
        paid_cfg.id, uid, CustomProviderUpdate(allow_paid_fallback=True), fake_db, verify_dns=False
    )
    hybrid_prefs.allow_paid_models = True

    async def mock_openai_complete(self, **kwargs):
        return {
            "content": '{"status":"ok"}',
            "tool_calls": [],
            "token_usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
            "latency_ms": 42,
            "quota_headers": {},
        }

    monkeypatch.setattr(
        "app.llm.providers.openai_compatible_provider.OpenAICompatibleProvider.complete",
        mock_openai_complete,
    )
    # Force rate limit manager clean for custom route & test rate-limit fallback succeeds
    resp = await gw.generate(
        LLMRequest(messages=[{"role": "user", "content": "hi"}], json_mode=True, user_id=uid),
        prefs=hybrid_prefs,
        db=fake_db,
    )
    assert resp.actual_model == "gpt-4o"
    assert resp.provider_config_id == paid_cfg.id
    assert resp.credential_source == "personal"


async def test_langgraph_planner_executes_with_personal_byok_only(fake_db, test_user, monkeypatch):
    uid = test_user["id"]
    gem_cfg = await custom_provider_service.create_provider(
        uid,
        CustomProviderCreate(
            display_name="My Gemini Key",
            provider_type="gemini",
            api_key="AIza-gemini-agent-test-7777",
            default_model_id="gemini-2.5-flash",
            capabilities={"tool_calling": True, "structured_output": True, "streaming": True},
            external_consent_accepted=True,
        ),
        fake_db,
        verify_dns=False,
    )

    async def mock_gemini_complete(self, **kwargs):
        return {
            "content": json.dumps(
                {
                    "plan": [{"step": "Inspect pricing", "rationale": "Bug in discount calc"}],
                    "selected_files": ["python_service/pricing.py"],
                }
            ),
            "tool_calls": [],
            "token_usage": {"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140},
            "latency_ms": 95,
            "quota_headers": {},
        }

    monkeypatch.setattr(GeminiProvider, "complete", mock_gemini_complete)

    # Built-in providers dictionary is completely empty (no server Groq/OpenRouter keys)
    gw = LLMGateway(providers={})
    prefs = LLMPreferences(
        user_id=uid,
        routing_mode="manual_fallback",
        routing_policy="personal_only",
        credential_source="personal",
        selected_provider_config_id=gem_cfg.id,
        selected_model_id="gemini-2.5-flash",
    )

    repo = {
        "id": str(ObjectId()),
        "user_id": uid,
        "owner": "devfix-demo",
        "name": "sample-buggy-app",
        "full_name": "devfix-demo/sample-buggy-app",
        "repository_url": "https://github.com/devfix-demo/sample-buggy-app",
        "default_branch": "main",
        "is_demo": True,
        "private": False,
    }
    ctx = ToolContext(user_id=uid, repository=repo, db=fake_db, session_id="sess-byok-1")
    state = {
        "user_id": uid,
        "session_id": "sess-byok-1",
        "user_request": "Find discount calculation bug",
        "selected_files": [],
        "execution_steps": [],
        "tool_call_history": [],
        "model_executions": [],
        "step_count": 0,
        "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }
    out_state = await run_planner(state, ctx, gw, prefs)
    assert out_state["model_executions"][0]["model"] == "gemini-2.5-flash"
    assert out_state["model_executions"][0]["provider"] == "gemini"
    assert "python_service/pricing.py" in out_state["selected_files"]
