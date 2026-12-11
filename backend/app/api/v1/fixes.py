from __future__ import annotations

from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Request, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field

from app.agents.graph import execute_fix_workflow
from app.api.deps import get_current_user, is_demo_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.tasks import spawn_background_task
from app.schemas.agent import (
    FixCreateRequest,
    FixOut,
    FixReviseRequest,
    PullRequestOut,
    ValidationResults,
)
from app.schemas.user import ApiResponse, serialize_doc, utcnow
from app.services.audit import log_audit_event
from app.services.demo_service import demo_expiry_for_user, demo_service
from app.services.github import GitHubAPIError
from app.services.repo_access import fetch_repo_head_sha, get_owned_repository
from app.tools.registry import ToolContext, tool_registry


class PullRequestCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=250)
    body: str | None = Field(default=None, max_length=10000)


router = APIRouter(tags=["Fixes & Pull Requests"])


async def _get_owned_fix(
    fix_id: str, user_id: str, db: AsyncIOMotorDatabase
) -> dict[str, Any]:
    if not ObjectId.is_valid(fix_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fix not found")
    doc = await db.fixes.find_one({"_id": ObjectId(fix_id), "user_id": user_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fix not found")
    return serialize_doc(doc)  # type: ignore[return-value]


@router.post(
    "/issues/{issue_id}/fix",
    response_model=ApiResponse[dict[str, str]],
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_fix_for_issue(
    issue_id: str,
    payload: FixCreateRequest | None = None,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    uid = current_user["id"]
    if not ObjectId.is_valid(issue_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")
    issue_doc = await db.issues.find_one({"_id": ObjectId(issue_id), "user_id": uid})
    if not issue_doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")
    issue = serialize_doc(issue_doc)  # type: ignore[assignment]
    repo = await get_owned_repository(issue["repository_id"], uid, db)  # type: ignore[index]
    await demo_service.check_and_consume_agent_session_quota(current_user, db)

    try:
        base_sha = await fetch_repo_head_sha(repo, uid, db)
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    now = utcnow()
    demo_exp = demo_expiry_for_user(current_user)
    demo_flag = is_demo_user(current_user)
    session_doc: dict[str, Any] = {
        "user_id": uid,
        "repository_id": repo["id"],
        "repository_name": repo["full_name"],
        "request": f"Generate & validate fix for: {issue['title']}",  # type: ignore[index]
        "status": "running",
        "current_agent": "fixer",
        "execution_plan": [],
        "execution_steps": [],
        "tool_call_history": [],
        "selected_files": [issue["file_path"]],  # type: ignore[index]
        "validation_results": None,
        "review_results": None,
        "errors": [],
        "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "fix_id": None,
        "pull_request_url": None,
        "is_demo": demo_flag,
        "started_at": now,
        "completed_at": None,
    }
    if demo_exp is not None:
        session_doc["expires_at"] = demo_exp
    session_res = await db.agent_sessions.insert_one(session_doc)
    session_id = str(session_res.inserted_id)

    spawn_background_task(
        execute_fix_workflow(
            db=db,
            user=current_user,
            repo=repo,
            issue=issue,  # type: ignore[arg-type]
            session_id=session_id,
            base_commit_sha=base_sha,
            revision_feedback=(payload.instructions or "") if payload else "",
        ),
        name=f"fix:{session_id}",
    )
    return ApiResponse(data={"session_id": session_id, "issue_id": issue_id})


@router.get("/fixes/{fix_id}", response_model=ApiResponse[FixOut])
async def get_fix(
    fix_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[FixOut]:
    fix = await _get_owned_fix(fix_id, current_user["id"], db)
    return ApiResponse(data=FixOut(**fix))


@router.post("/fixes/{fix_id}/validate", response_model=ApiResponse[FixOut])
async def revalidate_fix(
    fix_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[FixOut]:
    uid = current_user["id"]
    fix = await _get_owned_fix(fix_id, uid, db)
    repo = await get_owned_repository(fix["repository_id"], uid, db)
    ctx = ToolContext(user_id=uid, repository=repo, db=db)

    val_res = await tool_registry.execute(
        "validate_patch",
        {
            "file_path": fix["file_path"],
            "original_code": fix["original_code"],
            "modified_code": fix["modified_code"],
            "unified_diff": fix["unified_diff"],
        },
        ctx,
    )
    val_data = val_res.get("data") or {"passed": False, "checks": []}
    updated_val = ValidationResults(
        passed=bool(val_data.get("passed")),
        checks=val_data.get("checks", []),
        retry_count=fix.get("validation_results", {}).get("retry_count", 0),
        summary=val_data.get("summary", ""),
    )
    await db.fixes.update_one(
        {"_id": ObjectId(fix_id)},
        {"$set": {"validation_results": updated_val.model_dump()}},
    )
    refreshed = await _get_owned_fix(fix_id, uid, db)
    return ApiResponse(data=FixOut(**refreshed))


@router.post("/fixes/{fix_id}/approve", response_model=ApiResponse[FixOut])
async def approve_fix(
    fix_id: str,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[FixOut]:
    uid = current_user["id"]
    fix = await _get_owned_fix(fix_id, uid, db)
    repo = await get_owned_repository(fix["repository_id"], uid, db)

    # Stale-patch protection before approval
    try:
        live_sha = await fetch_repo_head_sha(repo, uid, db)
        if live_sha and fix.get("base_commit_sha") and live_sha != fix["base_commit_sha"]:
            await db.fixes.update_one(
                {"_id": ObjectId(fix_id)}, {"$set": {"approval_status": "stale"}}
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Repository base commit changed since patch generation. Please regenerate the fix.",
            )
    except GitHubAPIError:
        pass

    now = utcnow()
    await db.fixes.update_one(
        {"_id": ObjectId(fix_id)},
        {"$set": {"approval_status": "approved", "approved_at": now}},
    )
    await log_audit_event(
        user_id=uid,
        action="fix.approved",
        resource_type="fix",
        resource_id=fix_id,
        ip_address=request.client.host if request.client else "",
    )
    refreshed = await _get_owned_fix(fix_id, uid, db)
    return ApiResponse(data=FixOut(**refreshed))


@router.post("/fixes/{fix_id}/reject", response_model=ApiResponse[FixOut])
async def reject_fix(
    fix_id: str,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[FixOut]:
    uid = current_user["id"]
    fix = await _get_owned_fix(fix_id, uid, db)
    await db.fixes.update_one(
        {"_id": ObjectId(fix_id)},
        {"$set": {"approval_status": "rejected"}},
    )
    await db.issues.update_one(
        {"_id": ObjectId(fix["issue_id"])},
        {"$set": {"status": "open"}},
    )
    await log_audit_event(
        user_id=uid,
        action="fix.rejected",
        resource_type="fix",
        resource_id=fix_id,
        ip_address=request.client.host if request.client else "",
    )
    refreshed = await _get_owned_fix(fix_id, uid, db)
    return ApiResponse(data=FixOut(**refreshed))


@router.post(
    "/fixes/{fix_id}/revise",
    response_model=ApiResponse[dict[str, str]],
    status_code=status.HTTP_202_ACCEPTED,
)
async def revise_fix(
    fix_id: str,
    payload: FixReviseRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    uid = current_user["id"]
    fix = await _get_owned_fix(fix_id, uid, db)
    await demo_service.check_and_consume_agent_session_quota(current_user, db)
    await db.fixes.update_one(
        {"_id": ObjectId(fix_id)}, {"$set": {"approval_status": "revision_requested"}}
    )
    issue_doc = await db.issues.find_one({"_id": ObjectId(fix["issue_id"]), "user_id": uid})
    if not issue_doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Original issue not found")
    issue = serialize_doc(issue_doc)  # type: ignore[assignment]
    repo = await get_owned_repository(fix["repository_id"], uid, db)
    base_sha = await fetch_repo_head_sha(repo, uid, db)

    now = utcnow()
    demo_exp = demo_expiry_for_user(current_user)
    demo_flag = is_demo_user(current_user)
    session_doc: dict[str, Any] = {
        "user_id": uid,
        "repository_id": repo["id"],
        "repository_name": repo["full_name"],
        "request": f"Revise fix for {issue['title']}: {payload.feedback}",  # type: ignore[index]
        "status": "running",
        "current_agent": "fixer",
        "execution_plan": [],
        "execution_steps": [],
        "tool_call_history": [],
        "selected_files": [fix["file_path"]],
        "validation_results": None,
        "review_results": None,
        "errors": [],
        "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "fix_id": None,
        "pull_request_url": None,
        "is_demo": demo_flag,
        "started_at": now,
        "completed_at": None,
    }
    if demo_exp is not None:
        session_doc["expires_at"] = demo_exp
    session_res = await db.agent_sessions.insert_one(session_doc)
    session_id = str(session_res.inserted_id)

    spawn_background_task(
        execute_fix_workflow(
            db=db,
            user=current_user,
            repo=repo,
            issue=issue,  # type: ignore[arg-type]
            session_id=session_id,
            base_commit_sha=base_sha,
            revision_feedback=payload.feedback,
        ),
        name=f"revise:{session_id}",
    )
    return ApiResponse(data={"session_id": session_id})


@router.post("/fixes/{fix_id}/pull-request", response_model=ApiResponse[PullRequestOut])
async def create_pull_request_for_fix(
    fix_id: str,
    request: Request,
    payload: PullRequestCreateRequest | None = None,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[PullRequestOut]:
    uid = current_user["id"]
    if is_demo_user(current_user) and not get_settings().demo_allow_real_github_writes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo sessions cannot execute real GitHub writes. Use /api/v1/demo/pull-requests to preview a simulated PR or create a permanent account.",
        )
    fix = await _get_owned_fix(fix_id, uid, db)

    if fix.get("approval_status") != "approved":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Explicit human approval is required before creating a Pull Request.",
        )

    if fix.get("pull_request_url"):
        existing_pr = await db.pull_requests.find_one({"fix_id": fix_id})
        if existing_pr:
            return ApiResponse(data=PullRequestOut(**serialize_doc(existing_pr)))  # type: ignore[arg-type]

    repo = await get_owned_repository(fix["repository_id"], uid, db)
    if repo.get("is_demo"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Demo repositories are read-only. Connect a real GitHub repository with push access to create a Pull Request.",
        )

    # Verify permissions & base commit SHA freshness
    ctx = ToolContext(user_id=uid, repository=repo, db=db, allow_github_writes=True)
    perm_res = await tool_registry.execute("check_repository_permissions", {}, ctx)
    perm_data = perm_res.get("data") or {}
    if not perm_data.get("can_push"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=perm_data.get("reason", "GitHub write permission is required to open a PR."),
        )

    live_sha = await fetch_repo_head_sha(repo, uid, db)
    if live_sha != fix.get("base_commit_sha"):
        await db.fixes.update_one(
            {"_id": ObjectId(fix_id)}, {"$set": {"approval_status": "stale"}}
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Repository HEAD commit changed after approval. Approval invalidated; please regenerate and re-approve.",
        )

    issue_doc = await db.issues.find_one({"_id": ObjectId(fix["issue_id"])})
    issue_title = issue_doc.get("title", "Automated bug fix") if issue_doc else "Automated bug fix"
    branch_name = f"devfix/fix-{fix_id[-6:]}"

    branch_res = await tool_registry.execute(
        "create_branch",
        {"branch_name": branch_name, "base_sha": live_sha},
        ctx,
    )
    if not branch_res.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to create branch: {branch_res.get('error')}",
        )

    commit_msg = f"fix: {issue_title[:72]}\n\nGenerated and validated by DevFix AI."
    commit_res = await tool_registry.execute(
        "commit_changes",
        {
            "branch_name": branch_name,
            "file_path": fix["file_path"],
            "modified_code": fix["modified_code"],
            "commit_message": commit_msg,
            "file_sha": fix.get("file_sha", ""),
        },
        ctx,
    )
    if not commit_res.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to commit changes: {commit_res.get('error')}",
        )

    default_pr_body = (
        f"## DevFix AI Automated Remediation\n\n"
        f"**Issue:** {issue_title}\n"
        f"**Target File:** `{fix['file_path']}`\n\n"
        f"### Fix Explanation\n{fix.get('fix_explanation', '')}\n\n"
        f"### Validation & Review\n"
        f"- Validation: {fix.get('validation_results', {}).get('summary', '')}\n"
        f"- Review Risk: {fix.get('review_results', {}).get('risk_level', 'unknown').upper()}\n"
        f"- Human Approval: Confirmed\n"
    )
    pr_title = (payload.title.strip() if payload and payload.title else f"[DevFix AI] {issue_title[:90]}")
    pr_body = (payload.body.strip() if payload and payload.body else default_pr_body)
    pr_res = await tool_registry.execute(
        "create_pull_request",
        {
            "title": pr_title,
            "body": pr_body,
            "head_branch": branch_name,
            "base_branch": repo["default_branch"],
        },
        ctx,
    )
    if not pr_res.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to create Pull Request: {pr_res.get('error')}",
        )

    pr_data = pr_res["data"]
    now = utcnow()
    pr_doc = {
        "user_id": uid,
        "repository_id": repo["id"],
        "fix_id": fix_id,
        "branch_name": branch_name,
        "pr_number": pr_data["pr_number"],
        "pr_url": pr_data["pr_url"],
        "title": pr_title,
        "status": "open",
        "created_at": now,
    }
    pr_insert = await db.pull_requests.insert_one(pr_doc)
    pr_doc["_id"] = pr_insert.inserted_id

    await db.fixes.update_one(
        {"_id": ObjectId(fix_id)},
        {
            "$set": {
                "pull_request_url": pr_data["pr_url"],
                "pull_request_number": pr_data["pr_number"],
                "branch_name": branch_name,
            }
        },
    )
    await db.issues.update_one(
        {"_id": ObjectId(fix["issue_id"])}, {"$set": {"status": "resolved"}}
    )
    await db.agent_sessions.update_one(
        {"_id": ObjectId(fix["session_id"])},
        {
            "$set": {
                "status": "completed",
                "pull_request_url": pr_data["pr_url"],
                "completed_at": now,
            }
        },
    )
    await log_audit_event(
        user_id=uid,
        action="pull_request.created",
        resource_type="pull_request",
        resource_id=str(pr_insert.inserted_id),
        metadata={"pr_url": pr_data["pr_url"], "branch": branch_name},
        ip_address=request.client.host if request.client else "",
    )
    return ApiResponse(data=PullRequestOut(**serialize_doc(pr_doc)))  # type: ignore[arg-type]


@router.get("/pull-requests", response_model=ApiResponse[list[PullRequestOut]])
async def list_pull_requests(
    repository_id: str | None = None,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[PullRequestOut]]:
    query: dict[str, Any] = {"user_id": current_user["id"]}
    if repository_id:
        query["repository_id"] = repository_id
    docs = await db.pull_requests.find(query).sort("created_at", -1).to_list(length=100)
    return ApiResponse(data=[PullRequestOut(**serialize_doc(d)) for d in docs])  # type: ignore[arg-type]
