from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.security import redact_secrets, sanitize_repo_path
from app.services.events import event_bus
from app.services.github import GitHubAPIError, GitHubService, infer_language_from_path
from app.services.repo_access import (
    check_repo_write_access,
    fetch_repo_file,
    fetch_repo_head_sha,
    fetch_repo_tree,
    get_user_github_token,
)
from app.services.static_analysis import (
    build_unified_diff,
    check_js_ts_syntax_with_treesitter,
    extract_python_structure,
    run_static_checks,
    verify_unified_diff_parses,
)


@dataclass
class ToolContext:
    user_id: str
    repository: dict[str, Any]
    db: AsyncIOMotorDatabase
    session_id: str = ""
    allow_github_writes: bool = False
    cached_files: dict[str, str] = field(default_factory=dict)
    tool_logs: list[dict[str, Any]] = field(default_factory=list)


class ToolSpec(BaseModel):
    name: str
    description: str
    input_schema: type[BaseModel]
    requires_approval: bool = False
    timeout_seconds: float = 20.0


# --- Tool Input Schemas ---


class EmptyInput(BaseModel):
    pass


class ReadFileInput(BaseModel):
    file_path: str = Field(..., min_length=1, max_length=400)


class SearchCodeInput(BaseModel):
    query: str = Field(..., min_length=1, max_length=200)
    max_results: int = Field(default=20, ge=1, le=50)


class CodeAnalysisInput(BaseModel):
    file_path: str
    code: str | None = None


class GeneratePatchInput(BaseModel):
    file_path: str
    original_code: str
    modified_code: str


class ValidatePatchInput(BaseModel):
    file_path: str
    original_code: str
    modified_code: str
    unified_diff: str


class RunTestsInput(BaseModel):
    target_path: str = ""


class CreateBranchInput(BaseModel):
    branch_name: str = Field(..., min_length=3, max_length=120)
    base_sha: str = Field(..., min_length=7, max_length=64)


class CommitChangesInput(BaseModel):
    branch_name: str
    file_path: str
    modified_code: str
    commit_message: str = Field(..., min_length=3, max_length=300)
    file_sha: str


class CreatePRInput(BaseModel):
    title: str = Field(..., min_length=3, max_length=250)
    body: str
    head_branch: str
    base_branch: str


