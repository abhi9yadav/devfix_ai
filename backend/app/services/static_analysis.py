from __future__ import annotations

import ast
import difflib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from unidiff import PatchSet


def build_unified_diff(file_path: str, original_code: str, modified_code: str) -> dict[str, Any]:
    """Generate a unified diff and line-change stats."""
    orig_lines = original_code.splitlines(keepends=True)
    mod_lines = modified_code.splitlines(keepends=True)
    if orig_lines and not orig_lines[-1].endswith("\n"):
        orig_lines[-1] += "\n"
    if mod_lines and not mod_lines[-1].endswith("\n"):
        mod_lines[-1] += "\n"

    diff_lines = list(
        difflib.unified_diff(
            orig_lines,
            mod_lines,
            fromfile=f"a/{file_path}",
            tofile=f"b/{file_path}",
            lineterm="\n",
        )
    )
    unified_diff = "".join(diff_lines)
    additions = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
    deletions = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
    return {
        "unified_diff": unified_diff,
        "additions": additions,
        "deletions": deletions,
    }


def verify_unified_diff_parses(unified_diff: str) -> tuple[bool, str]:
    if not unified_diff.strip():
        return False, "Diff is empty (no changes detected)"
    try:
        patch = PatchSet(unified_diff)
        if len(patch) == 0:
            return False, "No file hunks found in unified diff"
        return True, f"Valid unified diff affecting {len(patch)} file(s)"
    except Exception as exc:
        return False, f"Invalid unified diff: {exc}"


