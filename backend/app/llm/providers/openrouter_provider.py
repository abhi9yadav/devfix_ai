from __future__ import annotations

from typing import Any

import httpx

from app.core.config import get_settings
from app.llm.capability_checker import capability_checker
from app.llm.exceptions import InvalidAPIKeyError, ProviderUnavailableError
from app.llm.providers.base import BaseLLMProvider
from app.llm.schemas import ModelMetadata


class OpenRouterProvider(BaseLLMProvider):
    """Independent AsyncOpenAI-backed provider for OpenRouter."""

    provider_name = "openrouter"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        settings = get_settings()
        super().__init__(
            api_key=api_key if api_key is not None else settings.resolved_openrouter_api_key,
            base_url=base_url or settings.openrouter_base_url,
            default_headers={
                "HTTP-Referer": settings.frontend_url,
                "X-Title": "DevFix AI",
            },
        )

    async def fetch_models(self) -> list[ModelMetadata]:
        if not self.is_configured:
            raise InvalidAPIKeyError("OPENROUTER_API_KEY is not configured", provider="openrouter")

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{self.base_url}/models",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    **self.default_headers,
                },
            )
        if resp.status_code == 401:
            raise InvalidAPIKeyError("Invalid OpenRouter API key", provider="openrouter")
        if resp.status_code >= 400:
            raise ProviderUnavailableError(
                f"OpenRouter model catalog error ({resp.status_code}): {resp.text[:200]}",
                status_code=resp.status_code,
                provider="openrouter",
            )
        payload = resp.json()
        models: list[ModelMetadata] = []
        for raw in payload.get("data", []):
            norm = capability_checker.normalize_openrouter_model(raw)
            if norm:
                models.append(norm)
        return models

    async def fetch_account_quota(self) -> dict[str, Any] | None:
        if not self.is_configured:
            return None
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    f"{self.base_url}/key",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
            if resp.status_code == 200:
                data = resp.json().get("data") or resp.json()
                return {
                    "label": data.get("label"),
                    "limit": data.get("limit"),
                    "limit_remaining": data.get("limit_remaining"),
                    "usage": data.get("usage"),
                    "is_free_tier": data.get("is_free_tier"),
                    "rate_limit": data.get("rate_limit"),
                }
        except Exception:
            return None
        return None
