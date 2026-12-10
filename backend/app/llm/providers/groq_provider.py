from __future__ import annotations

import httpx

from app.core.config import get_settings
from app.llm.capability_checker import capability_checker
from app.llm.exceptions import InvalidAPIKeyError, ProviderUnavailableError
from app.llm.providers.base import BaseLLMProvider
from app.llm.schemas import ModelMetadata


class GroqProvider(BaseLLMProvider):
    """Independent AsyncOpenAI-backed provider for Groq."""

    provider_name = "groq"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        settings = get_settings()
        super().__init__(
            api_key=api_key if api_key is not None else settings.resolved_groq_api_key,
            base_url=base_url or settings.groq_base_url,
        )

    async def fetch_models(self) -> list[ModelMetadata]:
        if not self.is_configured:
            raise InvalidAPIKeyError("GROQ_API_KEY is not configured", provider="groq")

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{self.base_url}/models",
                headers={"Authorization": f"Bearer {self.api_key}"},
            )
        if resp.status_code == 401:
            raise InvalidAPIKeyError("Invalid Groq API key", provider="groq")
        if resp.status_code >= 400:
            raise ProviderUnavailableError(
                f"Groq model catalog error ({resp.status_code}): {resp.text[:200]}",
                status_code=resp.status_code,
                provider="groq",
            )
        payload = resp.json()
        models: list[ModelMetadata] = []
        for raw in payload.get("data", []):
            norm = capability_checker.normalize_groq_model(raw)
            if norm:
                models.append(norm)
        return models
