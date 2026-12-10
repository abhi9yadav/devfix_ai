from __future__ import annotations

import pytest
from app.agents.state import ensure_within_limits
from app.services.llm import _extract_json_block
from app.tools.registry import ToolContext, tool_registry
from pydantic import ValidationError


@pytest.mark.asyncio
async def test_tool_schema_validation_rejects_invalid_args(fake_db):
    ctx = ToolContext(
        user_id="user-1",
        repository={"id": "r1", "full_name": "demo/app", "default_branch": "main", "is_demo": True},
        db=fake_db,
    )
    with pytest.raises(ValidationError):
        await tool_registry.execute("read_repository_file", {"file_path": ""}, ctx)


@pytest.mark.asyncio
async def test_mutating_github_tools_require_explicit_approval(fake_db):
    ctx = ToolContext(
        user_id="user-1",
        repository={"id": "r1", "full_name": "demo/app", "default_branch": "main", "is_demo": False},
        db=fake_db,
        allow_github_writes=False,
    )
    with pytest.raises(PermissionError):
        await tool_registry.execute(
            "create_branch",
            {"branch_name": "devfix/fix-1", "base_sha": "abc1234"},
            ctx,
        )


@pytest.mark.asyncio
async def test_validate_patch_detects_syntax_error_and_passes_valid_python(fake_db):
    ctx = ToolContext(
        user_id="user-1",
        repository={"id": "r1", "full_name": "demo/app", "default_branch": "main", "is_demo": True},
        db=fake_db,
    )
    orig = "def add(a, b):\n    return a - b\n"
    bad_mod = "def add(a, b)\n    return a + b\n"
    diff_res = await tool_registry.execute(
        "generate_patch",
        {"file_path": "calc.py", "original_code": orig, "modified_code": bad_mod},
        ctx,
    )
    bad_val = await tool_registry.execute(
        "validate_patch",
        {
            "file_path": "calc.py",
            "original_code": orig,
            "modified_code": bad_mod,
            "unified_diff": diff_res["data"]["unified_diff"],
        },
        ctx,
    )
    assert bad_val["data"]["passed"] is False

    good_mod = "def add(a, b):\n    return a + b\n"
    good_diff = await tool_registry.execute(
        "generate_patch",
        {"file_path": "calc.py", "original_code": orig, "modified_code": good_mod},
        ctx,
    )
    good_val = await tool_registry.execute(
        "validate_patch",
        {
            "file_path": "calc.py",
            "original_code": orig,
            "modified_code": good_mod,
            "unified_diff": good_diff["data"]["unified_diff"],
        },
        ctx,
    )
    assert good_val["data"]["passed"] is True


def test_agent_execution_limits_enforce_steps_and_token_budget():
    with pytest.raises(RuntimeError, match="step limit"):
        ensure_within_limits({"step_count": 999, "token_usage": {"total_tokens": 0}})
    with pytest.raises(RuntimeError, match="token budget"):
        ensure_within_limits({"step_count": 1, "token_usage": {"total_tokens": 999999}})


def test_extract_json_block_parses_fenced_llm_output():
    raw = 'Here is the result:\n```json\n{"issues": [{"title": "Off-by-one"}]}\n```'
    parsed = _extract_json_block(raw)
    assert parsed["issues"][0]["title"] == "Off-by-one"


@pytest.mark.asyncio
async def test_llm_client_falls_back_on_model_not_found(monkeypatch):
    import httpx
    from app.services.llm import LLMClient

    calls: list[str] = []

    class FakeResponse:
        def __init__(self, status_code: int, payload: dict, text: str = "") -> None:
            self.status_code = status_code
            self._payload = payload
            self.text = text

        def json(self) -> dict:
            return self._payload

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url: str, headers: dict, json: dict):
            calls.append(json["model"])
            if json["model"] == "llama-3.3-70b-versatile":
                return FakeResponse(
                    404,
                    {},
                    '{"error":{"message":"The model `llama-3.3-70b-versatile` does not exist","code":"model_not_found"}}',
                )
            return FakeResponse(
                200,
                {
                    "choices": [{"message": {"content": '{"ok": true}'}}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
                },
            )

        async def get(self, url: str, headers: dict):
            return FakeResponse(200, {"data": [{"id": "openai/gpt-oss-120b"}]})

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    client = LLMClient(provider="groq", model="llama-3.3-70b-versatile", api_key="gsk_test")
    parsed, usage = await client.generate_json("sys", "usr")
    assert parsed == {"ok": True}
    assert usage["total_tokens"] == 8
    assert calls == ["llama-3.3-70b-versatile", "openai/gpt-oss-120b"]
