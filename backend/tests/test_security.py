from __future__ import annotations

import pytest
from app.core.security import (
    create_oauth_state,
    decrypt_token,
    encrypt_token,
    is_sensitive_file,
    redact_secrets,
    sanitize_repo_path,
    validate_github_repo_url,
    verify_oauth_state,
)


def test_validate_github_repo_url_accepts_valid_https():
    owner, repo, normalized = validate_github_repo_url("https://github.com/octocat/Hello-World.git")
    assert owner == "octocat"
    assert repo == "Hello-World"
    assert normalized == "https://github.com/octocat/Hello-World"


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://github.com/octocat/Hello-World",
        "https://127.0.0.1/octocat/Hello-World",
        "https://169.254.169.254/latest/meta-data",
        "file:///etc/passwd",
        "https://gitlab.com/user/repo",
        "https://github.com/onlyowner",
    ],
)
def test_validate_github_repo_url_rejects_ssrf_and_invalid_urls(bad_url: str):
    with pytest.raises(ValueError):
        validate_github_repo_url(bad_url)


@pytest.mark.parametrize(
    "bad_path",
    [
        "../secrets.txt",
        "src/../../etc/passwd",
        "/etc/passwd",
        ".env",
        "backend/.env.production",
        "backend/serviceAccountKey.json",
        "keys/id_rsa",
        "certs/server.pem",
        "src\\windows\\path.py",
    ],
)
def test_sanitize_repo_path_blocks_traversal_and_sensitive_files(bad_path: str):
    with pytest.raises(ValueError):
        sanitize_repo_path(bad_path)


def test_sanitize_repo_path_allows_valid_source_file():
    assert sanitize_repo_path("src/api/orders.py") == "src/api/orders.py"
    assert not is_sensitive_file("src/api/orders.py")


def test_redact_secrets_masks_tokens_and_keys():
    sample = (
        'GITHUB_TOKEN="ghp_1234567890abcdefghijklmnop"\n'
        'AWS_KEY="AKIAIOSFODNN7EXAMPLE"\n'
        'api_key = "super_secret_value_12345"\n'
    )
    redacted, count = redact_secrets(sample)
    assert count >= 3
    assert "ghp_" not in redacted
    assert "AKIAIOSFODNN7EXAMPLE" not in redacted
    assert "super_secret_value_12345" not in redacted


def test_encrypt_decrypt_roundtrip():
    plain = "gho_test_secret_token_987654"
    enc = encrypt_token(plain)
    assert enc != plain
    assert decrypt_token(enc) == plain


def test_oauth_state_sign_and_verify():
    state = create_oauth_state("user-123", ttl_seconds=60)
    assert verify_oauth_state(state) == "user-123"
    tampered = state[:-2] + "xx"
    assert verify_oauth_state(tampered) is None


def test_production_config_validation_and_callback_url():
    from app.core.config import Settings

    s_prod_bad = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="production",
        mongodb_uri="mongodb://localhost:27017",
        firebase_service_account_path="nonexistent_service_account.json",
        frontend_url="http://localhost:5173",
        backend_url="https://api.devfix.example.com",
    )
    assert s_prod_bad.resolved_github_setup_url == "https://api.devfix.example.com/api/v1/github/callback"
    issues = s_prod_bad.validate_production_config()
    assert any("MONGODB_URI" in m for m in issues)
    assert any("TOKEN_ENCRYPTION_KEY" in m for m in issues)
    assert any("LLM_ENCRYPTION_MASTER_KEY" in m for m in issues)
    assert any("FRONTEND_URL" in m for m in issues)

    s_prod_ok = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="production",
        mongodb_uri="mongodb+srv://user:pass@cluster.mongodb.net/devfix_ai",
        firebase_service_account_json='{"type":"service_account"}',
        token_encryption_key="test-fernet-key-placeholder",
        oauth_state_secret="test-oauth-secret-placeholder",
        llm_encryption_master_key="test-master-key-placeholder",
        frontend_url="https://devfix-ai.vercel.app",
        backend_url="https://devfix-ai-backend.onrender.com",
    )
    assert s_prod_ok.validate_production_config() == []


async def test_delete_me_erases_byok_and_user_collections(client, fake_db, test_user):
    uid = test_user["id"]
    await fake_db.user_llm_providers.insert_one({"user_id": uid, "display_name": "Key"})
    await fake_db.llm_preferences.insert_one({"user_id": uid, "routing_mode": "auto"})
    await fake_db.llm_usage.insert_one({"user_id": uid, "model": "gpt-4o"})
    await fake_db.github_oauth_states.insert_one({"user_id": uid, "nonce": "n1"})

    resp = client.delete("/api/v1/users/me")
    assert resp.status_code == 200
    assert await fake_db.user_llm_providers.find_one({"user_id": uid}) is None
    assert await fake_db.llm_preferences.find_one({"user_id": uid}) is None
    assert await fake_db.llm_usage.find_one({"user_id": uid}) is None
    assert await fake_db.github_oauth_states.find_one({"user_id": uid}) is None
