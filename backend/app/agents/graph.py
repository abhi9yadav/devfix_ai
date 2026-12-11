from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from langgraph.graph import END, StateGraph
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.agents.detector import run_detector
from app.agents.explorer import run_explorer
from app.agents.fixer import run_fixer
from app.agents.planner import run_planner
from app.agents.reviewer import run_reviewer
from app.agents.state import DevFixGraphState
from app.agents.validator import run_validator
from app.api.deps import is_demo_user
from app.core.config import get_settings
from app.llm.exceptions import AllModelsExhaustedError
from app.llm.gateway import LLMGateway, get_llm_gateway
from app.llm.schemas import LLMPreferences
from app.services.demo_service import demo_expiry_for_user
from app.services.events import event_bus
from app.services.llm_settings_service import llm_settings_service
from app.tools.registry import ToolContext


async def _persist_session_state(
    db: AsyncIOMotorDatabase,
    session_id: str,
    state: DevFixGraphState,
    extra: dict[str, Any] | None = None,
) -> None:
    # Keep repository_context compact inside MongoDB checkpoint while preserving file contents for resume
    compact_state = dict(state)
    update_doc: dict[str, Any] = {
        "status": state.get("execution_status", "running"),
        "current_agent": state.get("current_agent", "planner"),
        "execution_plan": state.get("execution_plan", []),
        "execution_steps": state.get("execution_steps", []),
        "tool_call_history": state.get("tool_call_history", []),
        "selected_files": state.get("selected_files", []),
        "validation_results": state.get("validation_results"),
        "review_results": state.get("review_results"),
        "errors": state.get("errors", []),
        "token_usage": state.get("token_usage", {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}),
        "source_mode": state.get("source_mode", "live_ai"),
        "graph_state": compact_state,
    }
    if extra:
        update_doc.update(extra)
    await db.agent_sessions.update_one(
        {"_id": ObjectId(session_id)},
        {"$set": update_doc},
    )


def build_scan_graph(ctx: ToolContext, gateway: LLMGateway, prefs: LLMPreferences, start_node: str = "planner"):
    graph = StateGraph(DevFixGraphState)

    async def planner_node(state: DevFixGraphState) -> DevFixGraphState:
        next_state = await run_planner(state, ctx, gateway, prefs)
        await _persist_session_state(ctx.db, state["session_id"], next_state)
        return next_state

    async def explorer_node(state: DevFixGraphState) -> DevFixGraphState:
        next_state = await run_explorer(state, ctx)
        await _persist_session_state(ctx.db, state["session_id"], next_state)
        return next_state

    async def detector_node(state: DevFixGraphState) -> DevFixGraphState:
        next_state = await run_detector(state, ctx, gateway, prefs)
        await _persist_session_state(ctx.db, state["session_id"], next_state)
        return next_state

    graph.add_node("planner", planner_node)
    graph.add_node("explorer", explorer_node)
    graph.add_node("detector", detector_node)

    entry = start_node if start_node in ("planner", "explorer", "detector") else "planner"
    graph.set_entry_point(entry)
    if entry == "planner":
        graph.add_edge("planner", "explorer")
        graph.add_edge("explorer", "detector")
    elif entry == "explorer":
        graph.add_edge("explorer", "detector")
    graph.add_edge("detector", END)
    return graph.compile()


def build_fix_graph(ctx: ToolContext, gateway: LLMGateway, prefs: LLMPreferences, start_node: str = "fixer"):
    graph = StateGraph(DevFixGraphState)
    max_retries = get_settings().max_fix_retries

    async def fixer_node(state: DevFixGraphState) -> DevFixGraphState:
        next_state = await run_fixer(state, ctx, gateway, prefs)
        await _persist_session_state(ctx.db, state["session_id"], next_state)
        return next_state

    async def validator_node(state: DevFixGraphState) -> DevFixGraphState:
        next_state = await run_validator(state, ctx)
        await _persist_session_state(ctx.db, state["session_id"], next_state)
        return next_state

    async def reviewer_node(state: DevFixGraphState) -> DevFixGraphState:
        next_state = await run_reviewer(state, gateway, prefs)
        await _persist_session_state(ctx.db, state["session_id"], next_state)
        return next_state

    def route_after_validation(state: DevFixGraphState) -> str:
        val = state.get("validation_results") or {}
        if val.get("passed"):
            return "reviewer"
        if int(state.get("retry_count", 0)) < max_retries:
            return "fixer"
        return "reviewer"

    graph.add_node("fixer", fixer_node)
    graph.add_node("validator", validator_node)
    graph.add_node("reviewer", reviewer_node)

    entry = start_node if start_node in ("fixer", "validator", "reviewer") else "fixer"
    graph.set_entry_point(entry)
    if entry in ("fixer", "validator"):
        graph.add_edge("fixer", "validator")
        graph.add_conditional_edges(
            "validator",
            route_after_validation,
            {"fixer": "fixer", "reviewer": "reviewer"},
        )
    graph.add_edge("reviewer", END)
    return graph.compile()


