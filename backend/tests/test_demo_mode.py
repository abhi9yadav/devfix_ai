from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.agents.graph import execute_fix_workflow, execute_scan_workflow
from app.api.deps import _resolve_user_from_token, get_current_user
from app.core.database import get_db
from app.llm.gateway import LLMGateway
from app.llm.providers.base import BaseLLMProvider
from app.llm.schemas import ModelMetadata
from app.main import create_app
from bson import ObjectId
from fastapi.testclient import TestClient


def _make_client(fake_db, active_user: dict):
    app = create_app()
    app.router.lifespan_context = None

    async def override_db():
        return fake_db

    async def override_user():
        return active_user

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    return TestClient(app)


class _UnconfiguredProvider(BaseLLMProvider):
    is_free_provider = True

    def __init__(self, name: str) -> None:
        self.provider_name = name
        super().__init__(api_key="", base_url="https://api.example.com")

    async def fetch_models(self) -> list[ModelMetadata]:
        return []


async def test_anonymous_firebase_auth_and_account_upgrade(fake_db, monkeypatch):
    anon_payload = {
        "uid": "anon-fb-123",
        "firebase": {"sign_in_provider": "anonymous"},
    }
    monkeypatch.setattr("app.api.deps.verify_firebase_token", lambda _t: anon_payload)

    demo_user = await _resolve_user_from_token("tok-anon", fake_db)
    assert demo_user["user_type"] == "demo"
    assert demo_user["is_admin"] is False
    assert demo_user["demo_expires_at"] is not None

    # Seed isolated demo repository under demo user
    repo_oid = ObjectId()
    await fake_db.repositories.insert_one(
        {
            "_id": repo_oid,
            "user_id": demo_user["id"],
            "full_name": "devfix-demo/sample-buggy-app",
            "is_demo": True,
            "expires_at": datetime.now(UTC) + timedelta(hours=24),
        }
    )

    # Upgrade same Firebase UID to Google sign-in
    upgraded_payload = {
        "uid": "anon-fb-123",
        "name": "Recruiter Alice",
        "email": "alice@example.com",
        "firebase": {"sign_in_provider": "google.com"},
    }
    monkeypatch.setattr("app.api.deps.verify_firebase_token", lambda _t: upgraded_payload)
    upgraded = await _resolve_user_from_token("tok-google", fake_db)
    assert upgraded["id"] == demo_user["id"]
    assert upgraded["user_type"] == "regular"
    assert upgraded["email"] == "alice@example.com"
    assert upgraded.get("demo_expires_at") is None

    # Preserved repository should have TTL expiration cleared
    repo_after = await fake_db.repositories.find_one({"_id": repo_oid})
    assert repo_after is not None
    assert "expires_at" not in repo_after


async def test_expired_demo_session_rejected(fake_db, monkeypatch):
    from fastapi import HTTPException

    await fake_db.users.insert_one(
        {
            "firebase_uid": "expired-anon",
            "user_type": "demo",
            "demo_expires_at": datetime.now(UTC) - timedelta(minutes=5),
            "name": "Demo Visitor",
            "email": "",
        }
    )
    monkeypatch.setattr(
        "app.api.deps.verify_firebase_token",
        lambda _t: {"uid": "expired-anon", "firebase": {"sign_in_provider": "anonymous"}},
    )
    try:
        await _resolve_user_from_token("tok-exp", fake_db)
        assert False, "Expected 401 HTTPException for expired demo session"
    except HTTPException as exc:
        assert exc.status_code == 401


