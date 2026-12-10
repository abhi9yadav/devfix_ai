from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.llm.presets import APIProtocol, ProviderType
from app.llm.schemas import ModelMetadata


class CustomProviderCapabilities(BaseModel):
    tool_calling: bool = False
    streaming: bool = True
    structured_output: bool = False
    context_window: int = Field(default=32768, ge=1024, le=4000000)
    max_output_tokens: int = Field(default=4096, ge=128, le=200000)


class CustomProviderUsageLimits(BaseModel):
    max_requests_per_day: int = Field(default=500, ge=1, le=100000)
    max_tokens_per_day: int = Field(default=1000000, ge=1000, le=100000000)
    request_timeout: int = Field(default=60, ge=5, le=180)


class CustomProviderCreate(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=100)
    provider_type: ProviderType
    api_protocol: APIProtocol | None = None
    base_url: str = Field(default="", max_length=500)
    api_key: str = Field(..., min_length=4, max_length=500)
    default_model_id: str = Field(..., min_length=1, max_length=200)
    models: list[dict[str, Any] | str] = Field(default_factory=list)
    capabilities: CustomProviderCapabilities = Field(default_factory=CustomProviderCapabilities)
    is_free: bool = False
    enabled: bool = True
    allow_fallback: bool = False
    allow_paid_fallback: bool = False
    fallback_priority: int = Field(default=100, ge=1, le=1000)
    usage_limits: CustomProviderUsageLimits = Field(default_factory=CustomProviderUsageLimits)
    external_consent_accepted: bool = False


class CustomProviderUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    api_protocol: APIProtocol | None = None
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, min_length=4, max_length=500)
    default_model_id: str | None = Field(default=None, min_length=1, max_length=200)
    models: list[dict[str, Any] | str] | None = None
    capabilities: CustomProviderCapabilities | None = None
    is_free: bool | None = None
    enabled: bool | None = None
    allow_fallback: bool | None = None
    allow_paid_fallback: bool | None = None
    fallback_priority: int | None = Field(default=None, ge=1, le=1000)
    usage_limits: CustomProviderUsageLimits | None = None
    external_consent_accepted: bool | None = None


class CustomProviderTestRequest(BaseModel):
    model_id: str | None = Field(default=None, max_length=200)
    run_inference_test: bool = False


class CustomProviderRotateKeyRequest(BaseModel):
    new_api_key: str | None = Field(default=None, min_length=4, max_length=500)


class CustomProviderOut(BaseModel):
    id: str
    user_id: str
    display_name: str
    provider_type: ProviderType
    api_protocol: APIProtocol
    base_url: str
    masked_api_key: str
    encryption_key_version: str = "v1"
    default_model_id: str
    models: list[ModelMetadata] = Field(default_factory=list)
    capabilities: CustomProviderCapabilities = Field(default_factory=CustomProviderCapabilities)
    is_free: bool = False
    enabled: bool = True
    allow_fallback: bool = False
    allow_paid_fallback: bool = False
    fallback_priority: int = 100
    usage_limits: CustomProviderUsageLimits = Field(default_factory=CustomProviderUsageLimits)
    connection_status: Literal["untested", "connected", "failed", "disabled"] = "untested"
    last_error: str = ""
    last_tested_at: datetime | str | None = None
    last_successful_request: datetime | str | None = None
    external_consent_accepted: bool = False
    created_at: datetime | str
    updated_at: datetime | str