async def _handle_paused_exhaustion(
    *,
    db: AsyncIOMotorDatabase,
    session_id: str,
    state: DevFixGraphState,
    exc: AllModelsExhaustedError,
    scan_id: str | None = None,
) -> None:
    paused_state = {
        **state,
        "execution_status": "paused",
        "errors": [*list(state.get("errors") or []), str(exc)],
    }
    await _persist_session_state(
        db,
        session_id,
        paused_state,  # type: ignore[arg-type]
        extra={"status": "paused"},
    )
    if scan_id:
        await db.scans.update_one(
            {"_id": ObjectId(scan_id)},
            {"$set": {"status": "queued", "error_message": str(exc)}},
        )
    await event_bus.publish(
        session_id,
        "AGENT_PAUSED",
        {
            "session_id": session_id,
            "checkpoint_node": state.get("checkpoint_node", state.get("current_agent", "planner")),
            "message": str(exc),
            "terminal": True,
        },
    )


async def execute_scan_workflow(
    *,
    db: AsyncIOMotorDatabase,
    user: dict[str, Any],
    repo: dict[str, Any],
    scan_id: str,
    session_id: str,
    user_request: str,
    target_files: list[str] | None = None,
    resume_state: DevFixGraphState | None = None,
) -> None:
    prefs = await llm_settings_service.get_preferences(user["id"], db)
    gateway = get_llm_gateway()
    ctx = ToolContext(
        user_id=user["id"],
        repository=repo,
        db=db,
        session_id=session_id,
    )
    initial_state: DevFixGraphState = resume_state or {
        "user_id": user["id"],
        "session_id": session_id,
        "repository_id": repo["id"],
        "repository_url": repo["repository_url"],
        "repository_branch": repo["default_branch"],
        "base_commit_sha": "",
        "user_request": user_request,
        "execution_plan": [],
        "selected_files": target_files or [],
        "repository_context": {},
        "detected_issues": [],
        "selected_issue": None,
        "proposed_patch": None,
        "validation_results": None,
        "review_results": None,
        "approval_status": "pending",
        "execution_status": "running",
        "current_agent": "planner",
        "checkpoint_node": "planner",
        "is_private_repo": bool(repo.get("private", False)),
        "is_demo_user": is_demo_user(user),
        "source_mode": "live_ai",
        "execution_steps": [],
        "tool_call_history": [],
        "retry_count": 0,
        "pull_request_url": None,
        "errors": [],
        "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "model_executions": [],
        "step_count": 0,
    }

    if resume_state:
        initial_state = {**resume_state, "execution_status": "running"}
        await event_bus.publish(
            session_id,
            "AGENT_RESUMED",
            {
                "session_id": session_id,
                "checkpoint_node": initial_state.get("checkpoint_node", "planner"),
                "message": "Resuming workflow from saved checkpoint.",
            },
        )
    else:
        await event_bus.publish(
            session_id,
            "session_started",
            {"session_id": session_id, "repository_id": repo["id"], "request": user_request},
        )

    try:
        start_node = str(initial_state.get("checkpoint_node", "planner"))
        compiled = build_scan_graph(ctx, gateway, prefs, start_node=start_node)
        final_state = await compiled.ainvoke(initial_state)

        now = datetime.now(UTC)
        demo_exp = demo_expiry_for_user(user)
        demo_flag = is_demo_user(user)
        issues_to_insert = []
        for item in final_state.get("detected_issues", []):
            issue_rec: dict[str, Any] = {
                "repository_id": repo["id"],
                "scan_id": scan_id,
                "user_id": user["id"],
                "title": item["title"],
                "description": item["description"],
                "severity": item["severity"],
                "category": item["category"],
                "source_type": item.get("source_type", "ai_hypothesis"),
                "file_path": item["file_path"],
                "line_start": item["line_start"],
                "line_end": item["line_end"],
                "root_cause": item["root_cause"],
                "evidence": item["evidence"],
                "confidence": item["confidence"],
                "recommended_solution": item["recommended_solution"],
                "estimated_impact": item["estimated_impact"],
                "language": item.get("language", ""),
                "repository_name": repo["full_name"],
                "status": "open",
                "is_demo": demo_flag,
                "created_at": now,
            }
            if demo_exp is not None:
                issue_rec["expires_at"] = demo_exp
            issues_to_insert.append(issue_rec)
        if issues_to_insert:
            await db.issues.insert_many(issues_to_insert)

        files_analyzed = len((final_state.get("repository_context") or {}).get("files", {}))
        await db.scans.update_one(
            {"_id": ObjectId(scan_id)},
            {
                "$set": {
                    "status": "completed",
                    "files_analyzed": files_analyzed,
                    "issues_found": len(issues_to_insert),
                    "completed_at": now,
                }
            },
        )
        await db.repositories.update_one(
            {"_id": ObjectId(repo["id"])},
            {"$set": {"last_scan_at": now}},
        )

        final_status = "awaiting_issue_selection" if issues_to_insert else "completed"
        final_state["execution_status"] = final_status
        await _persist_session_state(
            db, session_id, final_state, extra={"completed_at": now}
        )
        await event_bus.publish(
            session_id,
            "session_completed",
            {
                "status": final_status,
                "issues_found": len(issues_to_insert),
                "token_usage": final_state.get("token_usage"),
                "terminal": True,
            },
        )
    except AllModelsExhaustedError as exc:
        await _handle_paused_exhaustion(
            db=db, session_id=session_id, state=initial_state, exc=exc, scan_id=scan_id
        )
    except Exception as exc:
        now = datetime.now(UTC)
        cancelled = event_bus.is_cancelled(session_id)
        status_val = "cancelled" if cancelled else "failed"
        await db.scans.update_one(
            {"_id": ObjectId(scan_id)},
            {"$set": {"status": status_val, "error_message": str(exc), "completed_at": now}},
        )
        await db.agent_sessions.update_one(
            {"_id": ObjectId(session_id)},
            {
                "$set": {"status": status_val, "completed_at": now},
                "$push": {"errors": str(exc)},
            },
        )
        await event_bus.publish(
            session_id,
            "error",
            {"message": str(exc), "recoverable": False, "terminal": True},
        )
    finally:
        event_bus.clear_cancelled(session_id)


