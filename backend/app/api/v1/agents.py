from __future__ import annotations

from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.agents.graph import execute_fix_workflow, execute_scan_workflow
from app.api.deps import get_current_user, get_current_user_sse, is_demo_user
from app.core.database import get_db
from app.core.tasks import spawn_background_task
from app.schemas.agent import AgentSessionCreate, AgentSessionOut
from app.schemas.user import ApiResponse, serialize_doc, utcnow
from app.services.demo_service import demo_expiry_for_user, demo_service
from app.services.events import event_bus
from app.services.repo_access import fetch_repo_head_sha, get_owned_repository

router = APIRouter(prefix="/agents", tags=["Agent Sessions"])


@router.post(
    "/sessions",
    response_model=ApiResponse[AgentSessionOut],
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_agent_session(
    payload: AgentSessionCreate,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[AgentSessionOut]:
    uid = current_user["id"]
    repo = await get_owned_repository(payload.repository_id, uid, db)
    await demo_service.check_and_consume_agent_session_quota(current_user, db)
    now = utcnow()
    demo_exp = demo_expiry_for_user(current_user)
    demo_flag = is_demo_user(current_user)

    session_doc: dict[str, Any] = {
        "user_id": uid,
        "repository_id": payload.repository_id,
        "repository_name": repo["full_name"],
        "request": payload.request,
        "status": "running",
        "current_agent": "fixer" if payload.issue_id else "planner",
        "execution_plan": [],
        "execution_steps": [],
        "tool_call_history": [],
        "selected_files": [],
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
    res = await db.agent_sessions.insert_one(session_doc)
    session_doc["_id"] = res.inserted_id
    session_id = str(res.inserted_id)

    if payload.issue_id and ObjectId.is_valid(payload.issue_id):
        issue_doc = await db.issues.find_one({"_id": ObjectId(payload.issue_id), "user_id": uid})
        if not issue_doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")
        issue = serialize_doc(issue_doc)  # type: ignore[assignment]
        base_sha = await fetch_repo_head_sha(repo, uid, db)
        spawn_background_task(
            execute_fix_workflow(
                db=db,
                user=current_user,
                repo=repo,
                issue=issue,  # type: ignore[arg-type]
                session_id=session_id,
                base_commit_sha=base_sha,
                revision_feedback=payload.request,
            ),
            name=f"fix:{session_id}",
        )
    else:
        scan_doc: dict[str, Any] = {
            "repository_id": payload.repository_id,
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
        spawn_background_task(
            execute_scan_workflow(
                db=db,
                user=current_user,
                repo=repo,
                scan_id=str(scan_res.inserted_id),
                session_id=session_id,
                user_request=payload.request,
            ),
            name=f"scan:{session_id}",
        )

    return ApiResponse(data=AgentSessionOut(**serialize_doc(session_doc)))  # type: ignore[arg-type]


@router.get("/sessions", response_model=ApiResponse[list[AgentSessionOut]])
async def list_agent_sessions(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[AgentSessionOut]]:
    docs = (
        await db.agent_sessions.find({"user_id": current_user["id"]})
        .sort("started_at", -1)
        .to_list(length=100)
    )
    return ApiResponse(data=[AgentSessionOut(**serialize_doc(d)) for d in docs])  # type: ignore[arg-type]


@router.get("/sessions/{session_id}", response_model=ApiResponse[AgentSessionOut])
async def get_agent_session(
    session_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[AgentSessionOut]:
    if not ObjectId.is_valid(session_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    doc = await db.agent_sessions.find_one(
        {"_id": ObjectId(session_id), "user_id": current_user["id"]}
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return ApiResponse(data=AgentSessionOut(**serialize_doc(doc)))  # type: ignore[arg-type]


@router.get("/sessions/{session_id}/stream")
async def stream_agent_session(
    session_id: str,
    current_user: dict[str, Any] = Depends(get_current_user_sse),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    if not ObjectId.is_valid(session_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    doc = await db.agent_sessions.find_one(
        {"_id": ObjectId(session_id), "user_id": current_user["id"]}
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    async def event_generator():
        import json

        snapshot = serialize_doc(doc) or {}
        yield f"event: snapshot\ndata: {json.dumps(snapshot, default=str)}\n\n"
        if snapshot.get("status") in ("completed", "awaiting_approval", "awaiting_issue_selection", "failed", "cancelled", "paused"):
            yield f"event: session_completed\ndata: {json.dumps({'status': snapshot.get('status'), 'fix_id': snapshot.get('fix_id'), 'terminal': True})}\n\n"
            return
        async for chunk in event_bus.subscribe(session_id):
            yield chunk

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/sessions/{session_id}/cancel", response_model=ApiResponse[dict[str, bool]])
async def cancel_agent_session(
    session_id: str,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    if not ObjectId.is_valid(session_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    doc = await db.agent_sessions.find_one(
        {"_id": ObjectId(session_id), "user_id": current_user["id"]}
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    event_bus.mark_cancelled(session_id)
    await db.agent_sessions.update_one(
        {"_id": ObjectId(session_id)},
        {"$set": {"status": "cancelled", "completed_at": utcnow()}},
    )
    return ApiResponse(data={"cancelled": True})


@router.post("/sessions/{session_id}/resume", response_model=ApiResponse[AgentSessionOut])
async def resume_agent_session(
    session_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[AgentSessionOut]:
    uid = current_user["id"]
    if not ObjectId.is_valid(session_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    doc = await db.agent_sessions.find_one({"_id": ObjectId(session_id), "user_id": uid})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    if doc.get("status") != "paused":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only paused sessions can be resumed.",
        )

    graph_state = doc.get("graph_state") or {}
    repo = await get_owned_repository(doc["repository_id"], uid, db)
    await db.agent_sessions.update_one(
        {"_id": ObjectId(session_id)},
        {"$set": {"status": "running", "errors": []}},
    )

    if graph_state.get("selected_issue"):
        issue = graph_state["selected_issue"]
        spawn_background_task(
            execute_fix_workflow(
                db=db,
                user=current_user,
                repo=repo,
                issue=issue,
                session_id=session_id,
                base_commit_sha=graph_state.get("base_commit_sha", ""),
                resume_state=graph_state,
            ),
            name=f"resume-fix:{session_id}",
        )
    else:
        scan_doc = await db.scans.find_one({"session_id": session_id, "user_id": uid})
        scan_id = str(scan_doc["_id"]) if scan_doc else str(ObjectId())
        spawn_background_task(
            execute_scan_workflow(
                db=db,
                user=current_user,
                repo=repo,
                scan_id=scan_id,
                session_id=session_id,
                user_request=doc.get("request", "Resume scan"),
                resume_state=graph_state,
            ),
            name=f"resume-scan:{session_id}",
        )

    refreshed = await db.agent_sessions.find_one({"_id": ObjectId(session_id)})
    return ApiResponse(data=AgentSessionOut(**serialize_doc(refreshed)))  # type: ignore[arg-type]
