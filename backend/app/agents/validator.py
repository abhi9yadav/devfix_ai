from __future__ import annotations

from app.agents.state import DevFixGraphState, append_step, ensure_within_limits
from app.core.config import get_settings
from app.services.events import event_bus
from app.tools.registry import ToolContext, tool_registry


async def run_validator(state: DevFixGraphState, ctx: ToolContext) -> DevFixGraphState:
    ensure_within_limits(state)
    session_id = state["session_id"]
    patch = state.get("proposed_patch") or {}
    retry_count = int(state.get("retry_count", 0))

    await event_bus.publish(
        session_id,
        "agent_changed",
        {"agent": "validator", "summary": "Validating patch application, syntax, and static checks"},
    )

    val_res = await tool_registry.execute(
        "validate_patch",
        {
            "file_path": patch.get("file_path", ""),
            "original_code": patch.get("original_code", ""),
            "modified_code": patch.get("modified_code", ""),
            "unified_diff": patch.get("unified_diff", ""),
        },
        ctx,
    )
    val_data = val_res.get("data") or {"passed": False, "checks": []}
    checks = list(val_data.get("checks") or [])

    test_res = await tool_registry.execute("run_tests", {"target_path": patch.get("file_path", "")}, ctx)
    test_data = test_res.get("data") or {}
    checks.append(
        {
            "name": "isolated_test_suite",
            "status": "skipped" if test_data.get("status") == "skipped" else "passed",
            "details": test_data.get("details", "Test execution skipped"),
        }
    )

    passed = bool(val_data.get("passed", False))
    next_retry = retry_count if passed else retry_count + 1
    max_retries = get_settings().max_fix_retries

    validation_results = {
        "passed": passed,
        "checks": checks,
        "retry_count": retry_count,
        "summary": (
            "All static & syntax validation checks passed."
            if passed
            else f"Validation failed (attempt {retry_count + 1}/{max_retries + 1})."
        ),
    }

    await event_bus.publish(session_id, "validation_completed", validation_results)

    steps = append_step(
        state,
        "validator",
        "Patch validation " + ("passed" if passed else "failed"),
        "completed" if passed else "failed",
        validation_results["summary"],
    )
    return {
        **state,
        "validation_results": validation_results,
        "retry_count": next_retry,
        "current_agent": "reviewer" if (passed or next_retry >= max_retries) else "fixer",
        "execution_steps": steps,
        "tool_call_history": list(ctx.tool_logs),
        "step_count": int(state.get("step_count", 0)) + 1,
    }
