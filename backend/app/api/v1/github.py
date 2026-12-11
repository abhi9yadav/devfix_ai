from __future__ import annotations

import secrets
import time
from typing import Any, Literal

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel

from app.api.deps import get_current_user, is_demo_user, require_regular_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import (
    create_oauth_state,
    encrypt_token,
    verify_oauth_state_payload,
)
from app.schemas.repository import GitHubConnectionStatus, GitHubRepoSummary
from app.schemas.user import ApiResponse, utcnow
from app.services.audit import log_audit_event
from app.services.github import GitHubAPIError, GitHubService
from app.services.repo_access import ensure_installation_token

router = APIRouter(prefix="/github", tags=["GitHub"])

ALLOWED_RETURN_PATHS = {"/app/repositories", "/app/settings/github"}


class CompleteInstallationRequest(BaseModel):
    installation_id: int
    return_to: str = "/app/repositories"


def _sanitize_return_path(return_to: str | None) -> str:
    if return_to in ALLOWED_RETURN_PATHS:
        return return_to
    return "/app/repositories"


def _format_scopes(conn: dict[str, Any]) -> list[str]:
    if conn.get("auth_type") == "github_app":
        perms = conn.get("permissions") or {}
        if isinstance(perms, dict) and perms:
            return [f"{k}:{v}" for k, v in sorted(perms.items())]
    return list(conn.get("scopes") or [])


def _build_status_payload(conn: dict[str, Any] | None) -> GitHubConnectionStatus:
    settings = get_settings()
    app_configured = settings.github_app_configured
    oauth_configured = settings.github_oauth_configured
    config_error = settings.github_app_config_error if not app_configured else ""
    if not conn:
        return GitHubConnectionStatus(
            connected=False,
            status="disconnected",
            auth_type="none",
            app_configured=app_configured,
            oauth_configured=app_configured or oauth_configured,
            config_error=config_error,
        )

    conn_status = conn.get("status", "connected")
    installation_id = conn.get("installation_id")
    manage_url = (
        f"https://github.com/settings/installations/{installation_id}"
        if installation_id
        else ""
    )
    return GitHubConnectionStatus(
        connected=(conn_status == "connected"),
        status=conn_status,
        auth_type=conn.get("auth_type", "github_app" if installation_id else "oauth"),
        github_username=conn.get("github_username", ""),
        account_type=conn.get("account_type", ""),
        installation_id=installation_id,
        repository_selection=conn.get("repository_selection", ""),
        permissions=conn.get("permissions") if isinstance(conn.get("permissions"), dict) else {},
        scopes=_format_scopes(conn),
        app_configured=app_configured,
        oauth_configured=app_configured or oauth_configured,
        manage_url=manage_url,
        error_message=conn.get("error_message", ""),
        config_error=config_error,
        connected_at=conn.get("created_at"),
    )


