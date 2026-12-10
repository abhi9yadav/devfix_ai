from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.security import (
    decrypt_api_key_aes_gcm,
    encrypt_api_key_aes_gcm,
    mask_api_key,
    scrub_secret_from_text,
    validate_provider_base_url,
)
from app.llm.capability_checker import capability_checker
from app.llm.presets import PROVIDER_PRESETS, get_approved_hosts_for_preset
from app.llm.providers.anthropic_provider import AnthropicProvider
from app.llm.providers.base import BaseLLMProvider
from app.llm.providers.gemini_provider import GeminiProvider
from app.llm.providers.openai_compatible_provider import OpenAICompatibleProvider
from app.llm.schemas import ModelMetadata
from app.models.custom_provider import (
    CustomProviderCapabilities,
    CustomProviderCreate,
    CustomProviderOut,
    CustomProviderUpdate,
    CustomProviderUsageLimits,
)
from app.schemas.user import serialize_doc, utcnow


class CustomProviderService:
    """Manages user BYOK AI provider configurations with AES-256-GCM encryption & strict isolation."""

    def _serialize_out(self, doc: dict[str, Any]) -> CustomProviderOut:
        s = serialize_doc(doc) or {}
        s.pop("encrypted_api_key", None)
        return CustomProviderOut(**s)

    async def get_owned_doc(
        self, config_id: str, user_id: str, db: AsyncIOMotorDatabase
    ) -> dict[str, Any]:
        if not ObjectId.is_valid(config_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Provider configuration not found"
            )
        doc = await db.user_llm_providers.find_one(
            {"_id": ObjectId(config_id), "user_id": user_id}
        )
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Provider configuration not found"
            )
        return doc

    def _normalize_configured_models(
        self,
        *,
        raw_models: list[dict[str, Any] | str],
        default_model_id: str,
        provider_type: str,
        provider_config_id: str,
        display_name: str,
        api_protocol: str,
        is_free: bool,
        caps: CustomProviderCapabilities,
    ) -> list[dict[str, Any]]:
        seen: set[str] = set()
        out: list[dict[str, Any]] = []
        cap_dict = caps.model_dump()

        # Always ensure configured default_model_id is present as a selectable entry
        items: list[dict[str, Any] | str] = list(raw_models or [])
        if default_model_id:
            items.insert(0, default_model_id)

        for item in items:
            norm = capability_checker.normalize_custom_model(
                item,
                provider_type=provider_type,
                provider_config_id=provider_config_id,
                provider_display_name=display_name,
                api_protocol=api_protocol,
                is_free=is_free,
                explicit_capabilities=cap_dict,
            )
            if norm and norm.model_id not in seen:
                seen.add(norm.model_id)
                out.append(norm.model_dump(mode="json"))
        return out

    async def list_providers(self, user_id: str, db: AsyncIOMotorDatabase) -> list[CustomProviderOut]:
        docs = (
            await db.user_llm_providers.find({"user_id": user_id})
            .sort("created_at", -1)
            .to_list(length=100)
        )
        return [self._serialize_out(d) for d in docs]

    async def get_provider(
        self, config_id: str, user_id: str, db: AsyncIOMotorDatabase
    ) -> CustomProviderOut:
        doc = await self.get_owned_doc(config_id, user_id, db)
        return self._serialize_out(doc)

    async def create_provider(
        self,
        user_id: str,
        payload: CustomProviderCreate,
        db: AsyncIOMotorDatabase,
        *,
        verify_dns: bool = True,
    ) -> CustomProviderOut:
        preset = PROVIDER_PRESETS[payload.provider_type]
        protocol = payload.api_protocol or preset.default_protocol
        if protocol not in preset.supported_protocols:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Protocol '{protocol}' is not supported for preset '{payload.provider_type}'",
            )

        raw_base = (payload.base_url or "").strip() or preset.official_base_url
        if not raw_base:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Base URL is required for custom OpenAI-compatible provider",
            )
        try:
            safe_base_url = validate_provider_base_url(
                raw_base,
                approved_hosts=get_approved_hosts_for_preset(payload.provider_type),
                verify_dns=verify_dns,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        encrypted_key, key_version = encrypt_api_key_aes_gcm(payload.api_key)
        oid = ObjectId()
        config_id = str(oid)
        models = self._normalize_configured_models(
            raw_models=payload.models,
            default_model_id=payload.default_model_id.strip(),
            provider_type=payload.provider_type,
            provider_config_id=config_id,
            display_name=payload.display_name.strip(),
            api_protocol=protocol,
            is_free=payload.is_free,
            caps=payload.capabilities,
        )

        now = utcnow()
        doc: dict[str, Any] = {
            "_id": oid,
            "user_id": user_id,
            "display_name": payload.display_name.strip(),
            "provider_type": payload.provider_type,
            "api_protocol": protocol,
            "base_url": safe_base_url,
            "encrypted_api_key": encrypted_key,
            "encryption_key_version": key_version,
            "masked_api_key": mask_api_key(payload.api_key),
            "default_model_id": payload.default_model_id.strip(),
            "models": models,
            "capabilities": payload.capabilities.model_dump(),
            "is_free": bool(payload.is_free),
            "enabled": bool(payload.enabled),
            "allow_fallback": bool(payload.allow_fallback),
            "allow_paid_fallback": bool(payload.allow_paid_fallback),
            "fallback_priority": int(payload.fallback_priority),
            "usage_limits": payload.usage_limits.model_dump(),
            "connection_status": "untested" if payload.enabled else "disabled",
            "last_error": "",
            "last_tested_at": None,
            "last_successful_request": None,
            "external_consent_accepted": bool(payload.external_consent_accepted),
            "created_at": now,
            "updated_at": now,
        }
        await db.user_llm_providers.insert_one(doc)
        return self._serialize_out(doc)

    async def update_provider(
        self,
        config_id: str,
        user_id: str,
        payload: CustomProviderUpdate,
        db: AsyncIOMotorDatabase,
        *,
        verify_dns: bool = True,
    ) -> CustomProviderOut:
        doc = await self.get_owned_doc(config_id, user_id, db)
        updates: dict[str, Any] = {}
        raw_updates = payload.model_dump(exclude_none=True)

        if "base_url" in raw_updates:
            try:
                updates["base_url"] = validate_provider_base_url(
                    raw_updates["base_url"],
                    approved_hosts=get_approved_hosts_for_preset(doc["provider_type"]),
                    verify_dns=verify_dns,
                )
            except ValueError as exc:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        if "api_key" in raw_updates:
            plain_key = raw_updates.pop("api_key")
            enc_key, key_ver = encrypt_api_key_aes_gcm(plain_key)
            updates["encrypted_api_key"] = enc_key
            updates["encryption_key_version"] = key_ver
            updates["masked_api_key"] = mask_api_key(plain_key)
            updates["connection_status"] = "untested"

        for simple_key in (
            "display_name",
            "api_protocol",
            "default_model_id",
            "is_free",
            "enabled",
            "allow_fallback",
            "allow_paid_fallback",
            "fallback_priority",
            "external_consent_accepted",
        ):
            if simple_key in raw_updates:
                val = raw_updates[simple_key]
                updates[simple_key] = val.strip() if isinstance(val, str) else val

        if "capabilities" in raw_updates:
            updates["capabilities"] = raw_updates["capabilities"]
        if "usage_limits" in raw_updates:
            updates["usage_limits"] = raw_updates["usage_limits"]

        merged_display = str(updates.get("display_name", doc["display_name"]))
        merged_protocol = str(updates.get("api_protocol", doc["api_protocol"]))
        merged_default_model = str(updates.get("default_model_id", doc["default_model_id"]))
        merged_free = bool(updates.get("is_free", doc.get("is_free", False)))
        merged_caps = CustomProviderCapabilities(
            **(updates.get("capabilities") or doc.get("capabilities") or {})
        )
        raw_models = raw_updates.get("models", doc.get("models") or [])
        updates["models"] = self._normalize_configured_models(
            raw_models=raw_models,
            default_model_id=merged_default_model,
            provider_type=doc["provider_type"],
            provider_config_id=str(doc["_id"]),
            display_name=merged_display,
            api_protocol=merged_protocol,
            is_free=merged_free,
            caps=merged_caps,
        )

        if "enabled" in updates and not updates["enabled"]:
            updates["connection_status"] = "disabled"
        elif "enabled" in updates and updates["enabled"] and doc.get("connection_status") == "disabled":
            updates["connection_status"] = "untested"

        updates["updated_at"] = utcnow()
        await db.user_llm_providers.update_one(
            {"_id": ObjectId(config_id), "user_id": user_id},
            {"$set": updates},
        )
        updated = await self.get_owned_doc(config_id, user_id, db)
        return self._serialize_out(updated)

    async def delete_provider(
        self, config_id: str, user_id: str, db: AsyncIOMotorDatabase
    ) -> bool:
        await self.get_owned_doc(config_id, user_id, db)
        await db.user_llm_providers.delete_one({"_id": ObjectId(config_id), "user_id": user_id})
        # Clear active pointer in llm_preferences if deleted config was selected
        prefs_doc = await db.llm_preferences.find_one({"user_id": user_id})
        if prefs_doc:
            patch: dict[str, Any] = {}
            if prefs_doc.get("selected_provider_config_id") == config_id:
                patch["selected_provider_config_id"] = ""
                patch["selected_model_id"] = ""
                if prefs_doc.get("credential_source") == "personal":
                    patch["credential_source"] = "built_in"
                    patch["routing_policy"] = "built_in_auto"
            fb_ids = [fid for fid in (prefs_doc.get("fallback_provider_ids") or []) if fid != config_id]
            if len(fb_ids) != len(prefs_doc.get("fallback_provider_ids") or []):
                patch["fallback_provider_ids"] = fb_ids
            if patch:
                await db.llm_preferences.update_one({"user_id": user_id}, {"$set": patch})
        return True

    async def rotate_key(
        self,
        config_id: str,
        user_id: str,
        new_api_key: str | None,
        db: AsyncIOMotorDatabase,
    ) -> CustomProviderOut:
        doc = await self.get_owned_doc(config_id, user_id, db)
        plain = (
            new_api_key.strip()
            if new_api_key
            else decrypt_api_key_aes_gcm(
                doc["encrypted_api_key"], doc.get("encryption_key_version")
            )
        )
        enc_key, key_ver = encrypt_api_key_aes_gcm(plain)
        updates: dict[str, Any] = {
            "encrypted_api_key": enc_key,
            "encryption_key_version": key_ver,
            "masked_api_key": mask_api_key(plain),
            "updated_at": utcnow(),
        }
        if new_api_key:
            updates["connection_status"] = "untested"
        await db.user_llm_providers.update_one(
            {"_id": ObjectId(config_id), "user_id": user_id},
            {"$set": updates},
        )
        updated = await self.get_owned_doc(config_id, user_id, db)
        return self._serialize_out(updated)

    def build_adapter(self, doc: dict[str, Any]) -> BaseLLMProvider:
        plain_key = decrypt_api_key_aes_gcm(
            doc["encrypted_api_key"], doc.get("encryption_key_version")
        )
        config_id = str(doc["_id"])
        limits = CustomProviderUsageLimits(**(doc.get("usage_limits") or {}))
        protocol = doc.get("api_protocol", "openai_compatible")
        provider_type = doc.get("provider_type", "custom_openai")
        base_url = doc["base_url"]
        display_name = doc.get("display_name", provider_type)
        is_free = bool(doc.get("is_free", False))

        if protocol == "anthropic_native":
            return AnthropicProvider(
                api_key=plain_key,
                base_url=base_url,
                provider_config_id=config_id,
                display_name=display_name,
                is_free=is_free,
                timeout_seconds=float(limits.request_timeout),
            )
        if protocol == "gemini_native":
            return GeminiProvider(
                api_key=plain_key,
                base_url=base_url,
                provider_config_id=config_id,
                display_name=display_name,
                is_free=is_free,
                timeout_seconds=float(limits.request_timeout),
            )
        return OpenAICompatibleProvider(
            provider_type=provider_type,
            provider_config_id=config_id,
            display_name=display_name,
            api_key=plain_key,
            base_url=base_url,
            is_free=is_free,
            timeout_seconds=float(limits.request_timeout),
            configured_models=doc.get("models") or [],
        )

    async def refresh_models(
        self, config_id: str, user_id: str, db: AsyncIOMotorDatabase
    ) -> list[ModelMetadata]:
        doc = await self.get_owned_doc(config_id, user_id, db)
        adapter = self.build_adapter(doc)
        try:
            discovered = await adapter.list_models()
        finally:
            await adapter.aclose()

        caps = CustomProviderCapabilities(**(doc.get("capabilities") or {}))
        merged = self._normalize_configured_models(
            raw_models=[m.model_dump() for m in discovered] + list(doc.get("models") or []),
            default_model_id=doc["default_model_id"],
            provider_type=doc["provider_type"],
            provider_config_id=config_id,
            display_name=doc["display_name"],
            api_protocol=doc["api_protocol"],
            is_free=bool(doc.get("is_free", False)),
            caps=caps,
        )
        await db.user_llm_providers.update_one(
            {"_id": ObjectId(config_id), "user_id": user_id},
            {"$set": {"models": merged, "updated_at": utcnow()}},
        )
        return [ModelMetadata(**m) for m in merged]

    async def test_connection(
        self,
        config_id: str,
        user_id: str,
        db: AsyncIOMotorDatabase,
        *,
        model_id: str | None = None,
        run_inference_test: bool = False,
    ) -> dict[str, Any]:
        doc = await self.get_owned_doc(config_id, user_id, db)
        adapter = self.build_adapter(doc)
        target_model = (model_id or doc.get("default_model_id") or "").strip()
        try:
            result = await adapter.test_connection(
                test_model_id=target_model,
                run_inference_test=run_inference_test,
            )
        finally:
            await adapter.aclose()

        now = utcnow()
        updates: dict[str, Any] = {
            "last_tested_at": now,
            "updated_at": now,
        }
        if result.get("ok"):
            updates["connection_status"] = "connected"
            updates["last_error"] = ""
            if result.get("inference_ok"):
                updates["last_successful_request"] = now
            discovered = result.get("models") or []
            if discovered:
                caps = CustomProviderCapabilities(**(doc.get("capabilities") or {}))
                updates["models"] = self._normalize_configured_models(
                    raw_models=discovered + list(doc.get("models") or []),
                    default_model_id=doc["default_model_id"],
                    provider_type=doc["provider_type"],
                    provider_config_id=config_id,
                    display_name=doc["display_name"],
                    api_protocol=doc["api_protocol"],
                    is_free=bool(doc.get("is_free", False)),
                    caps=caps,
                )
        else:
            updates["connection_status"] = "failed"
            updates["last_error"] = scrub_secret_from_text(str(result.get("error") or ""))

        await db.user_llm_providers.update_one(
            {"_id": ObjectId(config_id), "user_id": user_id},
            {"$set": updates},
        )
        return result

    async def get_models_for_user(
        self, user_id: str, db: AsyncIOMotorDatabase
    ) -> list[ModelMetadata]:
        docs = await db.user_llm_providers.find({"user_id": user_id, "enabled": True}).to_list(
            length=100
        )
        all_models: list[ModelMetadata] = []
        for d in docs:
            cid = str(d["_id"])
            for raw in d.get("models") or []:
                item = dict(raw)
                item["provider_config_id"] = cid
                item["provider_display_name"] = d.get("display_name", d.get("provider_type", ""))
                item["provider_type"] = d.get("provider_type", "")
                item["credential_source"] = "personal"
                item["api_protocol"] = d.get("api_protocol", "openai_compatible")
                if d.get("connection_status") == "failed":
                    item["availability"] = "restricted"
                all_models.append(ModelMetadata(**item))
        return all_models

    async def check_usage_limits(
        self, doc: dict[str, Any], user_id: str, db: AsyncIOMotorDatabase
    ) -> tuple[bool, str]:
        limits = CustomProviderUsageLimits(**(doc.get("usage_limits") or {}))
        cid = str(doc["_id"])
        today_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        logs = await db.llm_usage.find({"user_id": user_id, "provider_config_id": cid}).to_list(
            length=5000
        )
        req_count = 0
        tok_count = 0
        for row in logs:
            ts = row.get("timestamp")
            if isinstance(ts, str):
                try:
                    ts = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                except ValueError:
                    ts = None
            if isinstance(ts, datetime):
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=UTC)
                if ts >= today_start:
                    req_count += 1
                    tok_count += int(row.get("input_tokens", 0)) + int(row.get("output_tokens", 0))
        if req_count >= limits.max_requests_per_day:
            return False, f"Daily request limit ({limits.max_requests_per_day}) reached for '{doc['display_name']}'"
        if tok_count >= limits.max_tokens_per_day:
            return False, f"Daily token limit ({limits.max_tokens_per_day}) reached for '{doc['display_name']}'"
        return True, ""


custom_provider_service = CustomProviderService()
