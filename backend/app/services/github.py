from __future__ import annotations

import base64
import hashlib
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

import httpx
import jwt

from app.core.config import BACKEND_DIR, ROOT_DIR, get_settings
from app.core.security import is_sensitive_file, redact_secrets, sanitize_repo_path

GITHUB_API_BASE = "https://api.github.com"
GITHUB_OAUTH_AUTHORIZE = "https://github.com/login/oauth/authorize"
GITHUB_OAUTH_TOKEN = "https://github.com/login/oauth/access_token"

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg", ".pdf",
    ".zip", ".tar", ".gz", ".woff", ".woff2", ".ttf", ".eot", ".mp4",
    ".exe", ".dll", ".so", ".dylib", ".pyc", ".lock",
}


def infer_language_from_path(file_path: str) -> str:
    lower = file_path.lower()
    if lower.endswith(".py"):
        return "python"
    if lower.endswith((".ts", ".tsx")):
        return "typescript"
    if lower.endswith((".js", ".jsx", ".mjs")):
        return "javascript"
    if lower.endswith(".json"):
        return "json"
    if lower.endswith(".md"):
        return "markdown"
    if lower.endswith((".yml", ".yaml")):
        return "yaml"
    return "plaintext"


def _is_binary_path(path: str) -> bool:
    return Path(path).suffix.lower() in BINARY_EXTENSIONS


class GitHubAPIError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