class ToolRegistry:
    """Modular, LLM-independent tool registry with schema validation, timeouts, and audit logs."""

    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}
        self._handlers: dict[str, Callable[[BaseModel, ToolContext], Awaitable[dict[str, Any]]]] = {}
        self._register_builtin_tools()

    def register(
        self,
        spec: ToolSpec,
        handler: Callable[[Any, ToolContext], Awaitable[dict[str, Any]]],
    ) -> None:
        self._specs[spec.name] = spec
        self._handlers[spec.name] = handler

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": s.name,
                "description": s.description,
                "parameters": s.input_schema.model_json_schema(),
                "requires_approval": s.requires_approval,
            }
            for s in self._specs.values()
        ]

    async def execute(
        self,
        name: str,
        raw_args: dict[str, Any],
        ctx: ToolContext,
    ) -> dict[str, Any]:
        if name not in self._specs:
            raise ValueError(f"Unknown tool '{name}'")
        spec = self._specs[name]
        if spec.requires_approval and not ctx.allow_github_writes:
            raise PermissionError(
                f"Tool '{name}' performs GitHub writes and requires explicit human approval"
            )

        validated = spec.input_schema(**raw_args)
        started_at = time.monotonic()
        ts = datetime.now(UTC).isoformat()

        if ctx.session_id:
            await event_bus.publish(
                ctx.session_id,
                "tool_called",
                {
                    "tool_name": name,
                    "status": "started",
                    "duration_ms": 0,
                    "summary": f"Running {name}...",
                    "timestamp": ts,
                },
            )

        try:
            result = await asyncio.wait_for(
                self._handlers[name](validated, ctx),
                timeout=spec.timeout_seconds,
            )
            duration_ms = int((time.monotonic() - started_at) * 1000)
            log_entry = {
                "tool_name": name,
                "status": "completed",
                "duration_ms": duration_ms,
                "summary": result.get("summary", f"{name} completed"),
                "timestamp": datetime.now(UTC).isoformat(),
            }
            ctx.tool_logs.append(log_entry)
            if ctx.session_id:
                await event_bus.publish(ctx.session_id, "tool_called", log_entry)
            return {"ok": True, "data": result}
        except Exception as exc:
            duration_ms = int((time.monotonic() - started_at) * 1000)
            safe_err, _ = redact_secrets(str(exc))
            log_entry = {
                "tool_name": name,
                "status": "failed",
                "duration_ms": duration_ms,
                "summary": f"{name} failed: {safe_err[:180]}",
                "timestamp": datetime.now(UTC).isoformat(),
            }
            ctx.tool_logs.append(log_entry)
            if ctx.session_id:
                await event_bus.publish(ctx.session_id, "tool_called", log_entry)
            return {"ok": False, "error": safe_err}

    def _register_builtin_tools(self) -> None:
        self.register(
            ToolSpec(
                name="get_repository_metadata",
                description="Fetch repository metadata, default branch, and current HEAD commit SHA.",
                input_schema=EmptyInput,
            ),
            _tool_get_repository_metadata,
        )
        self.register(
            ToolSpec(
                name="get_repository_tree",
                description="Fetch filtered repository file and folder tree.",
                input_schema=EmptyInput,
            ),
            _tool_get_repository_tree,
        )
        self.register(
            ToolSpec(
                name="read_repository_file",
                description="Safely read a repository source file with secret redaction and size limits.",
                input_schema=ReadFileInput,
            ),
            _tool_read_repository_file,
        )
        self.register(
            ToolSpec(
                name="search_repository_code",
                description="Search cached or sampled repository files for a keyword or symbol.",
                input_schema=SearchCodeInput,
            ),
            _tool_search_repository_code,
        )
        self.register(
            ToolSpec(
                name="get_file_dependencies",
                description="Extract imports and module dependencies from a source file.",
                input_schema=CodeAnalysisInput,
            ),
            _tool_get_file_dependencies,
        )
        self.register(
            ToolSpec(
                name="analyze_code",
                description="Parse source code AST to extract functions, classes, and syntax validity.",
                input_schema=CodeAnalysisInput,
            ),
            _tool_analyze_code,
        )
        self.register(
            ToolSpec(
                name="run_static_analysis",
                description="Run deterministic static analyzers (AST, Tree-sitter, Ruff, Bandit).",
                input_schema=CodeAnalysisInput,
                timeout_seconds=30.0,
            ),
            _tool_run_static_analysis,
        )
        self.register(
            ToolSpec(
                name="generate_patch",
                description="Generate a unified diff and change statistics from original and modified code.",
                input_schema=GeneratePatchInput,
            ),
            _tool_generate_patch,
        )
        self.register(
            ToolSpec(
                name="validate_patch",
                description="Validate diff application, syntax validity, and static analysis checks.",
                input_schema=ValidatePatchInput,
                timeout_seconds=30.0,
            ),
            _tool_validate_patch,
        )
        self.register(
            ToolSpec(
                name="run_tests",
                description="Execute repository tests only inside an isolated sandbox when available.",
                input_schema=RunTestsInput,
            ),
            _tool_run_tests,
        )
        self.register(
            ToolSpec(
                name="check_repository_permissions",
                description="Verify GitHub push/write permissions for the target repository.",
                input_schema=EmptyInput,
            ),
            _tool_check_repository_permissions,
        )
        self.register(
            ToolSpec(
                name="create_branch",
                description="Create a new feature branch on GitHub from a verified base commit SHA.",
                input_schema=CreateBranchInput,
                requires_approval=True,
            ),
            _tool_create_branch,
        )
        self.register(
            ToolSpec(
                name="commit_changes",
                description="Commit approved file changes to a non-default feature branch.",
                input_schema=CommitChangesInput,
                requires_approval=True,
            ),
            _tool_commit_changes,
        )
        self.register(
            ToolSpec(
                name="create_pull_request",
                description="Create a GitHub pull request from the feature branch.",
                input_schema=CreatePRInput,
                requires_approval=True,
            ),
            _tool_create_pull_request,
        )


# --- Tool Implementations ---


async def _tool_get_repository_metadata(_: EmptyInput, ctx: ToolContext) -> dict[str, Any]:
    repo = ctx.repository
    head_sha = await fetch_repo_head_sha(repo, ctx.user_id, ctx.db)
    return {
        "full_name": repo["full_name"],
        "default_branch": repo["default_branch"],
        "language": repo.get("language", "Unknown"),
        "is_demo": bool(repo.get("is_demo", False)),
        "base_commit_sha": head_sha,
        "summary": f"Metadata loaded for {repo['full_name']} @ {head_sha[:7]}",
    }


