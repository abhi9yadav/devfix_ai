from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.deps import get_current_user  # noqa: E402
from app.core.database import get_db  # noqa: E402
from app.main import create_app  # noqa: E402


class FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    def sort(self, key: str, direction: int = 1) -> FakeCursor:
        reverse = direction < 0
        self._docs.sort(key=lambda d: str(d.get(key, "")), reverse=reverse)
        return self

    async def to_list(self, length: int = 100) -> list[dict[str, Any]]:
        return [copy.deepcopy(d) for d in self._docs[:length]]


class FakeInsertResult:
    def __init__(self, inserted_id: ObjectId) -> None:
        self.inserted_id = inserted_id


class FakeCollection:
    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []

    def _matches(self, doc: dict[str, Any], query: dict[str, Any]) -> bool:
        for k, v in query.items():
            if "." in k:
                parts = k.split(".")
                cur: Any = doc
                for part in parts:
                    if not isinstance(cur, dict):
                        cur = None
                        break
                    cur = cur.get(part)
                if cur != v:
                    return False
            elif doc.get(k) != v:
                return False
        return True

    async def create_index(self, *args, **kwargs) -> None:
        return None

    async def find_one(self, query: dict[str, Any], sort: list[tuple[str, int]] | None = None) -> dict[str, Any] | None:
        matches = [d for d in self.docs if self._matches(d, query)]
        if sort and matches:
            key, direction = sort[0]
            matches.sort(key=lambda d: str(d.get(key, "")), reverse=(direction < 0))
        return copy.deepcopy(matches[0]) if matches else None

    def find(self, query: dict[str, Any]) -> FakeCursor:
        matches = [copy.deepcopy(d) for d in self.docs if self._matches(d, query)]
        return FakeCursor(matches)

    async def count_documents(self, query: dict[str, Any]) -> int:
        return sum(1 for d in self.docs if self._matches(d, query))

    async def insert_one(self, doc: dict[str, Any]) -> FakeInsertResult:
        copy_doc = copy.deepcopy(doc)
        oid = copy_doc.get("_id") or ObjectId()
        copy_doc["_id"] = oid
        self.docs.append(copy_doc)
        return FakeInsertResult(oid)

    async def insert_many(self, docs: list[dict[str, Any]]) -> None:
        for d in docs:
            await self.insert_one(d)

    async def update_one(self, query: dict[str, Any], update: dict[str, Any], upsert: bool = False) -> None:
        def _set_nested(target: dict[str, Any], key: str, value: Any) -> None:
            if "." not in key:
                target[key] = copy.deepcopy(value)
                return
            parts = key.split(".")
            cur = target
            for part in parts[:-1]:
                if not isinstance(cur.get(part), dict):
                    cur[part] = {}
                cur = cur[part]
            cur[parts[-1]] = copy.deepcopy(value)

        def _inc_nested(target: dict[str, Any], key: str, delta: int | float) -> None:
            parts = key.split(".")
            cur = target
            for part in parts[:-1]:
                if not isinstance(cur.get(part), dict):
                    cur[part] = {}
                cur = cur[part]
            cur[parts[-1]] = (cur.get(parts[-1]) or 0) + delta

        for d in self.docs:
            if self._matches(d, query):
                if "$set" in update:
                    for k, v in update["$set"].items():
                        _set_nested(d, k, v)
                if "$inc" in update:
                    for k, v in update["$inc"].items():
                        _inc_nested(d, k, v)
                if "$unset" in update:
                    for k in update["$unset"]:
                        d.pop(k, None)
                if "$push" in update:
                    for k, v in update["$push"].items():
                        d.setdefault(k, []).append(copy.deepcopy(v))
                return
        if upsert:
            new_doc = copy.deepcopy(query)
            if "$setOnInsert" in update:
                for k, v in update["$setOnInsert"].items():
                    _set_nested(new_doc, k, v)
            if "$set" in update:
                for k, v in update["$set"].items():
                    _set_nested(new_doc, k, v)
            if "$inc" in update:
                for k, v in update["$inc"].items():
                    _inc_nested(new_doc, k, v)
            await self.insert_one(new_doc)

    async def delete_one(self, query: dict[str, Any]) -> None:
        for i, d in enumerate(self.docs):
            if self._matches(d, query):
                self.docs.pop(i)
                return

    async def delete_many(self, query: dict[str, Any]) -> None:
        self.docs = [d for d in self.docs if not self._matches(d, query)]


class FakeAsyncDatabase:
    def __init__(self) -> None:
        self.users = FakeCollection()
        self.github_connections = FakeCollection()
        self.github_oauth_states = FakeCollection()
        self.repositories = FakeCollection()
        self.scans = FakeCollection()
        self.issues = FakeCollection()
        self.agent_sessions = FakeCollection()
        self.fixes = FakeCollection()
        self.pull_requests = FakeCollection()
        self.audit_logs = FakeCollection()
        self.llm_preferences = FakeCollection()
        self.llm_usage = FakeCollection()
        self.provider_health = FakeCollection()
        self.user_llm_providers = FakeCollection()
        self.demo_sessions = FakeCollection()
        self.demo_ip_usage = FakeCollection()

    def __getitem__(self, name: str) -> FakeCollection:
        return getattr(self, name)

    async def command(self, cmd: str) -> dict[str, int]:
        return {"ok": 1}


@pytest.fixture
def fake_db() -> FakeAsyncDatabase:
    return FakeAsyncDatabase()


@pytest.fixture
def test_user() -> dict[str, Any]:
    return {
        "id": "507f1f77bcf86cd799439011",
        "firebase_uid": "fb-uid-1",
        "name": "Test Engineer",
        "email": "engineer@devfix.ai",
        "avatar": "",
        "user_type": "regular",
        "is_admin": False,
        "preferences": {
            "llm_provider": "groq",
            "llm_model": "llama-3.3-70b-versatile",
            "theme": "dark",
            "auto_validate": True,
        },
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }


@pytest.fixture
def client(fake_db: FakeAsyncDatabase, test_user: dict[str, Any]) -> TestClient:
    app = create_app()
    app.router.lifespan_context = None  # Skip external Atlas connect during unit tests

    async def override_get_db():
        return fake_db

    async def override_get_current_user():
        return test_user

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user
    return TestClient(app)
