from __future__ import annotations

from typing import Any

from app.agents.state import DevFixGraphState, append_step, ensure_within_limits
from app.services.events import event_bus
from app.tools.registry import ToolContext, tool_registry


async def run_explorer(state: DevFixGraphState, ctx: ToolContext) -> DevFixGraphState:
    ensure_within_limits(state)
    session_id = state["session_id"]
    await event_bus.publish(
        session_id,
        "agent_changed",
        {"agent": "explorer", "summary": "Reading selected files, AST structures, and dependencies"},
    )

    selected_files = list(state.get("selected_files") or [])
    files_data: dict[str, dict[str, Any]] = {}
    all_imports: dict[str, list[str]] = {}
    languages: set[str] = set()
    entry_points: list[str] = []

    for path in selected_files:
        read_res = await tool_registry.execute("read_repository_file", {"file_path": path}, ctx)
        if not read_res.get("ok"):
            continue
        fdata = read_res["data"]
        languages.add(fdata.get("language", "plaintext"))
        ast_res = await tool_registry.execute(
            "analyze_code", {"file_path": path, "code": fdata["content"]}, ctx
        )
        ast_data = ast_res.get("data") or {}
        all_imports[path] = ast_data.get("imports", [])
        if any(name in path.lower() for name in ("main.", "app.", "index.", "server.")):
            entry_points.append(path)
        files_data[path] = {
            "content": fdata["content"],
            "language": fdata.get("language", "plaintext"),
            "sha": fdata.get("sha", ""),
            "structure": ast_data,
        }

    repo_context = {
        "languages": sorted(languages),
        "entry_points": entry_points,
        "dependencies": all_imports,
        "files": files_data,
    }

    steps = append_step(
        state,
        "explorer",
        "Repository context built",
        "completed",
        f"Inspected {len(files_data)} source files across {', '.join(sorted(languages)) or 'unknown'} language(s).",
    )
    return {
        **state,
        "repository_context": repo_context,
        "current_agent": "detector",
        "execution_steps": steps,
        "tool_call_history": list(ctx.tool_logs),
        "step_count": int(state.get("step_count", 0)) + 1,
    }