class GitHubService:
    """Async GitHub REST API v3 client with timeouts and safety checks."""

    def __init__(self, timeout_seconds: float = 15.0) -> None:
        self.timeout = timeout_seconds

    def _headers(self, token: str | None = None) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "DevFix-AI-Agent/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _app_headers(self) -> dict[str, str]:
        return {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.generate_app_jwt()}",
            "User-Agent": "DevFix-AI-Agent/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def generate_app_jwt(self) -> str:
        settings = get_settings()
        private_key = settings.resolved_github_app_private_key
        app_id = settings.github_app_id.strip()
        if not app_id or not private_key:
            raise GitHubAPIError("GitHub App credentials (GITHUB_APP_ID / GITHUB_APP_PRIVATE_KEY) are missing", 501)
        now = int(time.time())
        payload = {
            "iat": now - 60,
            "exp": now + 540,
            "iss": app_id,
        }
        try:
            encoded = jwt.encode(payload, private_key, algorithm="RS256")
            return encoded.decode("utf-8") if isinstance(encoded, bytes) else str(encoded)
        except Exception as exc:
            raise GitHubAPIError(f"Failed to sign GitHub App JWT: {exc}", 500) from exc

    def get_app_install_url(self, state: str) -> str:
        settings = get_settings()
        slug = settings.github_app_slug.strip()
        if not settings.github_app_configured or not slug:
            raise GitHubAPIError(
                "GitHub App is not configured (set GITHUB_APP_ID, GITHUB_APP_SLUG, and GITHUB_APP_PRIVATE_KEY)",
                501,
            )
        return f"https://github.com/apps/{quote(slug)}/installations/new?state={quote(state, safe='')}"

    def get_oauth_authorize_url(self, state: str) -> str:
        settings = get_settings()
        if not settings.github_client_id:
            raise GitHubAPIError("GitHub App OAuth client is not configured on the server", 501)
        params = urlencode(
            {
                "client_id": settings.github_client_id,
                "redirect_uri": settings.resolved_github_setup_url,
                "state": state,
            }
        )
        return f"{GITHUB_OAUTH_AUTHORIZE}?{params}"

    async def exchange_code_for_token(self, code: str, redirect_uri: str | None = None) -> dict[str, Any]:
        settings = get_settings()
        if not settings.github_client_id or not settings.github_client_secret:
            raise GitHubAPIError("GitHub App client credentials missing", 501)
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                GITHUB_OAUTH_TOKEN,
                headers={"Accept": "application/json"},
                data={
                    "client_id": settings.github_client_id,
                    "client_secret": settings.github_client_secret,
                    "code": code,
                    "redirect_uri": redirect_uri or settings.resolved_github_setup_url,
                },
            )
            data = resp.json()
            if resp.status_code >= 400 or "error" in data:
                raise GitHubAPIError(
                    data.get("error_description") or data.get("error") or "GitHub code exchange failed",
                    400,
                )
            return data

    async def _app_request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{GITHUB_API_BASE}{path}"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.request(
                method,
                url,
                headers=self._app_headers(),
                json=json_body,
                params=params,
            )
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("message", resp.text)
            except Exception:
                detail = resp.text
            raise GitHubAPIError(f"GitHub App API error ({resp.status_code}): {detail}", resp.status_code)
        return resp.json()

    async def get_app_installation(self, installation_id: int) -> dict[str, Any]:
        return await self._app_request("GET", f"/app/installations/{installation_id}")

    async def list_app_installations(self) -> list[dict[str, Any]]:
        data = await self._app_request("GET", "/app/installations", params={"per_page": 100})
        return list(data) if isinstance(data, list) else []

    async def create_installation_access_token(self, installation_id: int) -> dict[str, Any]:
        return await self._app_request("POST", f"/app/installations/{installation_id}/access_tokens")

    async def list_user_installations(self, user_access_token: str) -> list[dict[str, Any]]:
        data = await self._request(
            "GET",
            "/user/installations",
            token=user_access_token,
            params={"per_page": 100},
        )
        return list(data.get("installations", []))

    async def list_installation_repositories(self, installation_token: str) -> list[dict[str, Any]]:
        data = await self._request(
            "GET",
            "/installation/repositories",
            token=installation_token,
            params={"per_page": 100},
        )
        return list(data.get("repositories", []))

    async def _request(
        self,
        method: str,
        path: str,
        token: str | None = None,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{GITHUB_API_BASE}{path}"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.request(
                method,
                url,
                headers=self._headers(token),
                json=json_body,
                params=params,
            )
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("message", resp.text)
            except Exception:
                detail = resp.text
            raise GitHubAPIError(f"GitHub API error ({resp.status_code}): {detail}", resp.status_code)
        return resp.json()

    async def get_authenticated_user(self, token: str) -> dict[str, Any]:
        return await self._request("GET", "/user", token=token)

    async def list_user_repositories(self, token: str) -> list[dict[str, Any]]:
        return await self._request(
            "GET",
            "/user/repos",
            token=token,
            params={"sort": "updated", "per_page": 50, "affiliation": "owner,collaborator"},
        )

    async def get_repository(self, owner: str, repo: str, token: str | None = None) -> dict[str, Any]:
        return await self._request("GET", f"/repos/{owner}/{repo}", token=token)

    async def get_branch_head_sha(
        self, owner: str, repo: str, branch: str, token: str | None = None
    ) -> str:
        data = await self._request("GET", f"/repos/{owner}/{repo}/git/ref/heads/{branch}", token=token)
        return str(data["object"]["sha"])

    async def list_branches(
        self, owner: str, repo: str, token: str | None = None
    ) -> list[str]:
        data = await self._request(
            "GET", f"/repos/{owner}/{repo}/branches", token=token, params={"per_page": 30}
        )
        return [str(b["name"]) for b in data if isinstance(b, dict) and b.get("name")]

    async def get_tree(
        self, owner: str, repo: str, branch: str, token: str | None = None
    ) -> list[dict[str, Any]]:
        data = await self._request(
            "GET",
            f"/repos/{owner}/{repo}/git/trees/{branch}",
            token=token,
            params={"recursive": "1"},
        )
        nodes: list[dict[str, Any]] = []
        for item in data.get("tree", []):
            path = item.get("path", "")
            if not path or is_sensitive_file(path) or _is_binary_path(path):
                continue
            node_type = item.get("type", "blob")
            if node_type not in ("blob", "tree"):
                continue
            nodes.append(
                {
                    "path": path,
                    "name": Path(path).name,
                    "type": node_type,
                    "size": item.get("size"),
                }
            )
        return nodes

    async def get_file_content(
        self,
        owner: str,
        repo: str,
        file_path: str,
        ref: str | None = None,
        token: str | None = None,
        redact: bool = True,
    ) -> dict[str, Any]:
        clean_path = sanitize_repo_path(file_path)
        settings = get_settings()
        params = {"ref": ref} if ref else None
        data = await self._request(
            "GET",
            f"/repos/{owner}/{repo}/contents/{clean_path}",
            token=token,
            params=params,
        )
        if isinstance(data, list):
            raise GitHubAPIError("Requested path is a directory, not a file", 400)
        size = int(data.get("size", 0))
        if size > settings.max_file_size_bytes:
            raise GitHubAPIError(
                f"File exceeds maximum size limit ({settings.max_file_size_bytes} bytes)", 413
            )
        raw_b64 = data.get("content", "")
        content = base64.b64decode(raw_b64).decode("utf-8", errors="replace")
        redacted_count = 0
        if redact:
            content, redacted_count = redact_secrets(content)
        return {
            "path": clean_path,
            "content": content,
            "size": len(content.encode("utf-8")),
            "sha": str(data.get("sha", "")),
            "language": infer_language_from_path(clean_path),
            "redacted_secrets": redacted_count,
        }

    async def check_write_permission(self, owner: str, repo: str, token: str) -> dict[str, Any]:
        data = await self.get_repository(owner, repo, token=token)
        perms = data.get("permissions", {})
        can_push = bool(perms.get("push") or perms.get("admin") or perms.get("maintain"))
        return {
            "can_push": can_push,
            "permissions": perms,
            "default_branch": data.get("default_branch", "main"),
        }

    async def create_branch(
        self,
        owner: str,
        repo: str,
        new_branch: str,
        base_sha: str,
        token: str,
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/repos/{owner}/{repo}/git/refs",
            token=token,
            json_body={"ref": f"refs/heads/{new_branch}", "sha": base_sha},
        )

    async def commit_file(
        self,
        owner: str,
        repo: str,
        branch: str,
        file_path: str,
        new_content: str,
        message: str,
        file_sha: str,
        token: str,
        default_branch: str = "main",
    ) -> dict[str, Any]:
        if branch in ("main", "master", default_branch):
            raise GitHubAPIError("Direct commits to the default branch are strictly prohibited", 403)
        clean_path = sanitize_repo_path(file_path)
        encoded = base64.b64encode(new_content.encode("utf-8")).decode("utf-8")
        return await self._request(
            "PUT",
            f"/repos/{owner}/{repo}/contents/{clean_path}",
            token=token,
            json_body={
                "message": message,
                "content": encoded,
                "sha": file_sha,
                "branch": branch,
            },
        )

    async def create_pull_request(
        self,
        owner: str,
        repo: str,
        title: str,
        body: str,
        head_branch: str,
        base_branch: str,
        token: str,
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/repos/{owner}/{repo}/pulls",
            token=token,
            json_body={
                "title": title,
                "body": body,
                "head": head_branch,
                "base": base_branch,
            },
        )


