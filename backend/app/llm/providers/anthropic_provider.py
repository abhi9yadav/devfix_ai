from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.security import scrub_secret_from_text
from app.llm.capability_checker import capability_checker
from app.llm.exceptions import (
    BillingRestrictionError,
    ContextOverflowError,
    InvalidAPIKeyError,
    LLMGatewayError,
    MalformedRequestError,
    ModelUnavailableError,
    PermissionRestrictionError,
    ProviderUnavailableError,
    RateLimitError,
    RequestTimeoutError,
    StreamingInterruptedError,
)
from app.llm.providers.base import BaseLLMProvider
from app.llm.schemas import ModelMetadata

ANTHROPIC_VERSION = "2023-06-01"


class AnthropicProvider(BaseLLMProvider):
    """Native adapter for Anthropic Messages API (/v1/messages & /v1/models)."""

    provider_name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.anthropic.com/v1",
        provider_config_id: str = "",
        display_name: str = "Anthropic",
        is_free: bool = False,
        timeout_seconds: float | None = None,
    ) -> None:
        self.display_name = display_name
        self.is_free = is_free
        super().__init__(
            api_key=api_key,
            base_url=base_url,
            provider_config_id=provider_config_id,
            timeout_seconds=timeout_seconds,
        )

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

    def _translate_messages(
        self, messages: list[dict[str, Any]]
    ) -> tuple[str, list[dict[str, Any]]]:
        system_parts: list[str] = []
        translated: list[dict[str, Any]] = []
        for msg in messages:
            role = str(msg.get("role", "user"))
            content = msg.get("content")
            if role == "system":
                if content:
                    system_parts.append(str(content))
                continue
            if role == "tool":
                translated.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": str(msg.get("tool_call_id") or "call_1"),
                                "content": str(content or ""),
                            }
                        ],
                    }
                )
                continue
            if role == "assistant" and msg.get("tool_calls"):
                blocks: list[dict[str, Any]] = []
                if content:
                    blocks.append({"type": "text", "text": str(content)})
                for tc in msg["tool_calls"]:
                    fn = tc.get("function") or {}
                    raw_args = fn.get("arguments", "{}")
                    if isinstance(raw_args, str):
                        try:
                            parsed_args = json.loads(raw_args)
                        except json.JSONDecodeError:
                            parsed_args = {}
                    else:
                        parsed_args = raw_args
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": str(tc.get("id") or "call_1"),
                            "name": str(fn.get("name") or ""),
                            "input": parsed_args,
                        }
                    )
                translated.append({"role": "assistant", "content": blocks})
                continue

            translated.append(
                {
                    "role": "assistant" if role == "assistant" else "user",
                    "content": str(content or ""),
                }
            )
        return "\n\n".join(system_parts), translated

    def _translate_tools(self, tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
        if not tools:
            return None
        out: list[dict[str, Any]] = []
        for t in tools:
            fn = t.get("function") if t.get("type") == "function" else t
            if not isinstance(fn, dict) or not fn.get("name"):
                continue
            out.append(
                {
                    "name": str(fn["name"]),
                    "description": str(fn.get("description") or ""),
                    "input_schema": fn.get("parameters")
                    or {"type": "object", "properties": {}},
                }
            )
        return out or None

    def _map_http_error(self, status_code: int, body_text: str, model: str) -> LLMGatewayError:
        safe_msg = scrub_secret_from_text(body_text[:300], self.api_key)
        lower = safe_msg.lower()
        if status_code == 401:
            return InvalidAPIKeyError(f"Invalid Anthropic API key: {safe_msg}", provider="anthropic")
        if status_code == 402 or "credit balance" in lower:
            return BillingRestrictionError(safe_msg, provider="anthropic", model=model)
        if status_code == 403:
            return PermissionRestrictionError(safe_msg, provider="anthropic", model=model)
        if status_code == 404 or "not_found" in lower:
            return ModelUnavailableError(safe_msg, provider="anthropic", model=model)
        if status_code == 429:
            return RateLimitError(safe_msg, provider="anthropic", model=model)
        if status_code == 400:
            if "prompt is too long" in lower or "context" in lower:
                return ContextOverflowError(safe_msg, provider="anthropic", model=model)
            return MalformedRequestError(safe_msg, provider="anthropic", model=model)
        if status_code in (500, 502, 503, 504, 529):
            return ProviderUnavailableError(
                safe_msg, status_code=status_code, provider="anthropic", model=model
            )
        return LLMGatewayError(safe_msg, status_code=status_code, provider="anthropic", model=model)

    async def fetch_models(self) -> list[ModelMetadata]:
        if not self.is_configured:
            raise InvalidAPIKeyError("Anthropic API key is not configured", provider="anthropic")
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            resp = await client.get(f"{self.base_url}/models", headers=self._headers())
        if resp.status_code >= 400:
            raise self._map_http_error(resp.status_code, resp.text, "")
        payload = resp.json()
        models: list[ModelMetadata] = []
        for raw in payload.get("data", []):
            norm = capability_checker.normalize_custom_model(
                raw,
                provider_type="anthropic",
                provider_config_id=self.provider_config_id,
                provider_display_name=self.display_name,
                api_protocol="anthropic_native",
                is_free=self.is_free,
            )
            if norm:
                models.append(norm)
        return models

    async def complete(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        json_mode: bool = False,
        temperature: float = 0.1,
        max_tokens: int = 2500,
    ) -> dict[str, Any]:
        if not self.is_configured:
            raise InvalidAPIKeyError("Anthropic API key is not configured", provider="anthropic")

        system_text, translated = self._translate_messages(messages)
        if json_mode:
            system_text = (
                f"{system_text}\n\nRespond strictly with valid JSON only (no markdown fences)."
            ).strip()

        body: dict[str, Any] = {
            "model": model,
            "messages": translated or [{"role": "user", "content": "Hello"}],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if system_text:
            body["system"] = system_text
        anthropic_tools = self._translate_tools(tools)
        if anthropic_tools:
            body["tools"] = anthropic_tools

        timeout = float(self.timeout_seconds or get_settings().llm_request_timeout)
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                resp = await client.post(
                    f"{self.base_url}/messages", headers=self._headers(), json=body
                )
        except httpx.TimeoutException as exc:
            raise RequestTimeoutError(
                f"Anthropic request timed out for {model}", provider="anthropic", model=model
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                scrub_secret_from_text(f"Anthropic network error: {exc}", self.api_key),
                status_code=503,
                provider="anthropic",
                model=model,
            ) from exc

        if resp.status_code >= 400:
            raise self._map_http_error(resp.status_code, resp.text, model)

        data = resp.json()
        latency_ms = int((time.monotonic() - started) * 1000)
        text_parts: list[str] = []
        tool_calls_out: list[dict[str, Any]] = []
        for block in data.get("content", []):
            btype = block.get("type")
            if btype == "text":
                text_parts.append(str(block.get("text") or ""))
            elif btype == "tool_use":
                tool_calls_out.append(
                    {
                        "id": str(block.get("id") or "call_1"),
                        "type": "function",
                        "function": {
                            "name": str(block.get("name") or ""),
                            "arguments": json.dumps(block.get("input") or {}),
                        },
                    }
                )
        usage = data.get("usage") or {}
        in_tok = int(usage.get("input_tokens") or 0)
        out_tok = int(usage.get("output_tokens") or 0)
        return {
            "content": "\n".join(text_parts).strip(),
            "tool_calls": tool_calls_out,
            "token_usage": {
                "prompt_tokens": in_tok,
                "completion_tokens": out_tok,
                "total_tokens": in_tok + out_tok,
            },
            "latency_ms": latency_ms,
            "quota_headers": self._parse_headers(resp.headers),
        }

    async def stream_complete(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.1,
        max_tokens: int = 2500,
    ) -> AsyncIterator[str]:
        if not self.is_configured:
            raise InvalidAPIKeyError("Anthropic API key is not configured", provider="anthropic")

        system_text, translated = self._translate_messages(messages)
        body: dict[str, Any] = {
            "model": model,
            "messages": translated or [{"role": "user", "content": "Hello"}],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
        }
        if system_text:
            body["system"] = system_text

        timeout = float(self.timeout_seconds or get_settings().llm_request_timeout)
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                async with client.stream(
                    "POST", f"{self.base_url}/messages", headers=self._headers(), json=body
                ) as resp:
                    if resp.status_code >= 400:
                        raw = await resp.aread()
                        raise self._map_http_error(resp.status_code, raw.decode("utf-8", "replace"), model)
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        raw_json = line[5:].strip()
                        if not raw_json or raw_json == "[DONE]":
                            continue
                        evt = json.loads(raw_json)
                        if evt.get("type") == "content_block_delta":
                            delta = evt.get("delta") or {}
                            if delta.get("type") == "text_delta" and delta.get("text"):
                                yield str(delta["text"])
        except LLMGatewayError:
            raise
        except Exception as exc:
            raise StreamingInterruptedError(
                scrub_secret_from_text(f"Anthropic stream interrupted: {exc}", self.api_key),
                provider="anthropic",
                model=model,
            ) from exc