async def test_demo_security_restrictions_and_cross_user_isolation(fake_db):
    demo_a = {
        "id": str(ObjectId()),
        "firebase_uid": "anon-a",
        "name": "Demo Visitor A",
        "email": "",
        "user_type": "demo",
        "is_admin": False,
        "demo_expires_at": (datetime.now(UTC) + timedelta(hours=24)).isoformat(),
        "preferences": {"theme": "dark", "auto_validate": True},
        "created_at": datetime.now(UTC).isoformat(),
        "updated_at": datetime.now(UTC).isoformat(),
    }
    demo_b = {
        **demo_a,
        "id": str(ObjectId()),
        "firebase_uid": "anon-b",
        "name": "Demo Visitor B",
    }

    client_a = _make_client(fake_db, demo_a)
    client_b = _make_client(fake_db, demo_b)

    # 1. Initialize Demo A & verify repo exploration works without GitHub auth
    init_a = client_a.post("/api/v1/demo/initialize")
    assert init_a.status_code == 200
    repo_a = init_a.json()["data"]["demo_repository"]
    assert repo_a["is_demo"] is True

    tree_resp = client_a.get(f"/api/v1/repositories/{repo_a['id']}/tree")
    assert tree_resp.status_code == 200
    paths = [n["path"] for n in tree_resp.json()["data"]]
    assert "python_service/pricing.py" in paths

    file_resp = client_a.get(
        f"/api/v1/repositories/{repo_a['id']}/file",
        params={"path": "python_service/pricing.py"},
    )
    assert file_resp.status_code == 200
    assert "calculate_discounted_price" in file_resp.json()["data"]["content"]

    # 2. Visitor B cannot access Visitor A's isolated demo repo
    assert client_b.get(f"/api/v1/repositories/{repo_a['id']}/tree").status_code == 404

    # 3. GitHub write/install/BYOK/paid restrictions enforced for demo users
    assert client_a.get("/api/v1/github/connect").status_code == 403
    assert client_a.get("/api/v1/github/repositories").status_code == 403
    assert client_a.delete("/api/v1/github/connection").status_code == 403
    assert (
        client_a.post(
            "/api/v1/repositories",
            json={"repository_url": "https://github.com/octocat/Hello-World"},
        ).status_code
        == 403
    )
    assert client_a.get("/api/v1/llm/custom-providers").status_code == 403
    assert (
        client_a.post(
            "/api/v1/llm/custom-providers",
            json={
                "display_name": "EvilEndpoint",
                "provider_type": "custom_openai",
                "base_url": "https://api.openai.com/v1",
                "api_key": "sk-fake",
                "default_model_id": "gpt-4o",
            },
        ).status_code
        == 403
    )
    assert (
        client_a.patch(
            "/api/v1/llm/preferences",
            json={"free_only": False, "allow_paid_models": True},
        ).status_code
        == 403
    )


async def test_demo_example_fix_approval_and_simulated_pr_workflow(fake_db):
    demo_user = {
        "id": str(ObjectId()),
        "firebase_uid": "anon-pr",
        "name": "Demo Visitor",
        "email": "",
        "user_type": "demo",
        "is_admin": False,
        "demo_expires_at": (datetime.now(UTC) + timedelta(hours=24)).isoformat(),
        "preferences": {"theme": "dark", "auto_validate": True},
        "created_at": datetime.now(UTC).isoformat(),
        "updated_at": datetime.now(UTC).isoformat(),
    }
    client = _make_client(fake_db, demo_user)

    ex = client.post("/api/v1/demo/example-fix")
    assert ex.status_code == 200
    fix_id = ex.json()["data"]["fix_id"]

    # Simulated PR requires explicit human approval first
    unapproved_pr = client.post("/api/v1/demo/pull-requests", json={"fix_id": fix_id})
    assert unapproved_pr.status_code == 403

    # Real GitHub PR endpoint is always blocked for demo users
    assert client.post(f"/api/v1/fixes/{fix_id}/pull-request", json={}).status_code == 403

    # Approve and preview simulated PR
    assert client.post(f"/api/v1/fixes/{fix_id}/approve").status_code == 200
    pr_resp = client.post(
        "/api/v1/demo/pull-requests",
        json={"fix_id": fix_id, "title": "[Demo] Fix pricing formula"},
    )
    assert pr_resp.status_code == 200
    pr_data = pr_resp.json()["data"]
    assert pr_data["is_demo"] is True
    assert pr_data["status"] == "simulated_demo"
    assert pr_data["branch_name"].startswith("devfix/demo-fix-")
    assert pr_data["pr_url"] == ""

    # Page refresh recovery via /demo/session preserves counts
    sess = client.get("/api/v1/demo/session")
    assert sess.status_code == 200
    assert sess.json()["data"]["pull_requests_count"] == 1
    assert sess.json()["data"]["latest_fix_id"] == fix_id


