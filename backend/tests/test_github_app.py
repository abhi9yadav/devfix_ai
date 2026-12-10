from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

from app.core.config import get_settings
from app.core.security import create_oauth_state, encrypt_token
from app.services.github import GitHubAPIError
from app.services.repo_access import check_repo_write_access, get_user_github_token
from bson import ObjectId
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient


def _generate_test_rsa_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return pem.decode("utf-8")


def test_github_app_connect_and_single_use_state(client: TestClient, fake_db, monkeypatch):
    pem = _generate_test_rsa_pem()
    monkeypatch.setenv("GITHUB_APP_ID", "123456")
    monkeypatch.setenv("GITHUB_APP_SLUG", "devfix-test-app")
    monkeypatch.setenv("GITHUB_APP_PRIVATE_KEY", pem)
    get_settings.cache_clear()

    try:
        resp = client.get("/api/v1/github/connect", params={"return_to": "/app/repositories"})
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert "https://github.com/apps/devfix-test-app/installations/new" in data["install_url"]
        assert "/auth/callback" not in data["install_url"]

        parsed = urlparse(data["install_url"])
        state = parse_qs(parsed.query)["state"][0]
        assert len(fake_db.github_oauth_states.docs) == 1
        assert fake_db.github_oauth_states.docs[0]["return_to"] == "/app/repositories"
        assert state
    finally:
        get_settings.cache_clear()


def test_callback_rejects_unverified_or_forged_installation(
    client: TestClient, fake_db, test_user, monkeypatch
):
    pem = _generate_test_rsa_pem()
    monkeypatch.setenv("GITHUB_APP_ID", "123456")
    monkeypatch.setenv("GITHUB_APP_SLUG", "devfix-test-app")
    monkeypatch.setenv("GITHUB_APP_PRIVATE_KEY", pem)
    monkeypatch.setenv("GITHUB_CLIENT_ID", "Iv1.testclient")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "topsecret_client_value")
    get_settings.cache_clear()

    async def mock_get_installation(self, installation_id: int):
        return {
            "id": installation_id,
            "account": {"id": 999999, "login": "victim-org", "type": "Organization"},
            "repository_selection": "selected",
            "permissions": {"contents": "write", "pull_requests": "write"},
            "suspended_at": None,
        }

    async def mock_exchange_code(self, code: str, redirect_uri: str | None = None):
        return {"access_token": "ghu_attacker_token"}

    async def mock_get_user(self, token: str):
        return {"id": 111111, "login": "attacker"}

    async def mock_list_user_installations(self, token: str):
        # Attacker only owns installation 22222, NOT victim 88888
        return [{"id": 22222}]

    monkeypatch.setattr("app.services.github.GitHubService.get_app_installation", mock_get_installation)
    monkeypatch.setattr("app.services.github.GitHubService.exchange_code_for_token", mock_exchange_code)
    monkeypatch.setattr("app.services.github.GitHubService.get_authenticated_user", mock_get_user)
    monkeypatch.setattr("app.services.github.GitHubService.list_user_installations", mock_list_user_installations)

    try:
        nonce = "nonce-forged-1"
        state = create_oauth_state(test_user["id"], nonce=nonce)
        fake_db.github_oauth_states.docs.append(
            {
                "user_id": test_user["id"],
                "nonce": nonce,
                "return_to": "/app/settings/github",
                "installation_id": None,
                "expires_at": 9999999999,
            }
        )
        resp = client.get(
            "/api/v1/github/callback",
            params={"state": state, "installation_id": 88888, "setup_action": "install", "code": "abc"},
            follow_redirects=False,
        )
        assert resp.status_code == 307
        assert "github_error=ownership_verification_failed" in resp.headers["location"]
        assert len(fake_db.github_connections.docs) == 0

        # Replay of the same state must also be blocked
        replay = client.get(
            "/api/v1/github/callback",
            params={"state": state, "installation_id": 22222, "setup_action": "install", "code": "abc"},
            follow_redirects=False,
        )
        assert replay.status_code == 307
        assert "github_error=state_replayed_or_expired" in replay.headers["location"]
    finally:
        get_settings.cache_clear()


