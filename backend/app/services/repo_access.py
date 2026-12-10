from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.security import decrypt_token, encrypt_token
from app.schemas.user import serialize_doc, utcnow
from app.services.audit import log_audit_event
from app.services.github import DemoRepositoryReader, GitHubAPIError, GitHubService


def _parse_iso_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError:
        return None


def _is_repo_in_connection(conn: dict[str, Any], repo: dict[str, Any] | None) -> bool:
    if not repo:
        return True
    if conn.get("auth_type") != "github_app":
        return True
    if conn.get("repository_selection") == "all":
        conn_owner = str(conn.get("github_username") or "").lower()
        repo_owner = str(repo.get("owner") or "").lower()
        if conn_owner and repo_owner and conn_owner == repo_owner:
            return True
    repo_full = str(repo.get("full_name") or "").lower()
    repo_gh_id = repo.get("github_repository_id")
    selected = conn.get("selected_repositories") or []
    for item in selected:
        if isinstance(item, dict):
            if repo_gh_id and item.get("github_repository_id") == repo_gh_id:
                return True
            if repo_full and str(item.get("full_name") or "").lower() == repo_full:
                return True
        elif isinstance(item, str) and repo_full and item.lower() == repo_full:
            return True
    return False


async def get_user_github_connection(
    user_id: str, db: AsyncIOMotorDatabase
) -> dict[str, Any] | None:
    return await db.github_connections.find_one({"user_id": user_id})


async def ensure_installation_token(
    user_id: str,
    db: AsyncIOMotorDatabase,
    *,
    raise_on_revoked: bool = False,
) -> tuple[str | None, dict[str, Any] | None]:
    """Return a fresh short-lived GitHub App installation token (or legacy fallback) for user."""
    conn = await get_user_github_connection(user_id, db)
    if not conn:
        return None, None

    conn_status = conn.get("status", "connected")
    if conn_status in ("revoked", "suspended"):
        if raise_on_revoked:
            raise GitHubAPIError(
                f"GitHub App installation is {conn_status}. Please reconnect your GitHub App.",
                401,
            )
        return None, conn

    installation_id = conn.get("installation_id")
    if installation_id:
        cached_enc = conn.get("encrypted_installation_token")
        expires_at = _parse_iso_dt(conn.get("installation_token_expires_at"))
        if cached_enc and expires_at and expires_at > datetime.now(UTC) + timedelta(minutes=3):
            try:
                return decrypt_token(cached_enc), conn
            except ValueError:
                pass

        gh = GitHubService()
        try:
            token_data = await gh.create_installation_access_token(int(installation_id))
        except GitHubAPIError as exc:
            if exc.status_code in (403, 404, 410, 422):
                new_status = "suspended" if exc.status_code == 403 else "revoked"
                await db.github_connections.update_one(
                    {"user_id": user_id},
                    {
                        "$set": {
                            "status": new_status,
                            "encrypted_installation_token": None,
                            "installation_token_expires_at": None,
                            "error_message": str(exc),
                            "updated_at": utcnow(),
                        }
                    },
                )
                await log_audit_event(
                    user_id=user_id,
                    action=f"github.installation_{new_status}",
                    resource_type="github_connection",
                    resource_id=str(installation_id),
                )
                if raise_on_revoked:
                    raise GitHubAPIError(
                        "GitHub App installation was revoked or uninstalled. Please reconnect GitHub.",
                        401,
                    ) from exc
                return None, conn
            raise

        plain_token = str(token_data["token"])
        now = utcnow()
        await db.github_connections.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "status": "connected",
                    "encrypted_installation_token": encrypt_token(plain_token),
                    "installation_token_expires_at": token_data.get("expires_at"),
                    "permissions": token_data.get("permissions", conn.get("permissions", {})),
                    "repository_selection": token_data.get(
                        "repository_selection", conn.get("repository_selection", "selected")
                    ),
                    "error_message": "",
                    "updated_at": now,
                }
            },
        )
        conn["permissions"] = token_data.get("permissions", conn.get("permissions", {}))
        conn["repository_selection"] = token_data.get(
            "repository_selection", conn.get("repository_selection", "selected")
        )
        return plain_token, conn

    # Legacy fallback for mocked tests or pre-migration OAuth test fixtures
    encrypted = conn.get("encrypted_access_token")
    if encrypted:
        return decrypt_token(encrypted), conn
    return None, conn