async def test_demo_reset_cancels_running_and_preserves_llm_budget(fake_db):
    uid = str(ObjectId())
    demo_user = {
        "id": uid,
        "firebase_uid": "anon-reset",
        "name": "Demo Visitor",
        "email": "",
        "user_type": "demo",
        "is_admin": False,
        "demo_expires_at": (datetime.now(UTC) + timedelta(hours=24)).isoformat(),
        "preferences": {"theme": "dark", "auto_validate": True},
        "created_at": datetime.now(UTC).isoformat(),
        "updated_at": datetime.now(UTC).isoformat(),
    }
    client = _make_client(fake_db, demo_user)

    init = client.post("/api/v1/demo/initialize").json()["data"]
    repo_id = init["demo_repository"]["id"]

    # Simulate prior LLM calls & active running session
    await fake_db.demo_sessions.update_one(
        {"user_id": uid},
        {"$set": {"usage.llm_calls": 18, "usage.agent_sessions_started": 4}},
    )
    await fake_db.agent_sessions.insert_one(
        {
            "_id": ObjectId(),
            "user_id": uid,
            "repository_id": repo_id,
            "request": "Active scan",
            "status": "running",
        }
    )

    reset_resp = client.post("/api/v1/demo/reset")
    assert reset_resp.status_code == 200
    data = reset_resp.json()["data"]
    assert data["usage"]["agent_sessions_started"] == 0
    # Cumulative LLM call counter cannot be reset to bypass API budgets
    assert data["usage"]["llm_calls"] == 18
    assert await fake_db.agent_sessions.count_documents({"user_id": uid}) == 0


async def test_demo_recorded_fallback_when_live_ai_unavailable_or_budget_exhausted(
    fake_db, monkeypatch
):
    uid_oid = ObjectId()
    uid = str(uid_oid)
    demo_user = {
        "_id": uid_oid,
        "id": uid,
        "firebase_uid": "anon-fallback",
        "name": "Demo Visitor",
        "email": "",
        "user_type": "demo",
        "is_admin": False,
        "demo_expires_at": (datetime.now(UTC) + timedelta(hours=24)).isoformat(),
    }
    await fake_db.users.insert_one(demo_user)

    unconfigured_gw = LLMGateway(
        {"groq": _UnconfiguredProvider("groq"), "openrouter": _UnconfiguredProvider("openrouter")}
    )
    monkeypatch.setattr("app.agents.graph.get_llm_gateway", lambda: unconfigured_gw)

    repo_oid = ObjectId()
    session_oid = ObjectId()
    scan_oid = ObjectId()
    repo = {
        "id": str(repo_oid),
        "user_id": uid,
        "owner": "devfix-demo",
        "name": "sample-buggy-app",
        "full_name": "devfix-demo/sample-buggy-app",
        "repository_url": "https://github.com/devfix-demo/sample-buggy-app",
        "default_branch": "main",
        "is_demo": True,
    }
    await fake_db.repositories.insert_one({**repo, "_id": repo_oid})
    await fake_db.agent_sessions.insert_one(
        {
            "_id": session_oid,
            "user_id": uid,
            "repository_id": str(repo_oid),
            "request": "Scan demo",
            "status": "running",
            "is_demo": True,
        }
    )
    await fake_db.scans.insert_one(
        {
            "_id": scan_oid,
            "repository_id": str(repo_oid),
            "user_id": uid,
            "status": "running",
            "session_id": str(session_oid),
        }
    )

    await execute_scan_workflow(
        db=fake_db,
        user=demo_user,
        repo=repo,
        scan_id=str(scan_oid),
        session_id=str(session_oid),
        user_request="Scan demo",
    )

    sess_doc = await fake_db.agent_sessions.find_one({"_id": session_oid})
    assert sess_doc["status"] == "awaiting_issue_selection"
    assert sess_doc["source_mode"] == "recorded_demo_fallback"
    issues = await fake_db.issues.find({"user_id": uid}).to_list(length=50)
    assert any("[Recorded Demo]" in i["title"] for i in issues)

    pricing_issue = next(i for i in issues if i["file_path"] == "python_service/pricing.py")
    pricing_issue["id"] = str(pricing_issue["_id"])
    fix_sess_oid = ObjectId()
    await fake_db.agent_sessions.insert_one(
        {
            "_id": fix_sess_oid,
            "user_id": uid,
            "repository_id": str(repo_oid),
            "request": "Fix pricing",
            "status": "running",
            "is_demo": True,
        }
    )
    await execute_fix_workflow(
        db=fake_db,
        user=demo_user,
        repo=repo,
        issue=pricing_issue,
        session_id=str(fix_sess_oid),
        base_commit_sha="demo-sha",
    )
    fix_doc = await fake_db.fixes.find_one({"session_id": str(fix_sess_oid)})
    assert fix_doc is not None
    assert fix_doc["source_mode"] == "recorded_demo_fallback"
    assert fix_doc["validation_results"]["passed"] is True
    assert "Recorded Demo Walkthrough" in fix_doc["fix_explanation"]
