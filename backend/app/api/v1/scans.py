from __future__ import annotations

from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.agents.graph import execute_scan_workflow
from app.api.deps import get_current_user, is_demo_user
from app.core.database import get_db
from app.core.tasks import spawn_background_task
from app.schemas.agent import IssueOut, IssueUpdate, ScanCreate, ScanOut
from app.schemas.user import ApiResponse, serialize_doc, utcnow
from app.services.audit import log_audit_event
from app.services.demo_service import demo_expiry_for_user, demo_service
from app.services.repo_access import get_owned_repository

router = APIRouter(tags=["Scans & Issues"])


@router.post(
    "/repositories/{repo_id}/scan",
    response_model=ApiResponse[ScanOut],
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_repository_scan(
    repo_id: str,
    payload: ScanCreate,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[ScanOut]:
    uid = current_user["id"]
    repo = await get_owned_repository(repo_id, uid, db)
    await demo_service.check_and_consume_agent_session_quota(current_user, db)
    now = utcnow()
    demo_exp = demo_expiry_for_user(current_user)
    demo_flag = is_demo_user(current_user)

    session_doc: dict[str, Any] = {
        "user_id": uid,
        "repository_id": repo_id,
        "repository_name": repo["full_name"],
        "request": payload.request,
        "status": "running",
        "current_agent": "planner",
        "execution_plan": [],
        "execution_steps": [],
        "tool_call_history": [],
        "selected_files": payload.target_files,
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

    scan_doc: dict[str, Any] = {
        "repository_id": repo_id,
        "user_id": uid,
        "status": "running",
        "files_analyzed": 0,
        "issues_found": 0,
        "session_id": session_id,
        "error_message": None,
        "is_demo": demo_flag,
        "started_at": now,
        "completed_at": None,
    }
    if demo_exp is not None:
        scan_doc["expires_at"] = demo_exp
    scan_res = await db.scans.insert_one(scan_doc)
    scan_doc["_id"] = scan_res.inserted_id
    scan_id = str(scan_res.inserted_id)

    await log_audit_event(
        user_id=uid,
        action="scan.started",
        resource_type="scan",
        resource_id=scan_id,
        metadata={"repository": repo["full_name"]},
        ip_address=request.client.host if request.client else "",
    )

    spawn_background_task(
        execute_scan_workflow(
            db=db,
            user=current_user,
            repo=repo,
            scan_id=scan_id,
            session_id=session_id,
            user_request=payload.request,
            target_files=payload.target_files,
        ),
        name=f"scan:{session_id}",
    )

    return ApiResponse(data=ScanOut(**serialize_doc(scan_doc)))  # type: ignore[arg-type]


@router.get("/scans/{scan_id}", response_model=ApiResponse[ScanOut])
async def get_scan(
    scan_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[ScanOut]:
    if not ObjectId.is_valid(scan_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found")
    doc = await db.scans.find_one({"_id": ObjectId(scan_id), "user_id": current_user["id"]})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found")
    return ApiResponse(data=ScanOut(**serialize_doc(doc)))  # type: ignore[arg-type]


@router.get("/repositories/{repo_id}/issues", response_model=ApiResponse[list[IssueOut]])
async def list_repository_issues(
    repo_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[IssueOut]]:
    await get_owned_repository(repo_id, current_user["id"], db)
    docs = (
        await db.issues.find({"repository_id": repo_id, "user_id": current_user["id"]})
        .sort("created_at", -1)
        .to_list(length=200)
    )
    return ApiResponse(data=[IssueOut(**serialize_doc(d)) for d in docs])  # type: ignore[arg-type]


@router.get("/issues", response_model=ApiResponse[list[IssueOut]])
async def list_all_issues(
    severity: str | None = Query(default=None),
    category: str | None = Query(default=None),
    repository_id: str | None = Query(default=None),
    language: str | None = Query(default=None),
    issue_status: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[IssueOut]]:
    query: dict[str, Any] = {"user_id": current_user["id"]}
    if severity:
        query["severity"] = severity
    if category:
        query["category"] = category
    if repository_id:
        query["repository_id"] = repository_id
    if language:
        query["language"] = language
    if issue_status:
        query["status"] = issue_status

    docs = await db.issues.find(query).sort("created_at", -1).to_list(length=250)
    items = [IssueOut(**serialize_doc(d)) for d in docs]  # type: ignore[arg-type]
    if q:
        needle = q.lower()
        items = [
            it
            for it in items
            if needle in it.title.lower()
            or needle in it.file_path.lower()
            or needle in it.description.lower()
        ]
    return ApiResponse(data=items)


@router.get("/issues/{issue_id}", response_model=ApiResponse[IssueOut])
async def get_issue(
    issue_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[IssueOut]:
    if not ObjectId.is_valid(issue_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")
    doc = await db.issues.find_one({"_id": ObjectId(issue_id), "user_id": current_user["id"]})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")
    return ApiResponse(data=IssueOut(**serialize_doc(doc)))  # type: ignore[arg-type]


@router.patch("/issues/{issue_id}", response_model=ApiResponse[IssueOut])
async def update_issue_status(
    issue_id: str,
    payload: IssueUpdate,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[IssueOut]:
    if not ObjectId.is_valid(issue_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")
    doc = await db.issues.find_one({"_id": ObjectId(issue_id), "user_id": current_user["id"]})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")
    await db.issues.update_one(
        {"_id": ObjectId(issue_id)}, {"$set": {"status": payload.status}}
    )
    updated = await db.issues.find_one({"_id": ObjectId(issue_id)})
    return ApiResponse(data=IssueOut(**serialize_doc(updated)))  # type: ignore[arg-type]