async def get_user_github_token(
    user_id: str,
    db: AsyncIOMotorDatabase,
    repo: dict[str, Any] | None = None,
    *,
    require_repo_access: bool = False,
) -> str | None:
    token, conn = await ensure_installation_token(
        user_id, db, raise_on_revoked=require_repo_access
    )
    if not token or not conn:
        return None
    if repo and conn.get("auth_type") == "github_app" and not _is_repo_in_connection(conn, repo):
        if require_repo_access:
            raise GitHubAPIError(
                f"GitHub App is not installed on {repo.get('full_name')}. Update repository selection on GitHub.",
                403,
            )
        return None
    return token


async def check_repo_write_access(
    user_id: str, repo: dict[str, Any], db: AsyncIOMotorDatabase
) -> dict[str, Any]:
    """Verify active GitHub App installation, repository selection, and write permissions."""
    if repo.get("is_demo"):
        return {
            "can_push": False,
            "is_demo": True,
            "read_only": True,
            "reason": "Demo repository is read-only. Connect a GitHub repository to open PRs.",
        }
    conn = await get_user_github_connection(user_id, db)
    if not conn:
        return {
            "can_push": False,
            "is_demo": False,
            "read_only": True,
            "reason": "GitHub App is not connected. Connect GitHub in Settings or Connect Repository.",
        }
    try:
        token = await get_user_github_token(user_id, db, repo=repo, require_repo_access=True)
    except GitHubAPIError as exc:
        return {
            "can_push": False,
            "is_demo": False,
            "read_only": True,
            "reason": str(exc),
        }
    if not token:
        return {
            "can_push": False,
            "is_demo": False,
            "read_only": True,
            "reason": "GitHub App installation token unavailable. Please reconnect GitHub.",
        }

    gh = GitHubService()
    try:
        perms = await gh.check_write_permission(repo["owner"], repo["name"], token)
    except GitHubAPIError as exc:
        return {
            "can_push": False,
            "is_demo": False,
            "read_only": True,
            "reason": str(exc),
        }

    if conn.get("auth_type") == "github_app":
        app_perms = conn.get("permissions") or {}
        has_contents_write = app_perms.get("contents") == "write"
        has_pr_write = app_perms.get("pull_requests") == "write"
        repo_perms = perms.get("permissions") or {}
        # If GitHub returns repo-level permissions dict, respect it; also require GitHub App permissions
        repo_allows = repo_perms.get("push", True) if repo_perms else True
        can_push = bool(has_contents_write and has_pr_write and repo_allows)
        reason = (
            ""
            if can_push
            else "GitHub App installation lacks Contents:Write and Pull Requests:Write permissions."
        )
        return {
            "can_push": can_push,
            "is_demo": False,
            "read_only": not can_push,
            "permissions": app_perms,
            "default_branch": perms.get("default_branch", repo.get("default_branch", "main")),
            "reason": reason,
        }

    return {**perms, "is_demo": False, "read_only": not perms.get("can_push", False)}


async def get_owned_repository(
    repo_id: str, user_id: str, db: AsyncIOMotorDatabase
) -> dict[str, Any]:
    if not ObjectId.is_valid(repo_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")
    doc = await db.repositories.find_one({"_id": ObjectId(repo_id), "user_id": user_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")
    return serialize_doc(doc)  # type: ignore[return-value]


async def fetch_repo_tree(
    repo: dict[str, Any], user_id: str, db: AsyncIOMotorDatabase, ref: str | None = None
) -> list[dict[str, Any]]:
    if repo.get("is_demo"):
        return DemoRepositoryReader().get_tree()
    token = await get_user_github_token(user_id, db, repo=repo, require_repo_access=False)
    gh = GitHubService()
    return await gh.get_tree(repo["owner"], repo["name"], ref or repo["default_branch"], token=token)


async def fetch_repo_file(
    repo: dict[str, Any],
    file_path: str,
    user_id: str,
    db: AsyncIOMotorDatabase,
    redact: bool = True,
    ref: str | None = None,
) -> dict[str, Any]:
    if repo.get("is_demo"):
        return DemoRepositoryReader().get_file_content(file_path)
    token = await get_user_github_token(user_id, db, repo=repo, require_repo_access=False)
    gh = GitHubService()
    return await gh.get_file_content(
        repo["owner"],
        repo["name"],
        file_path,
        ref=ref or repo["default_branch"],
        token=token,
        redact=redact,
    )


async def fetch_repo_head_sha(
    repo: dict[str, Any], user_id: str, db: AsyncIOMotorDatabase
) -> str:
    if repo.get("is_demo"):
        return "demo-base-sha-0001"
    token = await get_user_github_token(user_id, db, repo=repo, require_repo_access=False)
    gh = GitHubService()
    return await gh.get_branch_head_sha(
        repo["owner"], repo["name"], repo["default_branch"], token=token
    )