class DemoRepositoryReader:
    """Reads files from the bundled local demo-repository for safe read-only exploration."""

    def __init__(self, base_dir: Path | None = None) -> None:
        if base_dir is not None:
            self.base_dir = base_dir.resolve()
        elif (ROOT_DIR / "demo-repository").exists():
            self.base_dir = (ROOT_DIR / "demo-repository").resolve()
        else:
            self.base_dir = (BACKEND_DIR / "demo-repository").resolve()

    def get_tree(self) -> list[dict[str, Any]]:
        if not self.base_dir.exists():
            return []
        nodes: list[dict[str, Any]] = []
        for item in sorted(self.base_dir.rglob("*")):
            rel = item.relative_to(self.base_dir).as_posix()
            if is_sensitive_file(rel) or _is_binary_path(rel):
                continue
            if item.is_dir():
                nodes.append({"path": rel, "name": item.name, "type": "tree", "size": None})
            elif item.is_file():
                nodes.append(
                    {"path": rel, "name": item.name, "type": "blob", "size": item.stat().st_size}
                )
        return nodes

    def get_file_content(self, file_path: str) -> dict[str, Any]:
        clean_path = sanitize_repo_path(file_path)
        target = (self.base_dir / clean_path).resolve()
        if not str(target).startswith(str(self.base_dir)) or not target.is_file():
            raise GitHubAPIError(f"Demo file '{clean_path}' not found", 404)
        raw = target.read_text(encoding="utf-8", errors="replace")
        content, redacted_count = redact_secrets(raw)
        sha = hashlib.sha1(raw.encode("utf-8")).hexdigest()
        return {
            "path": clean_path,
            "content": content,
            "size": len(content.encode("utf-8")),
            "sha": sha,
            "language": infer_language_from_path(clean_path),
            "redacted_secrets": redacted_count,
        }
