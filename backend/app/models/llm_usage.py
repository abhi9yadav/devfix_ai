from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field


class LLMUsageRecord(BaseModel):
    user_id: str
    session_id: str = ""
    agent_name: str
    provider: str
    model: str
    request_status: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    error_code: str = ""
    fallback_reason: str = ""
    timestamp: datetime | str = Field(default_factory=lambda: datetime.now(UTC))
