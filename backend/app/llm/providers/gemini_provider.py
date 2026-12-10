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


class GeminiProvider(BaseLLMProvider):
    """Native adapter for Google Gemini Generative Language API (/v1beta)."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        provider_config_id: str = "",
        display_name: str = "Google Gemini",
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
        # Pass API key strictly via header rather than URL query parameters.
        return {
            "x-goog-api-key": self.api_key,
            "content-type": "application/json",
        }

    def _translate_messages(
        self, messages: list[dict[str, Any]]
    ) -> tuple[str, list[dict[str, Any]]]:
        system_parts: list[str] = []
        contents: list[dict[str, Any]] = []
        for msg in messages:
            role = str(msg.get("role", "user"))
            content = msg.get("content")
            if role == "system":
                if content:
                    system_parts.append(str(content))
                continue
            if role == "assistant":
                parts: list[dict[str, Any]] = []
                if content:
                    parts.append({"text": str(content)})
                for tc in msg.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    raw_args = fn.get("arguments", "{}")
                    if isinstance(raw_args, str):
                        try:
                            args_obj = json.loads(raw_args)
                        except json.JSONDecodeError:
                            args_obj = {}
                    else:
                        args_obj = raw_args
                    parts.append(
                        {"functionCall": {"name": str(fn.get("name") or ""), "args": args_obj}}
                    )
                if parts:
                    contents.append({"role": "model", "parts": parts})
                continue
            if role == "tool":
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "functionResponse": {
                                    "name": str(msg.get("name") or "tool"),
                                    "response": {"result": str(content or "")},
                                }
                            }
                        ],
                    }
                )
                continue
            contents.append({"role": "user", "parts": [{"text": str(content or "")}]})
        return "\n\n".join(system_parts), contents

    def _translate_tools(self, tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
        if not tools:
            return None
        decls: list[dict[str, Any]] = []
        for t in tools:
            fn = t.get("function") if t.get("type") == "function" else t
            if not isinstance(fn, dict) or not fn.get("name"):
                continue
            decls.append(
                {
                    "name": str(fn["name"]),
                    "description": str(fn.get("description") or ""),
                    "parameters": fn.get("parameters") or {"type": "object", "properties": {}},
                }
            )
        return [{"functionDeclarations": decls}] if decls else None

    def _map_http_error(self, status_code: int, body_text: str, model: str) -> LLMGatewayError:
        safe_msg = scrub_secret_from_text(body_text[:300], self.api_key)
        lower = safe_msg.lower()
        if status_code in (401,) or "api_key_invalid" in lower or "api key not valid" in lower:
            return InvalidAPIKeyError(f"Invalid Gemini API key: {safe_msg}", provider="gemini")
        if status_code == 402 or "billing" in lower:
            return BillingRestrictionError(safe_msg, provider="gemini", model=model)
        if status_code == 403:
            return PermissionRestrictionError(safe_msg, provider="gemini", model=model)
        if status_code == 404 or "is not found" in lower:
            return ModelUnavailableError(safe_msg, provider="gemini", model=model)
        if status_code == 429 or "resource_exhausted" in lower or "quota" in lower:
            return RateLimitError(safe_msg, provider="gemini", model=model)
        if status_code == 400:
            if "token" in lower and ("exceed" in lower or "limit" in lower):
                return ContextOverflowError(safe_msg, provider="gemini", model=model)
            return MalformedRequestError(safe_msg, provider="gemini", model=model)
        if status_code >= 500:
            return ProviderUnavailableError(
                safe_msg, status_code=status_code, provider="gemini", model=model
            )
        return LLMGatewayError(safe_msg, status_code=status_code, provider="gemini", model=model)

    async def fetch_models(self) -> list[ModelMetadata]:
        if not self.is_configured:
            raise InvalidAPIKeyError("Gemini API key is not configured", provider="gemini")
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            resp = await client.get(f"{self.base_url}/models", headers=self._headers())
        if resp.status_code >= 400:
            raise self._map_http_error(resp.status_code, resp.text, "")
        payload = resp.json()
        models: list[ModelMetadata] = []
        for raw in payload.get("models", []):
            methods = raw.get("supportedGenerationMethods") or []
            if "generateContent" not in methods:
                continue
            model_name = str(raw.get("name") or "").removeprefix("models/")
            norm_input = {
                "id": model_name,
                "display_name": raw.get("displayName") or model_name,
                "input_token_limit": raw.get("inputTokenLimit"),
                "output_token_limit": raw.get("outputTokenLimit"),
            }
            norm = capability_checker.normalize_custom_model(
                norm_input,
                provider_type="gemini",
                provider_config_id=self.provider_config_id,
                provider_display_name=self.display_name,
                api_protocol="gemini_native",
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
            raise InvalidAPIKeyError("Gemini API key is not configured", provider="gemini")

        clean_model = model.removeprefix("models/")
        system_text, contents = self._translate_messages(messages)
        gen_config: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        }
        if json_mode and not tools:
            gen_config["responseMimeType"] = "application/json"

        body: dict[str, Any] = {
            "contents": contents or [{"role": "user", "parts": [{"text": "Hello"}]}],
            "generationConfig": gen_config,
        }
        if system_text:
            body["systemInstruction"] = {"parts": [{"text": system_text}]}
        gem_tools = self._translate_tools(tools)
        if gem_tools:
            body["tools"] = gem_tools

        timeout = float(self.timeout_seconds or get_settings().llm_request_timeout)
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                resp = await client.post(
                    f"{self.base_url}/models/{clean_model}:generateContent",
                    headers=self._headers(),
                    json=body,
                )
        except httpx.TimeoutException as exc:
            raise RequestTimeoutError(
                f"Gemini request timed out for {clean_model}", provider="gemini", model=clean_model
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                scrub_secret_from_text(f"Gemini network error: {exc}", self.api_key),
                status_code=503,
                provider="gemini",
                model=clean_model,
            ) from exc

        if resp.status_code >= 400:
            raise self._map_http_error(resp.status_code, resp.text, clean_model)

        data = resp.json()
        latency_ms = int((time.monotonic() - started) * 1000)
        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text_parts: list[str] = []
        tool_calls_out: list[dict[str, Any]] = []
        for idx, part in enumerate(parts):
            if "text" in part:
                text_parts.append(str(part["text"] or ""))
            elif "functionCall" in part:
                fc = part["functionCall"] or {}
                tool_calls_out.append(
                    {
                        "id": f"call_{idx + 1}",
                        "type": "function",
                        "function": {
                            "name": str(fc.get("name") or ""),
                            "arguments": json.dumps(fc.get("args") or {}),
                        },
                    }
                )
        usage_meta = data.get("usageMetadata") or {}
        in_tok = int(usage_meta.get("promptTokenCount") or 0)
        out_tok = int(usage_meta.get("candidatesTokenCount") or 0)
        tot_tok = int(usage_meta.get("totalTokenCount") or (in_tok + out_tok))
        return {
            "content": "\n".join(text_parts).strip(),
            "tool_calls": tool_calls_out,
            "token_usage": {
                "prompt_tokens": in_tok,
                "completion_tokens": out_tok,
                "total_tokens": tot_tok,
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
            raise InvalidAPIKeyError("Gemini API key is not configured", provider="gemini")

        clean_model = model.removeprefix("models/")
        system_text, contents = self._translate_messages(messages)
        body: dict[str, Any] = {
            "contents": contents or [{"role": "user", "parts": [{"text": "Hello"}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system_text:
            body["systemInstruction"] = {"parts": [{"text": system_text}]}

        timeout = float(self.timeout_seconds or get_settings().llm_request_timeout)
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/models/{clean_model}:streamGenerateContent?alt=sse",
                    headers=self._headers(),
                    json=body,
                ) as resp:
                    if resp.status_code >= 400:
                        raw = await resp.aread()
                        raise self._map_http_error(
                            resp.status_code, raw.decode("utf-8", "replace"), clean_model
                        )
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        raw_json = line[5:].strip()
                        if not raw_json or raw_json == "[DONE]":
                            continue
                        evt = json.loads(raw_json)
                        cands = evt.get("candidates") or []
                        if not cands:
                            continue
                        for part in (cands[0].get("content") or {}).get("parts") or []:
                            if part.get("text"):
                                yield str(part["text"])
        except LLMGatewayError:
            raise
        except Exception as exc:
            raise StreamingInterruptedError(
                scrub_secret_from_text(f"Gemini stream interrupted: {exc}", self.api_key),
                provider="gemini",
                model=clean_model,
            ) from exc
