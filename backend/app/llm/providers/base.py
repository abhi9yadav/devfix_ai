from __future__ import annotations

import abc
import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI

from app.core.config import get_settings
from app.core.security import scrub_secret_from_text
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
    UnsupportedCapabilityError,
)
from app.llm.schemas import ModelMetadata, ProviderName


def sanitize_messages_for_provider(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Strip provider-specific metadata so message history remains portable across providers."""
    clean: list[dict[str, Any]] = []
    for msg in messages:
        role = str(msg.get("role", "user"))
        entry: dict[str, Any] = {"role": role}
        if msg.get("content") is not None:
            entry["content"] = msg["content"]
        if msg.get("name"):
            entry["name"] = msg["name"]
        if msg.get("tool_call_id"):
            entry["tool_call_id"] = msg["tool_call_id"]
        if role == "assistant" and msg.get("tool_calls"):
            normalized_calls = []
            for tc in msg["tool_calls"]:
                fn = tc.get("function") or {}
                args = fn.get("arguments", "{}")
                if not isinstance(args, str):
                    args = json.dumps(args)
                normalized_calls.append(
                    {
                        "id": str(tc.get("id", "call_1")),
                        "type": "function",
                        "function": {"name": str(fn.get("name", "")), "arguments": args},
                    }
                )
            entry["tool_calls"] = normalized_calls
        clean.append(entry)
    return clean


class BaseLLMProvider(abc.ABC):
    """Abstract base for AsyncOpenAI-backed LLM providers with centralized error mapping."""

    provider_name: ProviderName
    provider_config_id: str = ""
    timeout_seconds: float | None = None

    def __init__(
        self,
        api_key: str,
        base_url: str,
        default_headers: dict[str, str] | None = None,
        *,
        provider_config_id: str = "",
        timeout_seconds: float | None = None,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.base_url = base_url.rstrip("/")
        self.default_headers = default_headers or {}
        self.provider_config_id = provider_config_id
        self.timeout_seconds = timeout_seconds
        self._client: AsyncOpenAI | None = None
        self._http_client: httpx.AsyncClient | None = None

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def get_client(self) -> AsyncOpenAI:
        if not self.api_key:
            raise InvalidAPIKeyError(
                f"{self.provider_name} API key is not configured", provider=self.provider_name
            )
        if self._client is None:
            settings = get_settings()
            timeout = float(self.timeout_seconds or settings.llm_request_timeout)
            self._http_client = httpx.AsyncClient(timeout=timeout, follow_redirects=False)
            # Disable SDK-level retries (max_retries=0) & redirects so gateway controls routing & SSRF safety.
            self._client = AsyncOpenAI(
                api_key=self.api_key,
                base_url=self.base_url,
                max_retries=0,
                timeout=timeout,
                http_client=self._http_client,
                default_headers=self.default_headers or None,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            try:
                await self._client.close()
            except Exception:
                pass
            self._client = None
        if self._http_client is not None:
            try:
                await self._http_client.aclose()
            except Exception:
                pass
            self._http_client = None

    @abc.abstractmethod
    async def fetch_models(self) -> list[ModelMetadata]:
        """Dynamically fetch and normalize available models from provider."""

    async def list_models(self) -> list[ModelMetadata]:
        return await self.fetch_models()

    async def fetch_account_quota(self) -> dict[str, Any] | None:
        return None

    async def get_capabilities(self, model_id: str) -> dict[str, Any]:
        models = await self.list_models()
        found = next((m for m in models if m.model_id == model_id), None)
        if found:
            return {
                "supports_tool_calling": found.supports_tool_calling,
                "supports_structured_output": found.supports_structured_output,
                "supports_streaming": found.supports_streaming,
                "context_window": found.context_window,
                "max_output_tokens": found.max_output_tokens,
            }
        return {
            "supports_tool_calling": False,
            "supports_structured_output": False,
            "supports_streaming": True,
            "context_window": 32768,
            "max_output_tokens": 4096,
        }

    async def chat(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        json_mode: bool = False,
        temperature: float = 0.1,
        max_tokens: int = 2500,
    ) -> dict[str, Any]:
        return await self.complete(
            model=model,
            messages=messages,
            tools=tools,
            json_mode=json_mode,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    async def stream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.1,
        max_tokens: int = 2500,
    ) -> AsyncIterator[str]:
        async for chunk in self.stream_complete(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        ):
            yield chunk

    def normalize_response(self, raw: dict[str, Any]) -> dict[str, Any]:
        return {
            "content": raw.get("content", ""),
            "tool_calls": raw.get("tool_calls", []),
            "token_usage": raw.get(
                "token_usage",
                {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            ),
            "latency_ms": int(raw.get("latency_ms", 0)),
            "quota_headers": raw.get("quota_headers", {}),
        }

    def normalize_error(self, exc: Exception, model: str = "") -> LLMGatewayError:
        classified = self._classify_api_error(exc, model)
        safe_msg = scrub_secret_from_text(str(classified), self.api_key)
        classified.args = (safe_msg,)
        return classified

    async def test_connection(
        self,
        *,
        test_model_id: str | None = None,
        run_inference_test: bool = False,
    ) -> dict[str, Any]:
        if not self.is_configured:
            return {"ok": False, "provider": self.provider_name, "error": "API key not configured"}
        try:
            models = await self.list_models()
            quota = await self.fetch_account_quota()
            inference_ok: bool | None = None
            target_model = (test_model_id or "").strip() or (models[0].model_id if models else "")
            if (run_inference_test or not models) and target_model:
                res = await self.chat(
                    model=target_model,
                    messages=[{"role": "user", "content": "Reply with OK"}],
                    max_tokens=16,
                    temperature=0.0,
                )
                inference_ok = bool(res.get("content") is not None)
            return {
                "ok": True,
                "provider": self.provider_name,
                "model_count": len(models),
                "free_model_count": sum(1 for m in models if m.is_free),
                "models": [m.model_dump() for m in models[:100]],
                "inference_tested": inference_ok is not None,
                "inference_ok": inference_ok,
                "quota": quota,
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider": self.provider_name,
                "error": scrub_secret_from_text(str(exc), self.api_key),
            }

    def _parse_headers(self, headers: httpx.Headers | dict[str, Any] | None) -> dict[str, Any]:
        if not headers:
            return {}
        out: dict[str, Any] = {}
        for k, v in headers.items():
            lk = k.lower()
            if lk == "retry-after" or lk.startswith("x-ratelimit"):
                out[lk] = v
        return out

    def _classify_api_error(self, exc: Exception, model: str) -> LLMGatewayError:
        if isinstance(exc, (APITimeoutError, asyncio.TimeoutError)):
            return RequestTimeoutError(
                f"{self.provider_name} request timed out for {model}",
                provider=self.provider_name,
                model=model,
            )
        if isinstance(exc, APIConnectionError):
            return ProviderUnavailableError(
                f"{self.provider_name} connection error: {exc}",
                status_code=503,
                provider=self.provider_name,
                model=model,
            )
        if isinstance(exc, APIStatusError):
            status = int(exc.status_code)
            body_text = str(exc.message or "")
            body_dict: dict[str, Any] = {}
            if isinstance(exc.body, dict):
                body_dict = exc.body
            err_inner = body_dict.get("error") if isinstance(body_dict.get("error"), dict) else {}
            err_code = str(err_inner.get("code") or body_dict.get("code") or "")
            err_msg = str(err_inner.get("message") or body_text)
            metadata = err_inner.get("metadata") if isinstance(err_inner.get("metadata"), dict) else {}
            raw_meta = str(metadata.get("raw") or "")
            combined_msg = f"{err_msg} ({raw_meta[:180]})" if raw_meta else err_msg
            lower_msg = f"{err_code} {err_msg} {raw_meta}".lower()
            headers = self._parse_headers(getattr(exc.response, "headers", None))

            if status == 429:
                retry_after = 60
                ra_raw = headers.get("retry-after") or headers.get("x-ratelimit-reset-requests")
                if ra_raw:
                    try:
                        retry_after = max(1, int(float(str(ra_raw).rstrip("s"))))
                    except ValueError:
                        retry_after = 60
                scope = "model"
                if any(
                    tok in lower_msg
                    for tok in ("daily", "tpd", "rpd", "organization", "account", "tokens per day", "requests per day")
                ):
                    scope = "provider"
                return RateLimitError(
                    err_msg[:300],
                    provider=self.provider_name,
                    model=model,
                    retry_after_seconds=retry_after,
                    scope=scope,
                    error_code=err_code or "rate_limit_exceeded",
                )

            if status == 402 or "credit" in lower_msg or "insufficient" in lower_msg or "payment" in lower_msg:
                return BillingRestrictionError(err_msg[:300], provider=self.provider_name, model=model)

            if status == 401:
                return InvalidAPIKeyError(err_msg[:300], provider=self.provider_name)

            if status == 403:
                return PermissionRestrictionError(err_msg[:300], provider=self.provider_name, model=model)

            if status == 404 or "model_not_found" in lower_msg:
                return ModelUnavailableError(err_msg[:300], provider=self.provider_name, model=model)

            if status == 408:
                return RequestTimeoutError(err_msg[:300], provider=self.provider_name, model=model)

            if status in (500, 502, 503, 504):
                return ProviderUnavailableError(
                    err_msg[:300], status_code=status, provider=self.provider_name, model=model
                )

            if status == 400:
                if any(tok in lower_msg for tok in ("context length", "maximum context", "too many tokens", "context_length_exceeded")):
                    return ContextOverflowError(combined_msg[:300], provider=self.provider_name, model=model)
                if any(tok in lower_msg for tok in ("tool", "function calling", "tools is not supported")):
                    return UnsupportedCapabilityError(
                        combined_msg[:300],
                        provider=self.provider_name,
                        model=model,
                        capability="tool_calling",
                    )
                if "response_format" in lower_msg or "json_object" in lower_msg or "structured" in lower_msg:
                    return UnsupportedCapabilityError(
                        combined_msg[:300],
                        provider=self.provider_name,
                        model=model,
                        capability="structured_output",
                    )
                if "rate limit" in lower_msg or "quota" in lower_msg:
                    return RateLimitError(
                        combined_msg[:300],
                        provider=self.provider_name,
                        model=model,
                        scope="model",
                    )
                if "provider returned error" in lower_msg:
                    return ProviderUnavailableError(
                        combined_msg[:300],
                        status_code=502,
                        provider=self.provider_name,
                        model=model,
                    )
                return MalformedRequestError(combined_msg[:300], provider=self.provider_name, model=model)

            return LLMGatewayError(
                err_msg[:300],
                status_code=status,
                provider=self.provider_name,
                model=model,
                error_code=err_code or "api_error",
                retryable=status >= 500,
            )

        if isinstance(exc, LLMGatewayError):
            return exc
        return LLMGatewayError(str(exc)[:300], provider=self.provider_name, model=model)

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
        client = self.get_client()
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": sanitize_messages_for_provider(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        elif json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        started = time.monotonic()
        try:
            raw_resp = await client.chat.completions.with_raw_response.create(**kwargs)
            quota_headers = self._parse_headers(raw_resp.headers)
            completion = raw_resp.parse()
        except Exception as exc:
            raise self._classify_api_error(exc, model) from exc

        latency_ms = int((time.monotonic() - started) * 1000)
        choice = completion.choices[0] if completion.choices else None
        msg = choice.message if choice else None
        tool_calls_out: list[dict[str, Any]] = []
        if msg and msg.tool_calls:
            for tc in msg.tool_calls:
                tool_calls_out.append(
                    {
                        "id": tc.id,
                        "type": tc.type,
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                )
        usage = completion.usage
        return {
            "content": (msg.content or "") if msg else "",
            "tool_calls": tool_calls_out,
            "token_usage": {
                "prompt_tokens": int(usage.prompt_tokens) if usage else 0,
                "completion_tokens": int(usage.completion_tokens) if usage else 0,
                "total_tokens": int(usage.total_tokens) if usage else 0,
            },
            "latency_ms": latency_ms,
            "quota_headers": quota_headers,
        }

    async def stream_complete(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.1,
        max_tokens: int = 2500,
    ) -> AsyncIterator[str]:
        """Stream chunks safely; never exposes partial output on mid-stream error without raising."""
        client = self.get_client()
        try:
            stream = await client.chat.completions.create(
                model=model,
                messages=sanitize_messages_for_provider(messages),
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
            )
            async for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta and delta.content:
                    yield delta.content
        except Exception as exc:
            classified = self._classify_api_error(exc, model)
            if isinstance(classified, LLMGatewayError) and classified.status_code in (429, 401, 402, 403, 404):
                raise classified from exc
            raise StreamingInterruptedError(
                f"Stream interrupted on {self.provider_name}/{model}: {exc}",
                provider=self.provider_name,
                model=model,
            ) from exc
