from __future__ import annotations

from typing import Any, Literal


class LLMGatewayError(Exception):
    """Base exception for multi-provider LLM gateway failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 500,
        provider: str = "",
        model: str = "",
        error_code: str = "gateway_error",
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.provider = provider
        self.model = model
        self.error_code = error_code
        self.retryable = retryable
        self.details = details or {}


class RateLimitError(LLMGatewayError):
    def __init__(
        self,
        message: str,
        *,
        provider: str,
        model: str,
        retry_after_seconds: int = 60,
        scope: Literal["model", "provider", "account"] = "model",
        error_code: str = "rate_limit_exceeded",
    ) -> None:
        super().__init__(
            message,
            status_code=429,
            provider=provider,
            model=model,
            error_code=error_code,
            retryable=True,
        )
        self.retry_after_seconds = retry_after_seconds
        self.scope = scope


class BillingRestrictionError(LLMGatewayError):
    def __init__(self, message: str, *, provider: str, model: str) -> None:
        super().__init__(
            message,
            status_code=402,
            provider=provider,
            model=model,
            error_code="billing_restriction",
            retryable=False,
        )


class ProviderUnavailableError(LLMGatewayError):
    def __init__(self, message: str, *, status_code: int = 503, provider: str = "", model: str = "") -> None:
        super().__init__(
            message,
            status_code=status_code,
            provider=provider,
            model=model,
            error_code="provider_unavailable",
            retryable=True,
        )


class RequestTimeoutError(LLMGatewayError):
    def __init__(self, message: str, *, provider: str, model: str) -> None:
        super().__init__(
            message,
            status_code=408,
            provider=provider,
            model=model,
            error_code="request_timeout",
            retryable=True,
        )


class InvalidAPIKeyError(LLMGatewayError):
    def __init__(self, message: str, *, provider: str) -> None:
        super().__init__(
            message,
            status_code=401,
            provider=provider,
            error_code="invalid_api_key",
            retryable=False,
        )


class PermissionRestrictionError(LLMGatewayError):
    def __init__(self, message: str, *, provider: str, model: str = "") -> None:
        super().__init__(
            message,
            status_code=403,
            provider=provider,
            model=model,
            error_code="permission_restricted",
            retryable=False,
        )


class ModelUnavailableError(LLMGatewayError):
    def __init__(self, message: str, *, provider: str, model: str) -> None:
        super().__init__(
            message,
            status_code=404,
            provider=provider,
            model=model,
            error_code="model_not_found",
            retryable=False,
        )


class MalformedRequestError(LLMGatewayError):
    def __init__(self, message: str, *, provider: str, model: str = "") -> None:
        super().__init__(
            message,
            status_code=400,
            provider=provider,
            model=model,
            error_code="malformed_request",
            retryable=False,
        )


class ContextOverflowError(LLMGatewayError):
    def __init__(self, message: str, *, provider: str, model: str) -> None:
        super().__init__(
            message,
            status_code=400,
            provider=provider,
            model=model,
            error_code="context_length_exceeded",
            retryable=True,
        )


class UnsupportedCapabilityError(LLMGatewayError):
    def __init__(self, message: str, *, provider: str, model: str, capability: str) -> None:
        super().__init__(
            message,
            status_code=400,
            provider=provider,
            model=model,
            error_code=f"unsupported_{capability}",
            retryable=True,
            details={"capability": capability},
        )
        self.capability = capability


class InvalidStructuredOutputError(LLMGatewayError):
    def __init__(self, message: str, *, provider: str, model: str) -> None:
        super().__init__(
            message,
            status_code=422,
            provider=provider,
            model=model,
            error_code="invalid_structured_output",
            retryable=True,
        )


class StreamingInterruptedError(LLMGatewayError):
    def __init__(self, message: str, *, provider: str, model: str) -> None:
        super().__init__(
            message,
            status_code=502,
            provider=provider,
            model=model,
            error_code="stream_interrupted",
            retryable=True,
        )


class PaidModelBlockedError(LLMGatewayError):
    def __init__(self, message: str, *, provider: str, model: str) -> None:
        super().__init__(
            message,
            status_code=403,
            provider=provider,
            model=model,
            error_code="paid_model_blocked",
            retryable=False,
        )


class PrivacyPolicyBlockedError(LLMGatewayError):
    def __init__(self, message: str, *, provider: str) -> None:
        super().__init__(
            message,
            status_code=403,
            provider=provider,
            error_code="privacy_policy_blocked",
            retryable=False,
        )


class AllModelsExhaustedError(LLMGatewayError):
    def __init__(self, message: str, *, attempts: list[dict[str, Any]] | None = None) -> None:
        super().__init__(
            message,
            status_code=503,
            error_code="all_models_exhausted",
            retryable=False,
            details={"attempts": attempts or [], "pause_recommended": True},
        )
        self.attempts = attempts or []
        self.pause_recommended = True