async def _tool_get_repository_tree(_: EmptyInput, ctx: ToolContext) -> dict[str, Any]:
    nodes = await fetch_repo_tree(ctx.repository, ctx.user_id, ctx.db)
    blobs = [n for n in nodes if n["type"] == "blob"]
    return {
        "total_nodes": len(nodes),
        "file_count": len(blobs),
        "files": [n["path"] for n in blobs],
        "summary": f"Retrieved {len(blobs)} source files in tree",
    }


async def _tool_read_repository_file(args: ReadFileInput, ctx: ToolContext) -> dict[str, Any]:
    clean_path = sanitize_repo_path(args.file_path)
    data = await fetch_repo_file(ctx.repository, clean_path, ctx.user_id, ctx.db, redact=True)
    ctx.cached_files[clean_path] = data["content"]
    return {
        **data,
        "summary": f"Read {clean_path} ({data['size']} bytes)",
    }


async def _tool_search_repository_code(args: SearchCodeInput, ctx: ToolContext) -> dict[str, Any]:
    needle = args.query.lower()
    matches: list[dict[str, Any]] = []
    for path, content in ctx.cached_files.items():
        for idx, line in enumerate(content.splitlines(), start=1):
            if needle in line.lower():
                matches.append({"file_path": path, "line": idx, "snippet": line.strip()[:160]})
                if len(matches) >= args.max_results:
                    break
        if len(matches) >= args.max_results:
            break
    return {
        "query": args.query,
        "matches": matches,
        "summary": f"Found {len(matches)} matches for '{args.query}'",
    }


async def _load_code(args: CodeAnalysisInput, ctx: ToolContext) -> tuple[str, str, str]:
    clean_path = sanitize_repo_path(args.file_path)
    if args.code is not None:
        code = args.code
    elif clean_path in ctx.cached_files:
        code = ctx.cached_files[clean_path]
    else:
        data = await fetch_repo_file(ctx.repository, clean_path, ctx.user_id, ctx.db, redact=True)
        code = data["content"]
        ctx.cached_files[clean_path] = code
    return clean_path, code, infer_language_from_path(clean_path)


async def _tool_get_file_dependencies(args: CodeAnalysisInput, ctx: ToolContext) -> dict[str, Any]:
    clean_path, code, lang = await _load_code(args, ctx)
    if lang == "python":
        info = extract_python_structure(code)
    else:
        info = check_js_ts_syntax_with_treesitter(code, lang)
    return {
        "file_path": clean_path,
        "imports": info.get("imports", []),
        "summary": f"Extracted {len(info.get('imports', []))} imports from {clean_path}",
    }


async def _tool_analyze_code(args: CodeAnalysisInput, ctx: ToolContext) -> dict[str, Any]:
    clean_path, code, lang = await _load_code(args, ctx)
    if lang == "python":
        info = extract_python_structure(code)
    else:
        info = check_js_ts_syntax_with_treesitter(code, lang)
    return {
        "file_path": clean_path,
        "language": lang,
        **info,
        "summary": f"Analyzed AST for {clean_path} (syntax_valid={info.get('syntax_valid')})",
    }


async def _tool_run_static_analysis(args: CodeAnalysisInput, ctx: ToolContext) -> dict[str, Any]:
    clean_path, code, lang = await _load_code(args, ctx)
    res = run_static_checks(clean_path, code, lang)
    findings = res.get("findings", [])
    return {
        "file_path": clean_path,
        "language": lang,
        "findings": findings,
        "summary": f"Static analysis found {len(findings)} issue(s) in {clean_path}",
    }


async def _tool_generate_patch(args: GeneratePatchInput, ctx: ToolContext) -> dict[str, Any]:
    clean_path = sanitize_repo_path(args.file_path)
    diff_info = build_unified_diff(clean_path, args.original_code, args.modified_code)
    return {
        "file_path": clean_path,
        **diff_info,
        "summary": f"Generated diff (+{diff_info['additions']}/-{diff_info['deletions']}) for {clean_path}",
    }


