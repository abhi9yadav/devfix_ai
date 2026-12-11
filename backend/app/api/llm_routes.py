from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.api.deps import get_current_user, is_demo_user, require_regular_user
from app.core.database import get_db
from app.llm.gateway import get_llm_gateway
from app.llm.presets import list_presets_payload
from app.llm.rate_limiter import rate_limit_manager
from app.llm.registry import model_registry
from app.llm.schemas import LLMPreferences, ModelMetadata, ProviderName
from app.llm.usage_tracker import usage_tracker
from app.models.custom_provider import (
    CustomProviderCreate,
    CustomProviderOut,
    CustomProviderRotateKeyRequest,
    CustomProviderTestRequest,
    CustomProviderUpdate,
)
from app.models.llm_preferences import LLMPreferencesUpdate, ProviderTestRequest
from app.schemas.user import ApiResponse
from app.services.audit import log_audit_event
from app.services.custom_provider_service import custom_provider_service
from app.services.llm_settings_service import llm_settings_service

router = APIRouter(prefix="/llm", tags=["LLM Gateway"])


@router.get("/presets", response_model=ApiResponse[list[dict[str, Any]]])
async def list_provider_presets(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ApiResponse[list[dict[str, Any]]]:
    return ApiResponse(data=list_presets_payload())


@router.get("/providers", response_model=ApiResponse[list[dict[str, Any]]])
async def list_providers(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ApiResponse[list[dict[str, Any]]]:
    gw = get_llm_gateway()
    snapshots = {s.provider: s for s in rate_limit_manager.get_provider_snapshots()}
    out = []
    for name, prov in gw.providers.items():
        snap = snapshots[name]
        out.append(
            {
                "provider": name,
                "configured": prov.is_configured,
                "circuit_state": snap.circuit_state,
                "cooldown_until": snap.cooldown_until.isoformat() if snap.cooldown_until else None,
                "remaining_quota": snap.remaining_quota,
                "last_error": snap.last_error,
                "privacy_notice": (
                    "Code snippets (with secrets redacted) are transmitted to this external inference API."
                ),
            }
        )
    return ApiResponse(data=out)


@router.get("/models", response_model=ApiResponse[list[ModelMetadata]])
async def list_models(
    provider: ProviderName | None = Query(default=None),
    free_only: bool = Query(default=False),
    include_custom: bool = Query(default=True),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[ModelMetadata]]:
    gw = get_llm_gateway()
    await gw.router.ensure_catalog(force_refresh=False)
    models = model_registry.get_models(provider if provider in ("groq", "openrouter") else None)
    if provider and provider not in ("groq", "openrouter"):
        models = []
    if free_only:
        models = [m for m in models if m.is_free]

    if include_custom and not is_demo_user(current_user):
        custom_models = await custom_provider_service.get_models_for_user(current_user["id"], db)
        if provider:
            custom_models = [
                m
                for m in custom_models
                if m.provider == provider or m.provider_config_id == provider
            ]
        models = [*models, *custom_models]
    return ApiResponse(data=models)


@router.post("/models/refresh", response_model=ApiResponse[dict[str, Any]])
async def refresh_models(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    gw = get_llm_gateway()
    catalog = await gw.router.ensure_catalog(force_refresh=True)
    custom_providers = await custom_provider_service.list_providers(current_user["id"], db)
    custom_refreshed = 0
    for cp in custom_providers:
        if cp.enabled:
            try:
                await custom_provider_service.refresh_models(cp.id, current_user["id"], db)
                custom_refreshed += 1
            except Exception:
                pass
    return ApiResponse(
        data={
            "counts": {k: len(v) for k, v in catalog.items()},
            "custom_refreshed": custom_refreshed,
            "cache_status": model_registry.get_cache_status(),
        }
    )


@router.get("/preferences", response_model=ApiResponse[LLMPreferences])
async def get_llm_preferences(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[LLMPreferences]:
    prefs = await llm_settings_service.get_preferences(current_user["id"], db)
    return ApiResponse(data=prefs)


@router.patch("/preferences", response_model=ApiResponse[LLMPreferences])
async def update_llm_preferences(
    payload: LLMPreferencesUpdate,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[LLMPreferences]:
    if is_demo_user(current_user):
        if (
            payload.free_only is False
            or payload.allow_paid_models is True
            or payload.credential_source == "personal"
            or payload.routing_policy in ("personal_only", "hybrid_auto")
            or payload.selected_provider_config_id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Demo sessions are restricted to free-tier built-in providers. Create a permanent account for BYOK or paid models.",
            )
    updated = await llm_settings_service.update_preferences(current_user["id"], payload, db)
    await log_audit_event(
        user_id=current_user["id"],
        action="llm_preferences.updated",
        resource_type="llm_preferences",
        metadata={
            "routing_mode": updated.routing_mode,
            "routing_policy": updated.routing_policy,
            "credential_source": updated.credential_source,
            "selected_provider_config_id": updated.selected_provider_config_id,
            "preferred_provider": updated.preferred_provider,
            "preferred_model": updated.preferred_model,
            "free_only": updated.free_only,
        },
        ip_address=request.client.host if request.client else "",
    )
    return ApiResponse(data=updated)


@router.post("/providers/test", response_model=ApiResponse[dict[str, Any]])
async def test_provider_connection(
    payload: ProviderTestRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ApiResponse[dict[str, Any]]:
    gw = get_llm_gateway()
    prov = gw.providers.get(payload.provider)
    if not prov:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown provider")
    res = await prov.test_connection()
    return ApiResponse(data=res)


@router.get("/health", response_model=ApiResponse[dict[str, Any]])
async def get_llm_health(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ApiResponse[dict[str, Any]]:
    return ApiResponse(
        data={
            "providers": [s.model_dump() for s in rate_limit_manager.get_provider_snapshots()],
            "models": [m.model_dump() for m in rate_limit_manager.get_model_snapshots()],
            "cache_status": model_registry.get_cache_status(),
        }
    )


@router.get("/usage", response_model=ApiResponse[list[dict[str, Any]]])
async def get_llm_usage(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ApiResponse[list[dict[str, Any]]]:
    logs = await usage_tracker.get_usage_logs(current_user["id"], limit=limit)
    return ApiResponse(data=logs)


@router.get("/usage/summary", response_model=ApiResponse[dict[str, dict[str, Any]]])
async def get_llm_usage_summary(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ApiResponse[dict[str, dict[str, Any]]]:
    summary = await usage_tracker.get_provider_usage_summary(current_user["id"])
    return ApiResponse(data=summary)


@router.get("/fallback-history", response_model=ApiResponse[list[dict[str, Any]]])
async def get_fallback_history(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ApiResponse[list[dict[str, Any]]]:
    logs = await usage_tracker.get_fallback_history(current_user["id"], limit=limit)
    return ApiResponse(data=logs)


# --- User Bring-Your-Own-Key (BYOK) Custom Provider Endpoints ---


@router.get("/custom-providers", response_model=ApiResponse[list[CustomProviderOut]])
async def list_custom_providers(
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[CustomProviderOut]]:
    items = await custom_provider_service.list_providers(current_user["id"], db)
    return ApiResponse(data=items)


@router.post(
    "/custom-providers",
    response_model=ApiResponse[CustomProviderOut],
    status_code=status.HTTP_201_CREATED,
)
async def create_custom_provider(
    payload: CustomProviderCreate,
    request: Request,
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[CustomProviderOut]:
    created = await custom_provider_service.create_provider(current_user["id"], payload, db)
    await log_audit_event(
        user_id=current_user["id"],
        action="llm_custom_provider.created",
        resource_type="user_llm_provider",
        resource_id=created.id,
        metadata={
            "provider_type": created.provider_type,
            "api_protocol": created.api_protocol,
            "display_name": created.display_name,
        },
        ip_address=request.client.host if request.client else "",
    )
    return ApiResponse(data=created)


@router.get("/custom-providers/{provider_id}", response_model=ApiResponse[CustomProviderOut])
async def get_custom_provider(
    provider_id: str,
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[CustomProviderOut]:
    item = await custom_provider_service.get_provider(provider_id, current_user["id"], db)
    return ApiResponse(data=item)


@router.patch("/custom-providers/{provider_id}", response_model=ApiResponse[CustomProviderOut])
async def update_custom_provider(
    provider_id: str,
    payload: CustomProviderUpdate,
    request: Request,
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[CustomProviderOut]:
    updated = await custom_provider_service.update_provider(
        provider_id, current_user["id"], payload, db
    )
    await log_audit_event(
        user_id=current_user["id"],
        action="llm_custom_provider.updated",
        resource_type="user_llm_provider",
        resource_id=updated.id,
        metadata={"enabled": updated.enabled, "default_model_id": updated.default_model_id},
        ip_address=request.client.host if request.client else "",
    )
    return ApiResponse(data=updated)


@router.delete("/custom-providers/{provider_id}", response_model=ApiResponse[dict[str, bool]])
async def delete_custom_provider(
    provider_id: str,
    request: Request,
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, bool]]:
    await custom_provider_service.delete_provider(provider_id, current_user["id"], db)
    await log_audit_event(
        user_id=current_user["id"],
        action="llm_custom_provider.deleted",
        resource_type="user_llm_provider",
        resource_id=provider_id,
        ip_address=request.client.host if request.client else "",
    )
    return ApiResponse(data={"deleted": True})


@router.post("/custom-providers/{provider_id}/test", response_model=ApiResponse[dict[str, Any]])
async def test_custom_provider(
    provider_id: str,
    payload: CustomProviderTestRequest | None = None,
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    req = payload or CustomProviderTestRequest()
    res = await custom_provider_service.test_connection(
        provider_id,
        current_user["id"],
        db,
        model_id=req.model_id,
        run_inference_test=req.run_inference_test,
    )
    return ApiResponse(data=res)


@router.get("/custom-providers/{provider_id}/models", response_model=ApiResponse[list[ModelMetadata]])
async def list_custom_provider_models(
    provider_id: str,
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[ModelMetadata]]:
    item = await custom_provider_service.get_provider(provider_id, current_user["id"], db)
    return ApiResponse(data=item.models)


@router.post(
    "/custom-providers/{provider_id}/models/refresh",
    response_model=ApiResponse[list[ModelMetadata]],
)
async def refresh_custom_provider_models(
    provider_id: str,
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[list[ModelMetadata]]:
    models = await custom_provider_service.refresh_models(provider_id, current_user["id"], db)
    return ApiResponse(data=models)


@router.post("/custom-providers/{provider_id}/rotate-key", response_model=ApiResponse[CustomProviderOut])
async def rotate_custom_provider_key(
    provider_id: str,
    payload: CustomProviderRotateKeyRequest | None = None,
    request: Request = None,  # type: ignore[assignment]
    current_user: dict[str, Any] = Depends(require_regular_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> ApiResponse[CustomProviderOut]:
    rotated = await custom_provider_service.rotate_key(
        provider_id,
        current_user["id"],
        payload.new_api_key if payload else None,
        db,
    )
    await log_audit_event(
        user_id=current_user["id"],
        action="llm_custom_provider.key_rotated",
        resource_type="user_llm_provider",
        resource_id=rotated.id,
        metadata={"encryption_key_version": rotated.encryption_key_version},
        ip_address=request.client.host if request and request.client else "",
    )
    return ApiResponse(data=rotated)