async def execute_fix_workflow(
    *,
    db: AsyncIOMotorDatabase,
    user: dict[str, Any],
    repo: dict[str, Any],
    issue: dict[str, Any],
    session_id: str,
    base_commit_sha: str,
    revision_feedback: str = "",
    resume_state: DevFixGraphState | None = None,
) -> None:
    prefs = await llm_settings_service.get_preferences(user["id"], db)
    gateway = get_llm_gateway()
    ctx = ToolContext(
        user_id=user["id"],
        repository=repo,
        db=db,
        session_id=session_id,
    )
    initial_state: DevFixGraphState = resume_state or {
        "user_id": user["id"],
        "session_id": session_id,
        "repository_id": repo["id"],
        "repository_url": repo["repository_url"],
        "repository_branch": repo["default_branch"],
        "base_commit_sha": base_commit_sha,
        "user_request": f"Fix issue: {issue['title']}",
        "execution_plan": [
            {"step": "Generate minimal patch", "rationale": "Target reported line range"},
            {"step": "Validate patch & static checks", "rationale": "Retry up to 3 times on failure"},
            {"step": "Independent review & human approval gate", "rationale": "Safety before GitHub write"},
        ],
        "selected_files": [issue["file_path"]],
        "repository_context": {},
        "detected_issues": [issue],
        "selected_issue": issue,
        "proposed_patch": None,
        "validation_results": None,
        "review_results": None,
        "approval_status": "pending",
        "execution_status": "running",
        "current_agent": "fixer",
        "checkpoint_node": "fixer",
        "is_private_repo": bool(repo.get("private", False)),
        "is_demo_user": is_demo_user(user),
        "source_mode": "live_ai",
        "execution_steps": [],
        "tool_call_history": [],
        "retry_count": 0,
        "revision_feedback": revision_feedback,
        "pull_request_url": None,
        "errors": [],
        "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "model_executions": [],
        "step_count": 0,
    }

    if resume_state:
        initial_state = {**resume_state, "execution_status": "running"}
        await event_bus.publish(
            session_id,
            "AGENT_RESUMED",
            {
                "session_id": session_id,
                "checkpoint_node": initial_state.get("checkpoint_node", "fixer"),
                "message": "Resuming fix workflow from saved checkpoint.",
            },
        )
    else:
        await event_bus.publish(
            session_id,
            "session_started",
            {"session_id": session_id, "repository_id": repo["id"], "request": initial_state["user_request"]},
        )

    try:
        start_node = str(initial_state.get("checkpoint_node", "fixer"))
        compiled = build_fix_graph(ctx, gateway, prefs, start_node=start_node)
        final_state = await compiled.ainvoke(initial_state)

        patch = final_state.get("proposed_patch") or {}
        now = datetime.now(UTC)
        demo_exp = demo_expiry_for_user(user)
        demo_flag = is_demo_user(user)
        fix_doc: dict[str, Any] = {
            "user_id": user["id"],
            "repository_id": repo["id"],
            "issue_id": issue["id"],
            "session_id": session_id,
            "base_commit_sha": base_commit_sha,
            "file_path": patch.get("file_path", issue["file_path"]),
            "file_sha": patch.get("file_sha", ""),
            "original_code": patch.get("original_code", ""),
            "modified_code": patch.get("modified_code", ""),
            "unified_diff": patch.get("unified_diff", ""),
            "changed_files": patch.get("changed_files", []),
            "fix_explanation": patch.get("fix_explanation", ""),
            "validation_results": final_state.get("validation_results")
            or {"passed": False, "checks": [], "retry_count": 0, "summary": ""},
            "review_results": final_state.get("review_results")
            or {"approved": False, "risk_level": "medium", "summary": ""},
            "approval_status": "pending",
            "approved_at": None,
            "pull_request_url": None,
            "pull_request_number": None,
            "branch_name": None,
            "source_mode": final_state.get("source_mode", "live_ai"),
            "is_demo": demo_flag,
            "created_at": now,
        }
        if demo_exp is not None:
            fix_doc["expires_at"] = demo_exp
        res = await db.fixes.insert_one(fix_doc)
        fix_id = str(res.inserted_id)

        await db.issues.update_one(
            {"_id": ObjectId(issue["id"])},
            {"$set": {"status": "fixing"}},
        )
        await _persist_session_state(
            db,
            session_id,
            final_state,
            extra={"fix_id": fix_id, "status": "awaiting_approval", "completed_at": now},
        )
        await event_bus.publish(
            session_id,
            "patch_generated",
            {
                "fix_id": fix_id,
                "changed_files": fix_doc["changed_files"],
                "additions": patch.get("additions", 0),
                "deletions": patch.get("deletions", 0),
            },
        )
        await event_bus.publish(
            session_id,
            "awaiting_approval",
            {"fix_id": fix_id, "session_id": session_id},
        )
        await event_bus.publish(
            session_id,
            "session_completed",
            {
                "status": "awaiting_approval",
                "fix_id": fix_id,
                "token_usage": final_state.get("token_usage"),
                "terminal": True,
            },
        )
    except AllModelsExhaustedError as exc:
        await _handle_paused_exhaustion(
            db=db, session_id=session_id, state=initial_state, exc=exc
        )
    except Exception as exc:
        now = datetime.now(UTC)
        cancelled = event_bus.is_cancelled(session_id)
        status_val = "cancelled" if cancelled else "failed"
        await db.agent_sessions.update_one(
            {"_id": ObjectId(session_id)},
            {
                "$set": {"status": status_val, "completed_at": now},
                "$push": {"errors": str(exc)},
            },
        )
        await event_bus.publish(
            session_id,
            "error",
            {"message": str(exc), "recoverable": False, "terminal": True},
        )
    finally:
        event_bus.clear_cancelled(session_id)
