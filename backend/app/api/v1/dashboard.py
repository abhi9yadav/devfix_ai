from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.api.deps import get_current_user
from app.core.database import get_db
from app.schemas.agent import AgentSessionOut, DashboardStatsOut, FixOut, PullRequestOut, ScanOut
from app.schemas.user import ApiResponse, serialize_doc

router = APIRouter(tags=["Dashboard & History"])


@router.get("/dashboard/stats", response_model=ApiResponse[DashboardStatsOut])
async def get_dashboard_stats(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[DashboardStatsOut]:
    uid = current_user["id"]

    connected_repos = await db.repositories.count_documents({"user_id": uid})
    total_scans = await db.scans.count_documents({"user_id": uid})
    detected_issues = await db.issues.count_documents({"user_id": uid})
    validated_fixes = await db.fixes.count_documents(
        {"user_id": uid, "validation_results.passed": True}
    )
    created_prs = await db.pull_requests.count_documents({"user_id": uid})

    sev_dist = []
    for sev in ("critical", "high", "medium", "low"):
        cnt = await db.issues.count_documents({"user_id": uid, "severity": sev})
        sev_dist.append({"severity": sev, "count": cnt})

    session_docs = (
        await db.agent_sessions.find({"user_id": uid})
        .sort("started_at", -1)
        .to_list(length=6)
    )
    recent_sessions = [AgentSessionOut(**serialize_doc(s)) for s in session_docs]  # type: ignore[arg-type]

    audit_docs = (
        await db.audit_logs.find({"user_id": uid})
        .sort("created_at", -1)
        .to_list(length=10)
    )
    recent_activity = [serialize_doc(a) for a in audit_docs]

    return ApiResponse(
        data=DashboardStatsOut(
            connected_repositories=connected_repos,
            total_scans=total_scans,
            detected_issues=detected_issues,
            validated_fixes=validated_fixes,
            created_pull_requests=created_prs,
            severity_distribution=sev_dist,
            recent_sessions=recent_sessions,
            recent_activity=recent_activity,  # type: ignore[arg-type]
        )
    )


@router.get("/history", response_model=ApiResponse[dict[str, Any]])
async def get_execution_history(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    uid = current_user["id"]
    scans = await db.scans.find({"user_id": uid}).sort("started_at", -1).to_list(length=50)
    sessions = await db.agent_sessions.find({"user_id": uid}).sort("started_at", -1).to_list(length=50)
    fixes = await db.fixes.find({"user_id": uid}).sort("created_at", -1).to_list(length=50)
    prs = await db.pull_requests.find({"user_id": uid}).sort("created_at", -1).to_list(length=50)

    return ApiResponse(
        data={
            "scans": [ScanOut(**serialize_doc(s)).model_dump() for s in scans],  # type: ignore[arg-type]
            "sessions": [AgentSessionOut(**serialize_doc(s)).model_dump() for s in sessions],  # type: ignore[arg-type]
            "fixes": [FixOut(**serialize_doc(f)).model_dump() for f in fixes],  # type: ignore[arg-type]
            "pull_requests": [PullRequestOut(**serialize_doc(p)).model_dump() for p in prs],  # type: ignore[arg-type]
        }
    )
