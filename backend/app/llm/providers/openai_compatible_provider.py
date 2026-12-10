from __future__ import annotations

from typing import Any

import httpx

from app.core.security import scrub_secret_from_text
from app.llm.capability_checker import capability_checker
from app.llm.exceptions import InvalidAPIKeyError, ProviderUnavailableError
from app.llm.providers.base import BaseLLMProvider
from app.llm.schemas import ModelMetadata


class OpenAICompatibleProvider(BaseLLMProvider):
    """Scoped AsyncOpenAI adapter for user-configured OpenAI-compatible providers."""

    def __init__(
        self,
        *,
        provider_type: str,
        provider_config_id: str,
        display_name: str,
        api_key: str,
        base_url: str,
        is_free: bool = False,
        timeout_seconds: float | None = None,
        configured_models: list[dict[str, Any]] | None = None,
        default_headers: dict[str, str] | None = None,
    ) -> None:
        self.provider_name = provider_type
        self.provider_type = provider_type
        self.display_name = display_name
        self.is_free = is_free
        self.configured_models = configured_models or []
        super().__init__(
            api_key=api_key,
            base_url=base_url,
            default_headers=default_headers,
            provider_config_id=provider_config_id,
            timeout_seconds=timeout_seconds,
        )

    async def fetch_models(self) -> list[ModelMetadata]:
        if not self.is_configured:
            raise InvalidAPIKeyError(f"{self.display_name} API key is not configured", provider=self.provider_type)

        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            try:
                resp = await client.get(
                    f"{self.base_url}/models",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        **self.default_headers,
                    },
                )
            except Exception as exc:
                raise ProviderUnavailableError(
                    scrub_secret_from_text(f"Unable to reach {self.display_name}: {exc}", self.api_key),
                    status_code=503,
                    provider=self.provider_type,
                ) from exc

        if resp.status_code == 401:
            raise InvalidAPIKeyError(f"Invalid API key for {self.display_name}", provider=self.provider_type)
        if resp.status_code in (404, 405, 501):
            # Some custom OpenAI-compatible inference gateways do not implement GET /models
            return [
                norm
                for raw in self.configured_models
                if (
                    norm := capability_checker.normalize_custom_model(
                        raw,
                        provider_type=self.provider_type,
                        provider_config_id=self.provider_config_id,
                        provider_display_name=self.display_name,
                        api_protocol="openai_compatible",
                        is_free=self.is_free,
                    )
                )
                is not None
            ]
        if resp.status_code >= 400:
            raise ProviderUnavailableError(
                scrub_secret_from_text(
                    f"{self.display_name} model list error ({resp.status_code}): {resp.text[:200]}",
                    self.api_key,
                ),
                status_code=resp.status_code,
                provider=self.provider_type,
            )

        payload = resp.json()
        raw_items = payload.get("data") if isinstance(payload, dict) else payload
        if not isinstance(raw_items, list):
            raw_items = []
        models: list[ModelMetadata] = []
        for raw in raw_items:
            norm = capability_checker.normalize_custom_model(
                raw,
                provider_type=self.provider_type,
                provider_config_id=self.provider_config_id,
                provider_display_name=self.display_name,
                api_protocol="openai_compatible",
                is_free=self.is_free,
            )
            if norm:
                models.append(norm)
        return models
