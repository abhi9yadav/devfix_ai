from __future__ import annotations

from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.api.deps import get_current_user, is_demo_user
from app.core.database import get_db
from app.core.security import validate_github_repo_url
from app.schemas.agent import FixOut, ScanOut
from app.schemas.repository import (
    RepoFileContent,
    RepositoryCreate,
    RepositoryOut,
    RepoTreeNode,
)
from app.schemas.user import ApiResponse, serialize_doc, utcnow
from app.services.audit import log_audit_event
from app.services.demo_service import demo_expiry_for_user
from app.services.github import GitHubAPIError, GitHubService
from app.services.repo_access import (
    check_repo_write_access,
    fetch_repo_file,
    fetch_repo_tree,
    get_owned_repository,
    get_user_github_connection,
    get_user_github_token,
)

router = APIRouter(prefix="/repositories", tags=["Repositories"])


async def _enrich_repo_stats(repo_doc: dict[str, Any], db: AsyncIOMotorDatabase) -> RepositoryOut:
    serialized = serialize_doc(repo_doc) or {}
    repo_id = serialized["id"]
    open_count = await db.issues.count_documents({"repository_id": repo_id, "status": "open"})
    latest_scan = await db.scans.find_one(
        {"repository_id": repo_id}, sort=[("started_at", -1)]
    )
    serialized["open_issues_count"] = open_count
    serialized["last_scan_status"] = latest_scan.get("status") if latest_scan else None
    return RepositoryOut(**serialized)


@router.post("", response_model=ApiResponse[RepositoryOut], status_code=status.HTTP_201_CREATED)
async def connect_repository(
    payload: RepositoryCreate,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[RepositoryOut]:
    uid = current_user["id"]
    now = utcnow()

    if payload.is_demo:
        full_name = "devfix-demo/sample-buggy-app"
        existing = await db.repositories.find_one({"user_id": uid, "full_name": full_name})
        if existing:
            return ApiResponse(data=await _enrich_repo_stats(existing, db))
        exp = demo_expiry_for_user(current_user)
        doc: dict[str, Any] = {
            "user_id": uid,
            "github_repository_id": None,
            "name": "sample-buggy-app",
            "owner": "devfix-demo",
            "full_name": full_name,
            "repository_url": "https://github.com/devfix-demo/sample-buggy-app",
            "default_branch": "main",
            "language": "Python / TypeScript",
            "is_demo": True,
            "last_scan_at": None,
            "created_at": now,
        }
        if exp is not None:
            doc["expires_at"] = exp
        res = await db.repositories.insert_one(doc)
        doc["_id"] = res.inserted_id
        await log_audit_event(
            user_id=uid,
            action="repository.demo_imported",
            resource_type="repository",
            resource_id=str(res.inserted_id),
            ip_address=request.client.host if request.client else "",
        )
        return ApiResponse(data=await _enrich_repo_stats(doc, db))

    if is_demo_user(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo sessions can only explore the bundled demo repository. Create a permanent account to connect GitHub repositories.",
        )

    if not payload.repository_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide repository_url or set is_demo=true",
        )

    try:
        owner, repo_name, normalized_url = validate_github_repo_url(payload.repository_url)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    candidate_repo = {
        "owner": owner,
        "name": repo_name,
        "full_name": f"{owner}/{repo_name}",
    }
    token = await get_user_github_token(uid, db, repo=candidate_repo, require_repo_access=False)
    conn = await get_user_github_connection(uid, db)
    gh = GitHubService()
    try:
        gh_repo = await gh.get_repository(owner, repo_name, token=token)
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    full_name = gh_repo["full_name"]
    existing = await db.repositories.find_one({"user_id": uid, "full_name": full_name})
    if existing:
        return ApiResponse(data=await _enrich_repo_stats(existing, db))

    doc = {
        "user_id": uid,
        "github_repository_id": gh_repo["id"],
        "installation_id": conn.get("installation_id") if (conn and token) else None,
        "name": gh_repo["name"],
        "owner": gh_repo["owner"]["login"],
        "full_name": full_name,
        "repository_url": normalized_url,
        "default_branch": gh_repo.get("default_branch", "main"),
        "language": gh_repo.get("language") or "Unknown",
        "private": bool(gh_repo.get("private", False)),
        "is_demo": False,
        "last_scan_at": None,
        "created_at": now,
    }
    res = await db.repositories.insert_one(doc)
    doc["_id"] = res.inserted_id
    await log_audit_event(
        user_id=uid,
        action="repository.connected",
        resource_type="repository",
        resource_id=str(res.inserted_id),
        metadata={"full_name": full_name},
        ip_address=request.client.host if request.client else "",
    )
    return ApiResponse(data=await _enrich_repo_stats(doc, db))