async def _persist_verified_installation(
    *,
    db: AsyncIOMotorDatabase,
    gh: GitHubService,
    user_id: str,
    firebase_uid: str,
    installation_id: int,
    installation: dict[str, Any],
    gh_uid: int,
    gh_login: str,
    enc_user_token: str,
    ip_address: str = "",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    inst_token_data = await gh.create_installation_access_token(int(installation_id))
    inst_token = str(inst_token_data["token"])
    inst_repos = await gh.list_installation_repositories(inst_token)

    account = installation.get("account") or {}
    selected_repos = [
        {
            "github_repository_id": int(r["id"]),
            "full_name": str(r["full_name"]),
        }
        for r in inst_repos
        if r.get("id") and r.get("full_name")
    ]
    now = utcnow()
    set_fields = {
        "user_id": user_id,
        "firebase_uid": firebase_uid,
        "auth_type": "github_app",
        "status": "connected",
        "installation_id": int(installation_id),
        "github_user_id": gh_uid,
        "github_username": str(account.get("login") or gh_login),
        "account_type": str(account.get("type") or "User"),
        "repository_selection": str(
            inst_token_data.get("repository_selection")
            or installation.get("repository_selection")
            or "selected"
        ),
        "permissions": inst_token_data.get("permissions")
        or installation.get("permissions")
        or {},
        "selected_repositories": selected_repos,
        "encrypted_installation_token": encrypt_token(inst_token),
        "installation_token_expires_at": inst_token_data.get("expires_at"),
        "error_message": "",
        "updated_at": now,
    }
    if enc_user_token:
        set_fields["encrypted_access_token"] = enc_user_token

    await db.github_connections.update_one(
        {"user_id": user_id},
        {"$set": set_fields, "$setOnInsert": {"created_at": now}},
        upsert=True,
    )
    await log_audit_event(
        user_id=user_id,
        action="github.app_connected",
        resource_type="github_connection",
        resource_id=str(installation_id),
        metadata={
            "repository_selection": set_fields["repository_selection"],
            "repo_count": len(selected_repos),
        },
        ip_address=ip_address,
    )
    saved = await db.github_connections.find_one({"user_id": user_id})
    return saved or set_fields, inst_repos


async def _verify_installation_ownership(
    *,
    gh: GitHubService,
    installation_id: int,
    installation_data: dict[str, Any],
    user_doc: dict[str, Any] | None,
    code: str | None,
) -> tuple[int, str, str]:
    """Verify server-side that the authenticated user owns or has access to installation_id."""
    settings = get_settings()
    account = installation_data.get("account") or {}
    account_id = int(account.get("id", 0))
    account_login = str(account.get("login", ""))

    # Proof A: User-to-Server OAuth code returned by GitHub App installation/OAuth flow
    if code:
        token_data = await gh.exchange_code_for_token(
            code, redirect_uri=settings.resolved_github_setup_url
        )
        user_token = str(token_data.get("access_token") or "")
        if not user_token:
            raise GitHubAPIError("Missing GitHub user access token during ownership verification", 400)
        gh_user = await gh.get_authenticated_user(user_token)
        installations = await gh.list_user_installations(user_token)
        owned_ids = {int(inst["id"]) for inst in installations if inst.get("id") is not None}
        if installation_id not in owned_ids:
            raise GitHubAPIError(
                "Authenticated GitHub user is not authorized for this installation", 403
            )
        return (
            int(gh_user["id"]),
            str(gh_user.get("login") or account_login),
            encrypt_token(user_token),
        )

    # Proof B: Firebase Admin verified GitHub UID matches installation account ID
    verified_gh_uid = user_doc.get("github_uid") if user_doc else None
    if verified_gh_uid and account_id and int(verified_gh_uid) == account_id:
        return int(verified_gh_uid), account_login, ""

    raise GitHubAPIError("GitHub installation ownership verification required", 403)


@router.get("/status", response_model=ApiResponse[GitHubConnectionStatus])
async def github_status(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[GitHubConnectionStatus]:
    if is_demo_user(current_user):
        return ApiResponse(data=_build_status_payload(None))
    conn = await db.github_connections.find_one({"user_id": current_user["id"]})
    return ApiResponse(data=_build_status_payload(conn))


@router.get("/connect")
async def github_connect(
    request: Request,
    return_to: str = Query(default="/app/repositories"),
    mode: Literal["install", "link"] = Query(default="install"),
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    """Initiate independent GitHub App installation or existing-installation linking flow."""
    settings = get_settings()
    if not settings.github_app_configured:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=settings.github_app_config_error or "GitHub App is not configured.",
        )

    gh = GitHubService()
    nonce = secrets.token_urlsafe(16)
    safe_return = _sanitize_return_path(return_to)
    frontend_origin = settings.resolve_frontend_origin(request.headers.get("origin"))
    state = create_oauth_state(
        current_user["id"],
        nonce=nonce,
        purpose=f"{mode}:{safe_return}",
    )
    await db.github_oauth_states.insert_one(
        {
            "user_id": current_user["id"],
            "firebase_uid": current_user.get("firebase_uid", ""),
            "nonce": nonce,
            "return_to": safe_return,
            "frontend_origin": frontend_origin,
            "mode": mode,
            "installation_id": None,
            "expires_at": int(time.time()) + 600,
            "created_at": utcnow(),
        }
    )
    try:
        if mode == "link" and settings.github_oauth_configured:
            url = gh.get_oauth_authorize_url(state)
        else:
            url = gh.get_app_install_url(state)
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return ApiResponse(data={"authorize_url": url, "install_url": url})


@router.get("/callback")
async def github_callback(
    request: Request,
    state: str | None = Query(default=None),
    installation_id: int | None = Query(default=None),
    setup_action: str | None = Query(default=None),
    code: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> RedirectResponse:
    """GitHub App Setup/Callback URL (no Firebase Bearer header required on redirect)."""
    settings = get_settings()
    default_frontend = settings.frontend_url.rstrip("/")

    if error:
        err_code = "access_denied" if error == "access_denied" else error
        return RedirectResponse(f"{default_frontend}/app/repositories?github_error={err_code}")

    # Graceful handling when GitHub Setup URL omits `state` (e.g., direct Configure -> Save)
    if not state:
        if installation_id:
            action = setup_action or "install"
            return RedirectResponse(
                f"{default_frontend}/app/repositories?github_pending_installation={installation_id}&setup_action={action}"
            )
        return RedirectResponse(f"{default_frontend}/app/repositories?github_error=invalid_state")

    payload = verify_oauth_state_payload(state)
    if not payload:
        return RedirectResponse(f"{default_frontend}/app/repositories?github_error=invalid_state")

    user_id = str(payload["uid"])
    nonce = str(payload.get("nonce") or "")
    pending = await db.github_oauth_states.find_one({"nonce": nonce, "user_id": user_id})
    if not pending:
        return RedirectResponse(
            f"{default_frontend}/app/repositories?github_error=state_replayed_or_expired"
        )

    frontend_base = settings.resolve_frontend_origin(pending.get("frontend_origin"))
    return_path = _sanitize_return_path(pending.get("return_to"))
    await db.github_oauth_states.delete_one({"nonce": nonce})

    if setup_action == "request":
        return RedirectResponse(f"{frontend_base}{return_path}?github_error=approval_requested")

    gh = GitHubService()
    target_installation_id = installation_id or pending.get("installation_id")

    try:
        # Mode: Link already-installed GitHub App via OAuth `code` without requiring uninstall
        if not target_installation_id and code:
            token_data = await gh.exchange_code_for_token(
                code, redirect_uri=settings.resolved_github_setup_url
            )
            user_token = str(token_data.get("access_token") or "")
            if not user_token:
                raise GitHubAPIError("Missing GitHub user access token", 400)
            gh_user = await gh.get_authenticated_user(user_token)
            installations = await gh.list_user_installations(user_token)
            active = [inst for inst in installations if not inst.get("suspended_at")]
            if not active:
                # No installation exists yet for this GitHub user -> guide straight into App install
                install_nonce = secrets.token_urlsafe(16)
                install_state = create_oauth_state(
                    user_id, nonce=install_nonce, purpose=f"install:{return_path}"
                )
                await db.github_oauth_states.insert_one(
                    {
                        "user_id": user_id,
                        "firebase_uid": pending.get("firebase_uid", ""),
                        "nonce": install_nonce,
                        "return_to": return_path,
                        "frontend_origin": frontend_base,
                        "mode": "install",
                        "installation_id": None,
                        "expires_at": int(time.time()) + 600,
                        "created_at": utcnow(),
                    }
                )
                return RedirectResponse(gh.get_app_install_url(install_state))

            chosen = active[0]
            chosen_id = int(chosen["id"])
            installation = await gh.get_app_installation(chosen_id)
            await _persist_verified_installation(
                db=db,
                gh=gh,
                user_id=user_id,
                firebase_uid=pending.get("firebase_uid", ""),
                installation_id=chosen_id,
                installation=installation,
                gh_uid=int(gh_user["id"]),
                gh_login=str(gh_user.get("login") or ""),
                enc_user_token=encrypt_token(user_token),
                ip_address=request.client.host if request.client else "",
            )
            return RedirectResponse(f"{frontend_base}{return_path}?github=connected")

        if not target_installation_id:
            return RedirectResponse(
                f"{frontend_base}{return_path}?github_error=missing_installation_id"
            )

        installation = await gh.get_app_installation(int(target_installation_id))
        if installation.get("suspended_at"):
            raise GitHubAPIError("GitHub App installation is suspended", 403)

        user_doc = (
            await db.users.find_one({"_id": ObjectId(user_id)})
            if ObjectId.is_valid(user_id)
            else None
        )

        # If `code` omitted on update/configure and Firebase github_uid isn't proven yet, bounce via OAuth once
        if not code and settings.github_oauth_configured and not (
            user_doc
            and user_doc.get("github_uid")
            and int(user_doc["github_uid"]) == int((installation.get("account") or {}).get("id", 0))
        ):
            verify_nonce = secrets.token_urlsafe(16)
            verify_state = create_oauth_state(
                user_id, nonce=verify_nonce, purpose=f"verify_install:{target_installation_id}"
            )
            await db.github_oauth_states.insert_one(
                {
                    "user_id": user_id,
                    "firebase_uid": (user_doc or {}).get("firebase_uid", ""),
                    "nonce": verify_nonce,
                    "return_to": return_path,
                    "frontend_origin": frontend_base,
                    "mode": "verify",
                    "installation_id": int(target_installation_id),
                    "expires_at": int(time.time()) + 600,
                    "created_at": utcnow(),
                }
            )
            return RedirectResponse(gh.get_oauth_authorize_url(verify_state))

        gh_uid, gh_login, enc_user_token = await _verify_installation_ownership(
            gh=gh,
            installation_id=int(target_installation_id),
            installation_data=installation,
            user_doc=user_doc,
            code=code,
        )

        await _persist_verified_installation(
            db=db,
            gh=gh,
            user_id=user_id,
            firebase_uid=(user_doc or {}).get("firebase_uid", ""),
            installation_id=int(target_installation_id),
            installation=installation,
            gh_uid=gh_uid,
            gh_login=gh_login,
            enc_user_token=enc_user_token,
            ip_address=request.client.host if request.client else "",
        )
    except GitHubAPIError as exc:
        err_key = (
            "ownership_verification_failed"
            if exc.status_code == 403
            else f"github_{exc.status_code}"
        )
        return RedirectResponse(f"{frontend_base}{return_path}?github_error={err_key}")

    return RedirectResponse(f"{frontend_base}{return_path}?github=connected")


@router.post("/complete-installation")
async def complete_pending_installation(
    payload: CompleteInstallationRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """Verify and associate an installation_id returned without `state` for an authenticated Firebase user."""
    settings = get_settings()
    if not settings.github_app_configured:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=settings.github_app_config_error or "GitHub App is not configured.",
        )

    gh = GitHubService()
    try:
        installation = await gh.get_app_installation(int(payload.installation_id))
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    if installation.get("suspended_at"):
        raise HTTPException(status_code=403, detail="GitHub App installation is suspended.")

    account = installation.get("account") or {}
    account_id = int(account.get("id", 0))
    verified_gh_uid = current_user.get("github_uid")

    if verified_gh_uid and account_id and int(verified_gh_uid) == account_id:
        conn, _ = await _persist_verified_installation(
            db=db,
            gh=gh,
            user_id=current_user["id"],
            firebase_uid=current_user.get("firebase_uid", ""),
            installation_id=int(payload.installation_id),
            installation=installation,
            gh_uid=int(verified_gh_uid),
            gh_login=str(account.get("login") or ""),
            enc_user_token="",
            ip_address=request.client.host if request.client else "",
        )
        return ApiResponse(data={"connected": True, "status": _build_status_payload(conn).model_dump()})

    # Otherwise require OAuth identity check so installation_id from URL params is never trusted blindly
    if settings.github_oauth_configured:
        verify_nonce = secrets.token_urlsafe(16)
        safe_return = _sanitize_return_path(payload.return_to)
        frontend_origin = settings.resolve_frontend_origin(request.headers.get("origin"))
        verify_state = create_oauth_state(
            current_user["id"],
            nonce=verify_nonce,
            purpose=f"verify_install:{payload.installation_id}",
        )
        await db.github_oauth_states.insert_one(
            {
                "user_id": current_user["id"],
                "firebase_uid": current_user.get("firebase_uid", ""),
                "nonce": verify_nonce,
                "return_to": safe_return,
                "frontend_origin": frontend_origin,
                "mode": "verify",
                "installation_id": int(payload.installation_id),
                "expires_at": int(time.time()) + 600,
                "created_at": utcnow(),
            }
        )
        return ApiResponse(
            data={
                "connected": False,
                "requires_oauth_verification": True,
                "authorize_url": gh.get_oauth_authorize_url(verify_state),
            }
        )

    raise HTTPException(
        status_code=403,
        detail="Could not verify installation ownership. Enable GitHub OAuth credentials or sign in with the matching GitHub account.",
    )


@router.post("/link-existing")
async def link_existing_installation(
    request: Request,
    return_to: str = Query(default="/app/repositories"),
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """Detect and link a user's already-installed GitHub App installation without uninstalling."""
    settings = get_settings()
    if not settings.github_app_configured:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=settings.github_app_config_error or "GitHub App is not configured.",
        )

    gh = GitHubService()
    verified_gh_uid = current_user.get("github_uid")

    if verified_gh_uid:
        try:
            installations = await gh.list_app_installations()
        except GitHubAPIError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        for inst in installations:
            if inst.get("suspended_at"):
                continue
            acc = inst.get("account") or {}
            if acc.get("id") and int(acc["id"]) == int(verified_gh_uid):
                conn, _ = await _persist_verified_installation(
                    db=db,
                    gh=gh,
                    user_id=current_user["id"],
                    firebase_uid=current_user.get("firebase_uid", ""),
                    installation_id=int(inst["id"]),
                    installation=inst,
                    gh_uid=int(verified_gh_uid),
                    gh_login=str(acc.get("login") or ""),
                    enc_user_token="",
                    ip_address=request.client.host if request.client else "",
                )
                return ApiResponse(
                    data={
                        "linked": True,
                        "status": _build_status_payload(conn).model_dump(),
                    }
                )

    # For Google-signed users or Organization installations, verify ownership via GitHub App OAuth
    nonce = secrets.token_urlsafe(16)
    safe_return = _sanitize_return_path(return_to)
    frontend_origin = settings.resolve_frontend_origin(request.headers.get("origin"))
    state = create_oauth_state(
        current_user["id"], nonce=nonce, purpose=f"link:{safe_return}"
    )
    await db.github_oauth_states.insert_one(
        {
            "user_id": current_user["id"],
            "firebase_uid": current_user.get("firebase_uid", ""),
            "nonce": nonce,
            "return_to": safe_return,
            "frontend_origin": frontend_origin,
            "mode": "link",
            "installation_id": None,
            "expires_at": int(time.time()) + 600,
            "created_at": utcnow(),
        }
    )

    if settings.github_oauth_configured:
        return ApiResponse(
            data={
                "linked": False,
                "authorize_url": gh.get_oauth_authorize_url(state),
            }
        )

    return ApiResponse(
        data={
            "linked": False,
            "install_url": gh.get_app_install_url(state),
        }
    )


@router.post("/refresh", response_model=ApiResponse[GitHubConnectionStatus])
async def refresh_github_connection(
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[GitHubConnectionStatus]:
    """Re-verify GitHub App installation status and repository selection."""
    conn = await db.github_connections.find_one({"user_id": current_user["id"]})
    if not conn or not conn.get("installation_id"):
        return ApiResponse(data=_build_status_payload(conn))

    gh = GitHubService()
    installation_id = int(conn["installation_id"])
    try:
        installation = await gh.get_app_installation(installation_id)
        if installation.get("suspended_at"):
            await db.github_connections.update_one(
                {"user_id": current_user["id"]},
                {
                    "$set": {
                        "status": "suspended",
                        "encrypted_installation_token": None,
                        "installation_token_expires_at": None,
                        "error_message": "GitHub App installation is suspended",
                        "updated_at": utcnow(),
                    }
                },
            )
            updated = await db.github_connections.find_one({"user_id": current_user["id"]})
            return ApiResponse(data=_build_status_payload(updated))

        token, _ = await ensure_installation_token(current_user["id"], db, raise_on_revoked=False)
        selected_repos = conn.get("selected_repositories", [])
        if token:
            repos = await gh.list_installation_repositories(token)
            selected_repos = [
                {"github_repository_id": int(r["id"]), "full_name": str(r["full_name"])}
                for r in repos
                if r.get("id") and r.get("full_name")
            ]
        await db.github_connections.update_one(
            {"user_id": current_user["id"]},
            {
                "$set": {
                    "status": "connected",
                    "repository_selection": str(
                        installation.get("repository_selection") or conn.get("repository_selection") or "selected"
                    ),
                    "permissions": installation.get("permissions") or conn.get("permissions") or {},
                    "selected_repositories": selected_repos,
                    "error_message": "",
                    "updated_at": utcnow(),
                }
            },
        )
    except GitHubAPIError as exc:
        if exc.status_code in (403, 404, 410):
            await db.github_connections.update_one(
                {"user_id": current_user["id"]},
                {
                    "$set": {
                        "status": "revoked",
                        "encrypted_installation_token": None,
                        "installation_token_expires_at": None,
                        "error_message": "GitHub App installation was uninstalled or revoked.",
                        "updated_at": utcnow(),
                    }
                },
            )
        else:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    updated = await db.github_connections.find_one({"user_id": current_user["id"]})
    return ApiResponse(data=_build_status_payload(updated))


@router.get("/repositories", response_model=ApiResponse[list[GitHubRepoSummary]])
async def list_github_repositories(
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[GitHubRepoSummary]]:
    """List repositories authorized under the user's verified GitHub App installation."""
    gh = GitHubService()
    try:
        token, conn = await ensure_installation_token(
            current_user["id"], db, raise_on_revoked=True
        )
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    if not token or not conn:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GitHub App is not connected. Install or link your GitHub App to browse repositories.",
        )

    try:
        if conn.get("installation_id"):
            repos = await gh.list_installation_repositories(token)
            selected_repos = [
                {"github_repository_id": int(r["id"]), "full_name": str(r["full_name"])}
                for r in repos
                if r.get("id") and r.get("full_name")
            ]
            await db.github_connections.update_one(
                {"user_id": current_user["id"]},
                {"$set": {"selected_repositories": selected_repos, "updated_at": utcnow()}},
            )
        else:
            repos = await gh.list_user_repositories(token)
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    installation_id = conn.get("installation_id")
    summaries = [
        GitHubRepoSummary(
            github_repository_id=r["id"],
            name=r["name"],
            owner=r["owner"]["login"],
            full_name=r["full_name"],
            repository_url=r["html_url"],
            default_branch=r.get("default_branch", "main"),
            language=r.get("language"),
            private=bool(r.get("private", False)),
            description=r.get("description"),
            permissions={
                k: bool(v)
                for k, v in (r.get("permissions") or {}).items()
                if isinstance(v, bool)
            },
            installation_id=installation_id,
        )
        for r in repos
    ]
    return ApiResponse(data=summaries)


@router.delete("/connection", response_model=ApiResponse[dict[str, bool]])
async def disconnect_github(
    request: Request,
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    await db.github_connections.delete_one({"user_id": current_user["id"]})
    await db.github_oauth_states.delete_many({"user_id": current_user["id"]})
    await log_audit_event(
        user_id=current_user["id"],
        action="github.disconnected",
        resource_type="github_connection",
        ip_address=request.client.host if request.client else "",
    )
    return ApiResponse(data={"disconnected": True})
