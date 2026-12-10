from __future__ import annotations

import sys
from pathlib import Path

# Allow importing backend app helpers cleanly
BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer  # mcp >= 2.0
except ImportError:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP as _MCPServer  # mcp < 2.0

from app.core.security import sanitize_repo_path  # noqa: E402
from app.services.github import DemoRepositoryReader, infer_language_from_path  # noqa: E402
from app.services.static_analysis import (  # noqa: E402
    build_unified_diff,
    extract_python_structure,
    run_static_checks,
    verify_unified_diff_parses,
)

mcp = _MCPServer("DevFix AI Safe Analysis Server")


@mcp.tool()
def list_demo_repository_files() -> list[dict]:
    """List safe, non-sensitive files in the bundled DevFix demo repository."""
    return DemoRepositoryReader().get_tree()


@mcp.tool()
def read_demo_repository_file(file_path: str) -> dict:
    """Safely read a file from the demo repository with path-traversal and secret-redaction guards."""
    clean = sanitize_repo_path(file_path)
    return DemoRepositoryReader().get_file_content(clean)


@mcp.tool()
def analyze_source_code(file_path: str, code: str) -> dict:
    """Analyze source code AST and run deterministic static checks (Ruff, Bandit, Tree-sitter)."""
    clean = sanitize_repo_path(file_path)
    lang = infer_language_from_path(clean)
    return run_static_checks(clean, code, lang)


@mcp.tool()
def extract_python_ast(code: str) -> dict:
    """Extract functions, classes, imports, and syntax validity from Python source code."""
    return extract_python_structure(code)


@mcp.tool()
def validate_unified_patch(file_path: str, original_code: str, modified_code: str) -> dict:
    """Generate a unified diff and verify syntax and static analysis checks on modified code."""
    clean = sanitize_repo_path(file_path)
    diff_info = build_unified_diff(clean, original_code, modified_code)
    diff_ok, diff_msg = verify_unified_diff_parses(diff_info["unified_diff"])
    lang = infer_language_from_path(clean)
    static_after = run_static_checks(clean, modified_code, lang)
    return {
        "unified_diff": diff_info["unified_diff"],
        "additions": diff_info["additions"],
        "deletions": diff_info["deletions"],
        "diff_valid": diff_ok,
        "diff_message": diff_msg,
        "syntax_valid": static_after.get("structure", {}).get("syntax_valid", True),
        "remaining_findings": static_after.get("findings", []),
    }


if __name__ == "__main__":
    mcp.run()