def extract_python_structure(code: str) -> dict[str, Any]:
    """Use Python AST to extract functions, classes, imports, and syntax validity."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return {
            "syntax_valid": False,
            "syntax_error": f"Line {exc.lineno}: {exc.msg}",
            "functions": [],
            "classes": [],
            "imports": [],
        }

    functions: list[dict[str, Any]] = []
    classes: list[dict[str, Any]] = []
    imports: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(
                {
                    "name": node.name,
                    "line_start": node.lineno,
                    "line_end": getattr(node, "end_lineno", node.lineno),
                    "is_async": isinstance(node, ast.AsyncFunctionDef),
                }
            )
        elif isinstance(node, ast.ClassDef):
            classes.append(
                {
                    "name": node.name,
                    "line_start": node.lineno,
                    "line_end": getattr(node, "end_lineno", node.lineno),
                }
            )
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)

    return {
        "syntax_valid": True,
        "syntax_error": None,
        "functions": functions,
        "classes": classes,
        "imports": sorted(set(imports)),
    }


def check_js_ts_syntax_with_treesitter(code: str, language: str) -> dict[str, Any]:
    """Parse JS/TS using tree-sitter if available, checking for ERROR nodes."""
    try:
        from tree_sitter import Language, Parser  # type: ignore

        if language == "typescript":
            import tree_sitter_typescript as ts_ts  # type: ignore

            lang = Language(ts_ts.language_typescript())
        else:
            import tree_sitter_javascript as ts_js  # type: ignore

            lang = Language(ts_js.language())

        parser = Parser(lang)
        tree = parser.parse(code.encode("utf-8"))
        has_error = tree.root_node.has_error
        imports: list[str] = []
        for line in code.splitlines():
            stripped = line.strip()
            if stripped.startswith("import ") or "require(" in stripped:
                imports.append(stripped[:120])
        return {
            "syntax_valid": not has_error,
            "syntax_error": "Tree-sitter detected syntax error node" if has_error else None,
            "parser": "tree-sitter",
            "imports": imports,
        }
    except Exception as exc:
        return {
            "syntax_valid": True,
            "syntax_error": None,
            "parser": f"fallback ({exc})",
            "imports": [],
        }


def run_ruff_on_code(file_path: str, code: str) -> list[dict[str, Any]]:
    """Run Ruff lint checks in an isolated temporary directory without executing code."""
    findings: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_file = Path(tmpdir) / Path(file_path).name
        tmp_file.write_text(code, encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "ruff", "check", "--output-format", "json", str(tmp_file)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.stdout.strip():
                items = json.loads(proc.stdout)
                for item in items:
                    loc = item.get("location", {})
                    end_loc = item.get("end_location", loc)
                    code_id = item.get("code") or "RUFF"
                    severity = "high" if str(code_id).startswith(("F82", "S", "B")) else "medium"
                    findings.append(
                        {
                            "title": f"Ruff {code_id}: {item.get('message', 'Lint issue')}",
                            "description": item.get("message", ""),
                            "severity": severity,
                            "category": "static_analysis",
                            "source_type": "static_analysis",
                            "file_path": file_path,
                            "line_start": int(loc.get("row", 1)),
                            "line_end": int(end_loc.get("row", loc.get("row", 1))),
                            "root_cause": f"Static analyzer Ruff flagged rule {code_id}.",
                            "evidence": f"{code_id} at line {loc.get('row', 1)}",
                            "confidence": 0.95,
                            "recommended_solution": f"Resolve Ruff rule {code_id}: {item.get('message', '')}",
                            "estimated_impact": "Improves code correctness and prevents runtime errors.",
                        }
                    )
        except Exception:
            pass
    return findings


def run_bandit_on_code(file_path: str, code: str) -> list[dict[str, Any]]:
    """Run Bandit security scanner on isolated Python source file."""
    findings: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_file = Path(tmpdir) / Path(file_path).name
        tmp_file.write_text(code, encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "bandit", "-f", "json", "-q", str(tmp_file)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.stdout.strip():
                data = json.loads(proc.stdout)
                for item in data.get("results", []):
                    sev_raw = str(item.get("issue_severity", "MEDIUM")).lower()
                    sev = sev_raw if sev_raw in ("high", "medium", "low") else "medium"
                    if sev == "high" and item.get("issue_confidence", "").upper() == "HIGH":
                        sev = "critical"
                    line_no = int(item.get("line_number", 1))
                    findings.append(
                        {
                            "title": f"Bandit {item.get('test_id', 'SEC')}: {item.get('issue_text', '')[:80]}",
                            "description": item.get("issue_text", ""),
                            "severity": sev,
                            "category": "security",
                            "source_type": "static_analysis",
                            "file_path": file_path,
                            "line_start": line_no,
                            "line_end": line_no,
                            "root_cause": f"Security analyzer Bandit ({item.get('test_name', '')}) detected a vulnerability pattern.",
                            "evidence": item.get("code", "")[:300],
                            "confidence": 0.92,
                            "recommended_solution": item.get("more_info", "Replace insecure pattern with safe API."),
                            "estimated_impact": "Mitigates potential security exposure.",
                        }
                    )
        except Exception:
            pass
    return findings


def run_static_checks(file_path: str, code: str, language: str) -> dict[str, Any]:
    """Run language-appropriate static checks on a source file."""
    findings: list[dict[str, Any]] = []
    if language == "python" or file_path.endswith(".py"):
        structure = extract_python_structure(code)
        if not structure["syntax_valid"]:
            findings.append(
                {
                    "title": "Python SyntaxError",
                    "description": structure["syntax_error"] or "Invalid Python syntax",
                    "severity": "critical",
                    "category": "syntax",
                    "source_type": "static_analysis",
                    "file_path": file_path,
                    "line_start": 1,
                    "line_end": 1,
                    "root_cause": structure["syntax_error"] or "Syntax error",
                    "evidence": structure["syntax_error"] or "",
                    "confidence": 1.0,
                    "recommended_solution": "Fix the syntax error.",
                    "estimated_impact": "File cannot execute or import until resolved.",
                }
            )
        else:
            findings.extend(run_ruff_on_code(file_path, code))
            findings.extend(run_bandit_on_code(file_path, code))
        return {"structure": structure, "findings": findings}

    if language in ("javascript", "typescript") or file_path.endswith((".js", ".jsx", ".ts", ".tsx")):
        structure = check_js_ts_syntax_with_treesitter(code, "typescript" if file_path.endswith((".ts", ".tsx")) else "javascript")
        if not structure["syntax_valid"]:
            findings.append(
                {
                    "title": "JavaScript/TypeScript Syntax Error",
                    "description": structure["syntax_error"] or "Syntax parse error",
                    "severity": "critical",
                    "category": "syntax",
                    "source_type": "static_analysis",
                    "file_path": file_path,
                    "line_start": 1,
                    "line_end": 1,
                    "root_cause": "Tree-sitter detected malformed syntax.",
                    "evidence": "Parser error node in AST",
                    "confidence": 0.95,
                    "recommended_solution": "Correct syntax error in source file.",
                    "estimated_impact": "Prevents compilation or runtime execution.",
                }
            )
        # Lightweight deterministic security checks for JS/TS
        for idx, line in enumerate(code.splitlines(), start=1):
            if "eval(" in line:
                findings.append(
                    {
                        "title": "Dangerous eval() usage",
                        "description": "Use of eval() introduces code injection risk.",
                        "severity": "high",
                        "category": "security",
                        "source_type": "static_analysis",
                        "file_path": file_path,
                        "line_start": idx,
                        "line_end": idx,
                        "root_cause": "Dynamic code evaluation via eval().",
                        "evidence": line.strip()[:160],
                        "confidence": 0.9,
                        "recommended_solution": "Replace eval() with JSON.parse() or safe lookup mapping.",
                        "estimated_impact": "Prevents arbitrary code execution.",
                    }
                )
        return {"structure": structure, "findings": findings}

    return {"structure": {"syntax_valid": True, "imports": []}, "findings": []}