def test_callback_verifies_ownership_mints_short_lived_token_and_never_leaks_secrets(
    client: TestClient, fake_db, test_user, monkeypatch
):
    pem = _generate_test_rsa_pem()
    monkeypatch.setenv("GITHUB_APP_ID", "123456")
    monkeypatch.setenv("GITHUB_APP_SLUG", "devfix-test-app")
    monkeypatch.setenv("GITHUB_APP_PRIVATE_KEY", pem)
    monkeypatch.setenv("GITHUB_CLIENT_ID", "Iv1.testclient")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "super_secret_do_not_expose")
    get_settings.cache_clear()

    async def mock_get_installation(self, installation_id: int):
        return {
            "id": installation_id,
            "account": {"id": 424242, "login": "abhi-dev", "type": "User"},
            "repository_selection": "selected",
            "permissions": {"contents": "write", "pull_requests": "write", "metadata": "read"},
            "suspended_at": None,
        }

    async def mock_exchange_code(self, code: str, redirect_uri: str | None = None):
        return {"access_token": "ghu_real_user_token"}

    async def mock_get_user(self, token: str):
        return {"id": 424242, "login": "abhi-dev"}

    async def mock_list_user_installations(self, token: str):
        return [{"id": 77777}]

    async def mock_create_inst_token(self, installation_id: int):
        exp = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        return {
            "token": "ghs_short_lived_inst_token_secret",
            "expires_at": exp,
            "repository_selection": "selected",
            "permissions": {"contents": "write", "pull_requests": "write", "metadata": "read"},
        }

    async def mock_list_inst_repos(self, inst_token: str):
        assert inst_token == "ghs_short_lived_inst_token_secret"
        return [
            {
                "id": 9001,
                "name": "target-repo",
                "owner": {"login": "abhi-dev"},
                "full_name": "abhi-dev/target-repo",
                "html_url": "https://github.com/abhi-dev/target-repo",
                "default_branch": "main",
                "language": "Python",
                "private": True,
                "permissions": {"push": True, "pull": True},
            }
        ]

    monkeypatch.setattr("app.services.github.GitHubService.get_app_installation", mock_get_installation)
    monkeypatch.setattr("app.services.github.GitHubService.exchange_code_for_token", mock_exchange_code)
    monkeypatch.setattr("app.services.github.GitHubService.get_authenticated_user", mock_get_user)
    monkeypatch.setattr("app.services.github.GitHubService.list_user_installations", mock_list_user_installations)
    monkeypatch.setattr(
        "app.services.github.GitHubService.create_installation_access_token", mock_create_inst_token
    )
    monkeypatch.setattr(
        "app.services.github.GitHubService.list_installation_repositories", mock_list_inst_repos
    )

    try:
        nonce = "nonce-valid-1"
        state = create_oauth_state(test_user["id"], nonce=nonce)
        fake_db.github_oauth_states.docs.append(
            {
                "user_id": test_user["id"],
                "nonce": nonce,
                "return_to": "/app/repositories",
                "installation_id": None,
                "expires_at": 9999999999,
            }
        )
        cb = client.get(
            "/api/v1/github/callback",
            params={"state": state, "installation_id": 77777, "setup_action": "install", "code": "code123"},
            follow_redirects=False,
        )
        assert cb.status_code == 307
        assert cb.headers["location"].endswith("/app/repositories?github=connected")

        status_resp = client.get("/api/v1/github/status")
        assert status_resp.status_code == 200
        status_text = status_resp.text
        assert "ghs_short_lived_inst_token_secret" not in status_text
        assert "super_secret_do_not_expose" not in status_text
        assert "BEGIN PRIVATE KEY" not in status_text
        st = status_resp.json()["data"]
        assert st["connected"] is True
        assert st["auth_type"] == "github_app"
        assert st["installation_id"] == 77777

        repos_resp = client.get("/api/v1/github/repositories")
        assert repos_resp.status_code == 200
        assert len(repos_resp.json()["data"]) == 1
        assert repos_resp.json()["data"][0]["full_name"] == "abhi-dev/target-repo"
    finally:
        get_settings.cache_clear()


async def test_revoked_installation_marks_revoked_and_public_repo_stays_readonly(
    fake_db, test_user, monkeypatch
):
    uid = test_user["id"]
    fake_db.github_connections.docs.append(
        {
            "_id": ObjectId(),
            "user_id": uid,
            "auth_type": "github_app",
            "status": "connected",
            "installation_id": 55555,
            "github_user_id": 424242,
            "github_username": "abhi-dev",
            "repository_selection": "selected",
            "permissions": {"contents": "write", "pull_requests": "write"},
            "selected_repositories": [
                {"github_repository_id": 9001, "full_name": "abhi-dev/target-repo"}
            ],
            "encrypted_installation_token": encrypt_token("expired_tok"),
            "installation_token_expires_at": "2020-01-01T00:00:00+00:00",
        }
    )

    # First verify external public repo outside selected_repositories is read-only
    # (returns None token cleanly instead of using scoped token, and blocks writes)
    public_repo = {
        "id": str(ObjectId()),
        "user_id": uid,
        "owner": "pallets",
        "name": "flask",
        "full_name": "pallets/flask",
        "is_demo": False,
        "default_branch": "main",
    }

    async def mock_mint_ok(self, installation_id: int):
        return {
            "token": "ghs_fresh_token",
            "expires_at": (datetime.now(UTC) + timedelta(minutes=50)).isoformat(),
            "permissions": {"contents": "write", "pull_requests": "write"},
            "repository_selection": "selected",
        }

    monkeypatch.setattr("app.services.github.GitHubService.create_installation_access_token", mock_mint_ok)

    # Non-write read token for unselected external public repo returns None
    read_tok = await get_user_github_token(uid, fake_db, repo=public_repo, require_repo_access=False)
    assert read_tok is None

    perms = await check_repo_write_access(uid, public_repo, fake_db)
    assert perms["can_push"] is False
    assert "not installed on pallets/flask" in perms["reason"]

    # Now simulate revoked installation (404 from GitHub on token refresh)
    fake_db.github_connections.docs[0]["installation_token_expires_at"] = "2020-01-01T00:00:00+00:00"

    async def mock_mint_revoked(self, installation_id: int):
        raise GitHubAPIError("Not Found", 404)

    monkeypatch.setattr("app.services.github.GitHubService.create_installation_access_token", mock_mint_revoked)

    owned_repo = {
        "id": str(ObjectId()),
        "user_id": uid,
        "owner": "abhi-dev",
        "name": "target-repo",
        "full_name": "abhi-dev/target-repo",
        "is_demo": False,
        "default_branch": "main",
    }
    revoked_perms = await check_repo_write_access(uid, owned_repo, fake_db)
    assert revoked_perms["can_push"] is False
    assert "revoked" in revoked_perms["reason"].lower()
    assert fake_db.github_connections.docs[0]["status"] == "revoked"


