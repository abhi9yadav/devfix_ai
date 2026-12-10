from __future__ import annotations

from app.core.database import get_db
from app.main import create_app
from bson import ObjectId
from fastapi.testclient import TestClient


def test_unauthenticated_request_rejected(fake_db):
    app = create_app()
    app.router.lifespan_context = None

    async def override_get_db():
        return fake_db

    app.dependency_overrides[get_db] = override_get_db
    unauth_client = TestClient(app)
    resp = unauth_client.get("/api/v1/users/me")
    assert resp.status_code == 401


def test_health_and_ready_endpoints(client: TestClient, monkeypatch):
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    async def mock_ping_ok():
        return True

    monkeypatch.setattr("app.api.v1.system.ping_db", mock_ping_ok)
    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json()["database"] == "connected"


def test_cors_allows_local_vite_ports_in_dev(client: TestClient):
    resp = client.options(
        "/api/v1/repositories",
        headers={
            "Origin": "http://localhost:5174",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5174"


def test_demo_repository_import_tree_and_file_read(client: TestClient):
    create_resp = client.post("/api/v1/repositories", json={"is_demo": True})
    assert create_resp.status_code == 201
    repo = create_resp.json()["data"]
    assert repo["is_demo"] is True

    tree_resp = client.get(f"/api/v1/repositories/{repo['id']}/tree")
    assert tree_resp.status_code == 200
    paths = [n["path"] for n in tree_resp.json()["data"]]
    assert "python_service/pricing.py" in paths

    file_resp = client.get(
        f"/api/v1/repositories/{repo['id']}/file",
        params={"path": "python_service/pricing.py"},
    )
    assert file_resp.status_code == 200
    assert "calculate_discounted_price" in file_resp.json()["data"]["content"]


def test_repository_ownership_isolation(client: TestClient, fake_db):
    other_repo_id = ObjectId()
    fake_db.repositories.docs.append(
        {
            "_id": other_repo_id,
            "user_id": "another-user-id",
            "full_name": "secret/private-repo",
            "owner": "secret",
            "name": "private-repo",
            "repository_url": "https://github.com/secret/private-repo",
            "default_branch": "main",
            "language": "Python",
            "is_demo": False,
        }
    )
    resp = client.get(f"/api/v1/repositories/{other_repo_id}")
    assert resp.status_code == 404


def test_approval_enforcement_stale_detection_and_pr_creation(
    client: TestClient, fake_db, test_user, monkeypatch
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
            "name": "web-api",
            "full_name": "acme/web-api",
            "repository_url": "https://github.com/acme/web-api",
            "default_branch": "main",
            "language": "Python",
            "is_demo": False,
            "created_at": "2026-01-01T00:00:00+00:00",
        }
    )
    fake_db.issues.docs.append(
        {
            "_id": issue_oid,
            "user_id": uid,
            "repository_id": str(repo_oid),
            "title": "Fix off-by-one boundary error",
            "status": "fixing",
        }
    )
    fake_db.fixes.docs.append(
        {
            "_id": fix_oid,
            "user_id": uid,
            "repository_id": str(repo_oid),
            "issue_id": str(issue_oid),
            "session_id": str(session_oid),
            "base_commit_sha": "sha_initial_123",
            "file_path": "app.py",
            "file_sha": "blob_sha_1",
            "original_code": "def f(): return 1\n",
            "modified_code": "def f(): return 2\n",
            "unified_diff": "--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-def f(): return 1\n+def f(): return 2\n",
            "changed_files": [{"path": "app.py", "additions": 1, "deletions": 1}],
            "fix_explanation": "Fix return value",
            "validation_results": {"passed": True, "checks": [], "retry_count": 0, "summary": "OK"},
            "review_results": {"approved": True, "risk_level": "low", "summary": "Looks good"},
            "approval_status": "pending",
            "created_at": "2026-01-01T00:00:00+00:00",
        }
    )

    # 1. PR creation blocked before approval
    pr_before = client.post(f"/api/v1/fixes/{fix_oid}/pull-request")
    assert pr_before.status_code == 403

    # 2. Stale commit SHA detected on approve -> 409
    async def mock_sha_changed(repo, user_id, db):
        return "sha_moved_999"

    monkeypatch.setattr("app.api.v1.fixes.fetch_repo_head_sha", mock_sha_changed)
    stale_resp = client.post(f"/api/v1/fixes/{fix_oid}/approve")
    assert stale_resp.status_code == 409
    assert fake_db.fixes.docs[0]["approval_status"] == "stale"

    # 3. Valid SHA -> approve -> create PR via mocked tool execution
    async def mock_sha_same(repo, user_id, db):
        return "sha_initial_123"

    monkeypatch.setattr("app.api.v1.fixes.fetch_repo_head_sha", mock_sha_same)
    approve_resp = client.post(f"/api/v1/fixes/{fix_oid}/approve")
    assert approve_resp.status_code == 200
    assert approve_resp.json()["data"]["approval_status"] == "approved"

    async def mock_tool_execute(name, args, ctx):
        if name == "check_repository_permissions":
            return {"ok": True, "data": {"can_push": True}}
        if name == "create_branch":
            return {"ok": True, "data": {"ref": f"refs/heads/{args['branch_name']}"}}
        if name == "commit_changes":
            return {"ok": True, "data": {"commit_sha": "new_commit_456"}}
        if name == "create_pull_request":
            return {"ok": True, "data": {"pr_number": 17, "pr_url": "https://github.com/acme/web-api/pull/17"}}
        return {"ok": True, "data": {}}

    monkeypatch.setattr("app.api.v1.fixes.tool_registry.execute", mock_tool_execute)
    pr_resp = client.post(f"/api/v1/fixes/{fix_oid}/pull-request")
    assert pr_resp.status_code == 200
    pr_data = pr_resp.json()["data"]
    assert pr_data["pr_number"] == 17
    assert pr_data["pr_url"] == "https://github.com/acme/web-api/pull/17"
