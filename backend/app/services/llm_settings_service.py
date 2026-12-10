from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import get_settings
from app.llm.schemas import LLMPreferences
from app.models.llm_preferences import LLMPreferencesUpdate


class LLMSettingsService:
    """Loads and persists per-user LLM routing, privacy, BYOK, and free-tier preferences."""

    def default_preferences(self, user_id: str) -> LLMPreferences:
        settings = get_settings()
        return LLMPreferences(
            user_id=user_id,
            routing_mode=settings.llm_routing_mode,
            routing_policy="built_in_auto",
            credential_source="built_in",
            selected_provider_config_id="",
            selected_model_id="",
            fallback_provider_ids=[],
            preferred_provider=settings.llm_primary_provider,
            preferred_model=settings.groq_default_model or settings.llm_model,
            auto_fallback=settings.llm_auto_fallback,
            fallback_strategy=settings.llm_fallback_strategy,
            free_only=settings.llm_free_only,
            allow_paid_models=False,
            provider_priority=(
                ["groq", "openrouter"]
                if settings.llm_primary_provider == "groq"
                else ["openrouter", "groq"]
            ),
            allowed_providers=["groq", "openrouter"],
            external_ai_disclosure_accepted=True,
        )

    async def get_preferences(self, user_id: str, db: AsyncIOMotorDatabase) -> LLMPreferences:
        doc = await db.llm_preferences.find_one({"user_id": user_id})
        if not doc:
            return self.default_preferences(user_id)
        cleaned = {k: v for k, v in doc.items() if k != "_id"}
        return LLMPreferences(**cleaned)

    async def _assert_owned_config(
        self, config_id: str, user_id: str, db: AsyncIOMotorDatabase
    ) -> None:
        if not config_id:
            return
        if not ObjectId.is_valid(config_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Selected personal provider configuration not found",
            )
        doc = await db.user_llm_providers.find_one(
            {"_id": ObjectId(config_id), "user_id": user_id}
        )
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Selected personal provider configuration not found",
            )

    async def update_preferences(
        self,
        user_id: str,
        payload: LLMPreferencesUpdate,
        db: AsyncIOMotorDatabase,
    ) -> LLMPreferences:
        current = await self.get_preferences(user_id, db)
        data = current.model_dump()
        updates: dict[str, Any] = payload.model_dump(exclude_none=True)

        # Verify ownership of any referenced BYOK provider configs
        sel_cid = updates.get("selected_provider_config_id")
        if sel_cid:
            await self._assert_owned_config(sel_cid, user_id, db)
        for fid in updates.get("fallback_provider_ids") or []:
            await self._assert_owned_config(fid, user_id, db)
        if "agent_model_overrides" in updates:
            for ov in updates["agent_model_overrides"].values():
                if isinstance(ov, dict) and ov.get("provider_config_id"):
                    await self._assert_owned_config(str(ov["provider_config_id"]), user_id, db)

        # Synchronize credential_source & routing_policy coherently
        if updates.get("routing_policy") == "built_in_auto" and "credential_source" not in updates:
            updates["credential_source"] = "built_in"
        elif updates.get("routing_policy") == "personal_only" and "credential_source" not in updates:
            updates["credential_source"] = "personal"
        elif updates.get("routing_policy") == "hybrid_auto" and "credential_source" not in updates:
            updates["credential_source"] = "hybrid"

        if updates.get("credential_source") == "personal" and "routing_policy" not in updates:
            updates["routing_policy"] = "personal_only"
        elif updates.get("credential_source") == "hybrid" and "routing_policy" not in updates:
            updates["routing_policy"] = "hybrid_auto"
        elif updates.get("credential_source") == "built_in" and "routing_policy" not in updates:
            updates["routing_policy"] = "built_in_auto"

        # Require explicit allow_paid_models opt-in before disabling free_only
        if updates.get("free_only") is False and not (
            updates.get("allow_paid_models") or data.get("allow_paid_models")
        ):
            updates["allow_paid_models"] = True

        # Ensure at least one built-in provider remains in allowed_providers
        if "allowed_providers" in updates and len(updates["allowed_providers"]) == 0:
            updates["allowed_providers"] = [data.get("preferred_provider", "groq")]

        data.update(updates)
        data["user_id"] = user_id
        data["updated_at"] = datetime.now(UTC)

        validated = LLMPreferences(**data)
        await db.llm_preferences.update_one(
            {"user_id": user_id},
            {"$set": validated.model_dump()},
            upsert=True,
        )
        return validated


llm_settings_service = LLMSettingsService()