def test_callback_without_state_redirects_to_frontend_and_links_existing_install(
    client: TestClient, fake_db, test_user, monkeypatch
):
    pem = _generate_test_rsa_pem()
    monkeypatch.setenv("GITHUB_APP_ID", "6138633")
    monkeypatch.setenv("GITHUB_APP_SLUG", "devfixai")
    monkeypatch.setenv("GITHUB_APP_PRIVATE_KEY", pem)
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5174")
    monkeypatch.setenv("GITHUB_CLIENT_ID", "")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "")
    get_settings.cache_clear()

    async def mock_list_app_installs(self):
        return [
            {
                "id": 919191,
                "account": {"id": 424242, "login": "abhi-dev", "type": "User"},
                "repository_selection": "selected",
                "permissions": {"contents": "write", "pull_requests": "write"},
                "suspended_at": None,
            }
        ]

    async def mock_get_inst(self, installation_id: int):
        return {
            "id": installation_id,
            "account": {"id": 424242, "login": "abhi-dev", "type": "User"},
            "repository_selection": "selected",
            "permissions": {"contents": "write", "pull_requests": "write"},
            "suspended_at": None,
        }

    async def mock_mint(self, installation_id: int):
        return {
            "token": "ghs_existing_linked_tok",
            "expires_at": (datetime.now(UTC) + timedelta(minutes=50)).isoformat(),
            "repository_selection": "selected",
            "permissions": {"contents": "write", "pull_requests": "write"},
        }

    async def mock_list_repos(self, inst_token: str):
        return [
            {
                "id": 9001,
                "name": "existing-repo",
                "owner": {"login": "abhi-dev"},
                "full_name": "abhi-dev/existing-repo",
                "html_url": "https://github.com/abhi-dev/existing-repo",
                "default_branch": "main",
                "language": "Python",
                "private": False,
            }
        ]

    monkeypatch.setattr("app.services.github.GitHubService.list_app_installations", mock_list_app_installs)
    monkeypatch.setattr("app.services.github.GitHubService.get_app_installation", mock_get_inst)
    monkeypatch.setattr("app.services.github.GitHubService.create_installation_access_token", mock_mint)
    monkeypatch.setattr("app.services.github.GitHubService.list_installation_repositories", mock_list_repos)

    try:
        # 1. Browser redirect hitting Setup URL WITHOUT state and WITHOUT Firebase Auth header
        cb = client.get(
            "/api/v1/github/callback",
            params={"installation_id": 919191, "setup_action": "install"},
            follow_redirects=False,
        )
        assert cb.status_code == 307
        assert cb.headers["location"].startswith(
            "http://localhost:5174/app/repositories?github_pending_installation=919191"
        )

        # 2. Without verified github_uid or OAuth secret, complete-installation refuses forged ownership
        forged = client.post(
            "/api/v1/github/complete-installation",
            json={"installation_id": 919191},
        )
        assert forged.status_code == 403

        # 3. With Firebase-verified github_uid matching installation account, link-existing succeeds!
        test_user["github_uid"] = 424242
        linked = client.post("/api/v1/github/link-existing")
        assert linked.status_code == 200
        assert linked.json()["data"]["linked"] is True
        assert linked.json()["data"]["status"]["installation_id"] == 919191
        assert "ghs_existing_linked_tok" not in linked.text
    finally:
        test_user.pop("github_uid", None)
        get_settings.cache_clear()


def test_invalid_non_pem_private_key_reports_config_error(client: TestClient, monkeypatch):
    monkeypatch.setenv("GITHUB_APP_ID", "6138633")
    monkeypatch.setenv("GITHUB_APP_SLUG", "devfixai")
    monkeypatch.setenv("GITHUB_APP_PRIVATE_KEY", "not_a_pem_key_64_chars_hex_fingerprint_0123456789abcdef01234567")
    get_settings.cache_clear()
    try:
        st = client.get("/api/v1/github/status")
        assert st.status_code == 200
        data = st.json()["data"]
        assert data["app_configured"] is False
        assert "not a valid RSA PEM private key" in data["config_error"]

        conn = client.get("/api/v1/github/connect")
        assert conn.status_code == 501
    finally:
        get_settings.cache_clear()

