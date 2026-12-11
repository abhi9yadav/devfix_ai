from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, TypedDict

from app.core.config import get_settings
from app.services.events import event_bus


class DevFixGraphState(TypedDict, total=False):
    user_id: str
    session_id: str
    repository_id: str
    repository_url: str
    repository_branch: str
    base_commit_sha: str
    user_request: str
    execution_plan: list[dict[str, Any]]
    selected_files: list[str]
    repository_context: dict[str, Any]
    detected_issues: list[dict[str, Any]]
    selected_issue: dict[str, Any] | None
    proposed_patch: dict[str, Any] | None
    validation_results: dict[str, Any] | None
    review_results: dict[str, Any] | None
    approval_status: str
    execution_status: str
    current_agent: str
    execution_steps: list[dict[str, Any]]
    tool_call_history: list[dict[str, Any]]
    retry_count: int
    revision_feedback: str
    pull_request_url: str | None
    errors: list[str]
    token_usage: dict[str, int]
    step_count: int
    checkpoint_node: str
    is_private_repo: bool
    is_demo_user: bool
    source_mode: str
    llm_preferences: dict[str, Any]
    model_executions: list[dict[str, Any]]


def add_token_usage(state: DevFixGraphState, usage: dict[str, int] | None) -> dict[str, int]:
    current = dict(
        state.get("token_usage")
        or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    )
    if usage:
        current["prompt_tokens"] += int(usage.get("prompt_tokens", 0))
        current["completion_tokens"] += int(usage.get("completion_tokens", 0))
        current["total_tokens"] += int(usage.get("total_tokens", 0))
    return current


def append_step(
    state: DevFixGraphState,
    agent: str,
    title: str,
    status: str,
    summary: str,
) -> list[dict[str, Any]]:
    steps = list(state.get("execution_steps") or [])
    steps.append(
        {
            "agent": agent,
            "title": title,
            "status": status,
            "summary": summary,
            "timestamp": datetime.now(UTC).isoformat(),
        }
    )
    return steps


def ensure_within_limits(state: DevFixGraphState) -> None:
    settings = get_settings()
    session_id = state.get("session_id", "")
    if session_id and event_bus.is_cancelled(session_id):
        raise RuntimeError("Agent session was cancelled by the user")
    if int(state.get("step_count", 0)) >= settings.max_agent_steps:
        raise RuntimeError(f"Execution exceeded maximum agent step limit ({settings.max_agent_steps})")
    total_tokens = int((state.get("token_usage") or {}).get("total_tokens", 0))
    if total_tokens >= settings.session_token_budget:
        raise RuntimeError(f"Session token budget ({settings.session_token_budget}) reached")