async def _tool_validate_patch(args: ValidatePatchInput, ctx: ToolContext) -> dict[str, Any]:
    clean_path = sanitize_repo_path(args.file_path)
    lang = infer_language_from_path(clean_path)
    checks: list[dict[str, str]] = []

    diff_ok, diff_msg = verify_unified_diff_parses(args.unified_diff)
    checks.append(
        {"name": "patch_apply_check", "status": "passed" if diff_ok else "failed", "details": diff_msg}
    )

    static_after = run_static_checks(clean_path, args.modified_code, lang)
    syntax_valid = bool(static_after.get("structure", {}).get("syntax_valid", True))
    syntax_err = static_after.get("structure", {}).get("syntax_error")
    checks.append(
        {
            "name": "syntax_ast_check",
            "status": "passed" if syntax_valid else "failed",
            "details": "Syntax tree valid" if syntax_valid else str(syntax_err or "Syntax error"),
        }
    )

    after_findings = static_after.get("findings", [])
    critical_after = [f for f in after_findings if f.get("severity") in ("critical", "high")]
    checks.append(
        {
            "name": "static_analysis_check",
            "status": "passed" if len(critical_after) == 0 else "failed",
            "details": (
                "No critical/high static analysis issues remain"
                if len(critical_after) == 0
                else f"{len(critical_after)} critical/high static findings remain: {critical_after[0].get('title')}"
            ),
        }
    )

    passed = all(c["status"] == "passed" for c in checks)
    return {
        "passed": passed,
        "checks": checks,
        "summary": "Patch validation passed" if passed else "Patch validation failed",
    }


async def _tool_run_tests(args: RunTestsInput, ctx: ToolContext) -> dict[str, Any]:
    settings = get_settings()
    if not settings.enable_docker_test_sandbox:
        return {
            "executed": False,
            "status": "skipped",
            "details": "Isolated container test sandbox is disabled in this environment; untrusted code is never executed on the host.",
            "summary": "Test execution skipped (isolated sandbox unavailable)",
        }
    return {
        "executed": False,
        "status": "skipped",
        "details": "No isolated runner image provisioned for this repository.",
        "summary": "Test execution skipped",
    }


async def _tool_check_repository_permissions(_: EmptyInput, ctx: ToolContext) -> dict[str, Any]:
    perms = await check_repo_write_access(ctx.user_id, ctx.repository, ctx.db)
    summary = (
        "Demo repository (read-only)"
        if perms.get("is_demo")
        else f"Write access={'granted' if perms.get('can_push') else 'denied'}"
    )
    return {**perms, "summary": summary}


async def _tool_create_branch(args: CreateBranchInput, ctx: ToolContext) -> dict[str, Any]:
    token = await get_user_github_token(
        ctx.user_id, ctx.db, repo=ctx.repository, require_repo_access=True
    )
    if not token:
        raise GitHubAPIError("GitHub App installation token missing", 401)
    gh = GitHubService()
    res = await gh.create_branch(
        ctx.repository["owner"],
        ctx.repository["name"],
        args.branch_name,
        args.base_sha,
        token,
    )
    return {"ref": res.get("ref"), "summary": f"Created branch {args.branch_name}"}


async def _tool_commit_changes(args: CommitChangesInput, ctx: ToolContext) -> dict[str, Any]:
    token = await get_user_github_token(
        ctx.user_id, ctx.db, repo=ctx.repository, require_repo_access=True
    )
    if not token:
        raise GitHubAPIError("GitHub App installation token missing", 401)
    gh = GitHubService()
    res = await gh.commit_file(
        ctx.repository["owner"],
        ctx.repository["name"],
        args.branch_name,
        args.file_path,
        args.modified_code,
        args.commit_message,
        args.file_sha,
        token,
        default_branch=ctx.repository.get("default_branch", "main"),
    )
    commit_sha = res.get("commit", {}).get("sha", "")
    return {"commit_sha": commit_sha, "summary": f"Committed {args.file_path} on {args.branch_name}"}


async def _tool_create_pull_request(args: CreatePRInput, ctx: ToolContext) -> dict[str, Any]:
    token = await get_user_github_token(
        ctx.user_id, ctx.db, repo=ctx.repository, require_repo_access=True
    )
    if not token:
        raise GitHubAPIError("GitHub App installation token missing", 401)
    gh = GitHubService()
    pr = await gh.create_pull_request(
        ctx.repository["owner"],
        ctx.repository["name"],
        args.title,
        args.body,
        args.head_branch,
        args.base_branch,
        token,
    )
    return {
        "pr_number": pr["number"],
        "pr_url": pr["html_url"],
        "summary": f"Opened PR #{pr['number']}",
    }


tool_registry = ToolRegistry()
