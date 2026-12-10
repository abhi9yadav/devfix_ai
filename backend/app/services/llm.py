from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class LLMError(Exception):
    pass


def _extract_json_block(text: str) -> Any:
    """Parse JSON cleanly even if an LLM wraps output in markdown code fences."""
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Try finding first '{' or '['
        start_obj = cleaned.find("{")
        start_arr = cleaned.find("[")
        candidates = [idx for idx in (start_obj, start_arr) if idx != -1]
        if not candidates:
            raise
        start = min(candidates)
        end = max(cleaned.rfind("}"), cleaned.rfind("]"))
        if end > start:
            return json.loads(cleaned[start : end + 1])
        raise


class LLMClient:
    """Provider-agnostic OpenAI-compatible async client supporting Groq and OpenRouter."""

    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> None:
        settings = get_settings()
        self.provider = (provider or settings.llm_provider).lower()
        self.model = model or settings.llm_model
        self.api_key = (api_key or settings.resolved_llm_api_key).strip()
        if base_url:
            self.base_url = base_url.rstrip("/")
        elif self.provider == "openrouter":
            self.base_url = "https://openrouter.ai/api/v1"
        else:
            self.base_url = settings.resolved_llm_base_url
        self.timeout = settings.llm_timeout_seconds

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def chat_completion(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float = 0.1,
        max_tokens: int = 2500,
        tools: list[dict[str, Any]] | None = None,
        json_mode: bool = False,
    ) -> dict[str, Any]:
        if not self.api_key:
            raise LLMError("LLM API key is not configured")

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if self.provider == "openrouter":
            headers["HTTP-Referer"] = get_settings().frontend_url
            headers["X-Title"] = "DevFix AI"

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if json_mode and not tools:
            payload["response_format"] = {"type": "json_object"}

        async with httpx.AsyncClient(timeout=float(self.timeout)) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
            )

            # Auto-fallback if a saved/default model was deprecated or inaccessible (404 model_not_found)
            if resp.status_code == 404 and "model_not_found" in resp.text:
                fallback = await self._discover_fallback_model(client, headers)
                if fallback and fallback != self.model:
                    logger.warning(
                        "Model '%s' unavailable on %s; falling back to '%s'",
                        self.model,
                        self.provider,
                        fallback,
                    )
                    self.model = fallback
                    payload["model"] = fallback
                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers=headers,
                        json=payload,
                    )

            # Retry without strict response_format if the active model rejects json_object
            if resp.status_code == 400 and "response_format" in payload and "response_format" in resp.text:
                payload.pop("response_format", None)
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                )

        if resp.status_code >= 400:
            raise LLMError(f"LLM provider error ({resp.status_code}): {resp.text[:400]}")

        data = resp.json()
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message", {})
        usage = data.get("usage", {})
        return {
            "content": message.get("content") or "",
            "tool_calls": message.get("tool_calls") or [],
            "usage": {
                "prompt_tokens": int(usage.get("prompt_tokens", 0)),
                "completion_tokens": int(usage.get("completion_tokens", 0)),
                "total_tokens": int(usage.get("total_tokens", 0)),
            },
        }

    async def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int = 2500,
    ) -> tuple[Any, dict[str, int]]:
        result = await self.chat_completion(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            json_mode=True,
            max_tokens=max_tokens,
        )
        parsed = _extract_json_block(result["content"])
        return parsed, result["usage"]

    async def _discover_fallback_model(
        self, client: httpx.AsyncClient, headers: dict[str, str]
    ) -> str | None:
        try:
            resp = await client.get(f"{self.base_url}/models", headers=headers)
            if resp.status_code != 200:
                return None
            ids = [str(m.get("id", "")) for m in resp.json().get("data", []) if m.get("id")]
            preferred = [
                "openai/gpt-oss-120b",
                "qwen/qwen3.8-27b",
                "openai/gpt-oss-20b",
                "llama-3.3-70b-versatile",
                "llama-3.1-8b-instant",
            ]
            for cand in preferred:
                if cand in ids:
                    return cand
            excluded_tokens = ("whisper", "orpheus", "guard", "tts", "embed")
            for mid in ids:
                if not any(tok in mid.lower() for tok in excluded_tokens):
                    return mid
        except Exception:
            return None
        return None