@router.get("", response_model=ApiResponse[list[RepositoryOut]])
async def list_repositories(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[RepositoryOut]]:
    cursor = db.repositories.find({"user_id": current_user["id"]}).sort("created_at", -1)
    docs = await cursor.to_list(length=100)
    results = [await _enrich_repo_stats(d, db) for d in docs]
    return ApiResponse(data=results)


@router.get("/{repo_id}", response_model=ApiResponse[RepositoryOut])
async def get_repository(
    repo_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[RepositoryOut]:
    repo = await get_owned_repository(repo_id, current_user["id"], db)
    open_count = await db.issues.count_documents({"repository_id": repo_id, "status": "open"})
    latest_scan = await db.scans.find_one({"repository_id": repo_id}, sort=[("started_at", -1)])
    repo["open_issues_count"] = open_count
    repo["last_scan_status"] = latest_scan.get("status") if latest_scan else None
    return ApiResponse(data=RepositoryOut(**repo))


@router.delete("/{repo_id}", response_model=ApiResponse[dict[str, bool]])
async def delete_repository(
    repo_id: str,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    uid = current_user["id"]
    await get_owned_repository(repo_id, uid, db)
    await db.pull_requests.delete_many({"repository_id": repo_id, "user_id": uid})
    await db.fixes.delete_many({"repository_id": repo_id, "user_id": uid})
    await db.agent_sessions.delete_many({"repository_id": repo_id, "user_id": uid})
    await db.issues.delete_many({"repository_id": repo_id, "user_id": uid})
    await db.scans.delete_many({"repository_id": repo_id, "user_id": uid})
    await db.repositories.delete_one({"_id": ObjectId(repo_id), "user_id": uid})
    await log_audit_event(
        user_id=uid,
        action="repository.disconnected",
        resource_type="repository",
        resource_id=repo_id,
        ip_address=request.client.host if request.client else "",
    )
    return ApiResponse(data={"deleted": True})


@router.get("/{repo_id}/tree", response_model=ApiResponse[list[RepoTreeNode]])
async def get_repository_tree(
    repo_id: str,
    ref: str | None = Query(default=None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[RepoTreeNode]]:
    repo = await get_owned_repository(repo_id, current_user["id"], db)
    try:
        nodes = await fetch_repo_tree(repo, current_user["id"], db, ref=ref)
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return ApiResponse(data=[RepoTreeNode(**n) for n in nodes])


@router.get("/{repo_id}/file", response_model=ApiResponse[RepoFileContent])
async def get_repository_file(
    repo_id: str,
    path: str = Query(..., min_length=1),
    ref: str | None = Query(default=None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[RepoFileContent]:
    repo = await get_owned_repository(repo_id, current_user["id"], db)
    try:
        file_data = await fetch_repo_file(
            repo, path, current_user["id"], db, redact=True, ref=ref
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return ApiResponse(data=RepoFileContent(**file_data))


@router.get("/{repo_id}/branches", response_model=ApiResponse[list[str]])
async def list_repository_branches(
    repo_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[str]]:
    repo = await get_owned_repository(repo_id, current_user["id"], db)
    if repo.get("is_demo"):
        return ApiResponse(data=[repo.get("default_branch", "main")])
    token = await get_user_github_token(current_user["id"], db, repo=repo, require_repo_access=False)
    gh = GitHubService()
    try:
        branches = await gh.list_branches(repo["owner"], repo["name"], token=token)
        return ApiResponse(data=branches or [repo.get("default_branch", "main")])
    except GitHubAPIError:
        return ApiResponse(data=[repo.get("default_branch", "main")])


@router.get("/{repo_id}/scans", response_model=ApiResponse[list[ScanOut]])
async def list_repository_scans(
    repo_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[ScanOut]]:
    await get_owned_repository(repo_id, current_user["id"], db)
    docs = (
        await db.scans.find({"repository_id": repo_id, "user_id": current_user["id"]})
        .sort("started_at", -1)
        .to_list(length=50)
    )
    return ApiResponse(data=[ScanOut(**serialize_doc(d)) for d in docs])  # type: ignore[arg-type]


@router.get("/{repo_id}/fixes", response_model=ApiResponse[list[FixOut]])
async def list_repository_fixes(
    repo_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[FixOut]]:
    await get_owned_repository(repo_id, current_user["id"], db)
    docs = (
        await db.fixes.find({"repository_id": repo_id, "user_id": current_user["id"]})
        .sort("created_at", -1)
        .to_list(length=50)
    )
    return ApiResponse(data=[FixOut(**serialize_doc(d)) for d in docs])  # type: ignore[arg-type]


@router.get("/{repo_id}/permissions", response_model=ApiResponse[dict[str, Any]])
async def get_repository_permissions(
    repo_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    repo = await get_owned_repository(repo_id, current_user["id"], db)
    perms = await check_repo_write_access(current_user["id"], repo, db)
    return ApiResponse(data=perms)
