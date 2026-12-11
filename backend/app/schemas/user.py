from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Generic, Literal, TypeVar

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


def utcnow() -> datetime:

    return datetime.now(UTC)


def serialize_doc(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    if doc is None:
        return None
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k == "_id":
            out["id"] = str(v)
        elif isinstance(v, ObjectId):
            out[k] = str(v)
        elif isinstance(v, datetime):
            aware = v if v.tzinfo is not None else v.replace(tzinfo=UTC)
            out[k] = aware.isoformat()
        else:
            out[k] = v
    return out


class ApiResponse(BaseModel, Generic[T]):
    success: bool = True
    data: T | None = None
    message: str | None = None


class UserPreferences(BaseModel):
    llm_provider: Literal["groq", "openrouter"] = "groq"
    llm_model: str = "openai/gpt-oss-120b"
    theme: Literal["dark", "light"] = "dark"
    auto_validate: bool = True


UserType = Literal["regular", "demo"]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    firebase_uid: str
    name: str
    email: str
    avatar: str = ""
    user_type: UserType = "regular"
    is_admin: bool = False
    demo_expires_at: datetime | str | None = None
    preferences: UserPreferences = Field(default_factory=UserPreferences)
    created_at: datetime | str
    updated_at: datetime | str


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    avatar: str | None = Field(default=None, max_length=500)
    preferences: UserPreferences | None = None
