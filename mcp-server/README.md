# DevFix AI MCP Server

Exposes DevFix AI's safe, read-only code analysis and patch validation tools via the Model Context Protocol (`stdio` transport).

## Available Tools
- `list_demo_repository_files`: Browse the bundled demo repository tree.
- `read_demo_repository_file`: Read files with path traversal & secret redaction guards.
- `analyze_source_code`: Run AST, Tree-sitter, Ruff, and Bandit static analysis.
- `extract_python_ast`: Inspect Python AST structure.
- `validate_unified_patch`: Build and validate unified diffs without executing untrusted code.

## Running Locally
```bash
backend/.venv/Scripts/python.exe mcp-server/server.py
```
