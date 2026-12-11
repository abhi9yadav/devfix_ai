from __future__ import annotations

import base64
import hashlib
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env files."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "DevFix AI"
    environment: Literal["development", "staging", "production", "test"] = "development"
    api_v1_prefix: str = "/api/v1"

    # MongoDB
    mongodb_uri: str = Field(default="mongodb://localhost:27017")
    mongodb_database: str = Field(default="devfix_ai")

    # Firebase Admin
    firebase_project_id: str = Field(default="")
    firebase_service_account_json: str = Field(default="")
    firebase_service_account_path: str = Field(default="serviceAccountKey.json")

    # GitHub App & OAuth
    github_app_id: str = Field(default="")
    github_app_slug: str = Field(default="")
    github_app_private_key: str = Field(default="")
    github_setup_url: str = Field(default="")
    github_client_id: str = Field(default="")
    github_client_secret: str = Field(default="")
    github_redirect_uri: str = Field(default="")

    # Multi-Provider LLM Gateway
    groq_api_key: str = Field(default="")
    groq_base_url: str = Field(default="https://api.groq.com/openai/v1")
    openrouter_api_key: str = Field(default="")
    open_router_api_key: str = Field(default="")
    openrouter_base_url: str = Field(default="https://openrouter.ai/api/v1")

    llm_routing_mode: Literal["auto", "manual_fallback", "strict_manual"] = "auto"
    llm_primary_provider: Literal["groq", "openrouter"] = "groq"
    groq_default_model: str = Field(default="")
    openrouter_default_model: str = Field(default="")

    llm_auto_fallback: bool = Field(default=True)
    llm_fallback_strategy: Literal["same_provider_first", "cross_provider_first"] = "same_provider_first"
    llm_free_only: bool = Field(default=True)

    llm_max_attempts: int = Field(default=4, ge=1, le=12)
    llm_request_timeout: int = Field(default=60, ge=5, le=180)
    llm_default_cooldown_seconds: int = Field(default=60, ge=5, le=3600)
    llm_model_cache_ttl: int = Field(default=1800, ge=60, le=86400)
    llm_max_calls_per_session: int = Field(default=25, ge=1, le=100)
    llm_max_concurrent_requests: int = Field(default=3, ge=1, le=20)

    # Legacy single-provider aliases kept for backwards compatibility
    llm_provider: Literal["groq", "openrouter"] = "groq"
    llm_base_url: str = Field(default="")
    llm_api_key: str = Field(default="")
    groq_api_token: str = Field(default="")
    llm_model: str = Field(default="openai/gpt-oss-120b")
    llm_timeout_seconds: int = Field(default=60, ge=5, le=180)
    session_token_budget: int = Field(default=60000, ge=2000, le=500000)

    # Security
    token_encryption_key: str = Field(default="")
    oauth_state_secret: str = Field(default="")
    llm_encryption_master_key: str = Field(default="")
    llm_encryption_key_version: str = Field(default="v1")
    llm_encryption_previous_keys: str = Field(default="")
    llm_allowed_custom_hosts: str = Field(default="")
    rate_limit_per_minute: int = Field(default=120, ge=10, le=5000)

    # URLs & CORS
    frontend_url: str = Field(default="http://localhost:5173")
    backend_url: str = Field(default="http://localhost:8000")
    cors_origins: str = Field(default="")

    # Limits
    max_file_size_bytes: int = Field(default=150 * 1024)
    max_scan_files: int = Field(default=25)
    max_agent_steps: int = Field(default=25)
    max_fix_retries: int = Field(default=3)
    enable_docker_test_sandbox: bool = Field(default=False)

    # Demo Workspace Mode
    demo_mode_enabled: bool = Field(default=True)
    demo_session_ttl_hours: int = Field(default=24, ge=1, le=168)
    demo_max_agent_sessions: int = Field(default=5, ge=1, le=50)
    demo_max_llm_calls: int = Field(default=25, ge=1, le=200)
    demo_allow_live_ai: bool = Field(default=True)
    demo_allow_real_github_writes: bool = Field(default=False)
    demo_max_sessions_per_ip_hour: int = Field(default=20, ge=1, le=200)

    @field_validator("mongodb_uri", mode="before")
    @classmethod
    def _clean_uri(cls, v: str) -> str:
        return (v or "").strip()

    @property
    def resolved_groq_api_key(self) -> str:
        fallback = self.llm_api_key if self.llm_provider == "groq" else ""
        return (self.groq_api_key or self.groq_api_token or fallback or "").strip()

    @property
    def resolved_openrouter_api_key(self) -> str:
        fallback = self.llm_api_key if self.llm_provider == "openrouter" else ""
        return (self.openrouter_api_key or self.open_router_api_key or fallback or "").strip()

    @property
    def resolved_llm_api_key(self) -> str:
        return (self.resolved_groq_api_key or self.resolved_openrouter_api_key or "").strip()

    @property
    def resolved_llm_base_url(self) -> str:
        if self.llm_base_url:
            return self.llm_base_url.rstrip("/")
        if self.llm_provider == "openrouter":
            return "https://openrouter.ai/api/v1"
        return "https://api.groq.com/openai/v1"

    @property
    def resolved_fernet_key(self) -> bytes:
        if self.token_encryption_key:
            return self.token_encryption_key.encode("utf-8")
        # Deterministic dev fallback derived from project config so local restarts remain readable.
        seed = (
            self.oauth_state_secret
            or self.mongodb_uri
            or "devfix-local-dev-ephemeral-key"
        )
        digest = hashlib.sha256(seed.encode("utf-8")).digest()
        return base64.urlsafe_b64encode(digest)

    @property
    def resolved_oauth_secret(self) -> str:
        if self.oauth_state_secret:
            return self.oauth_state_secret
        return hashlib.sha256(self.resolved_fernet_key).hexdigest()

    @property
    def resolved_llm_master_keys(self) -> dict[str, bytes]:
        import json

        keys: dict[str, bytes] = {}
        active_ver = (self.llm_encryption_key_version or "v1").strip() or "v1"
        raw_active = (
            self.llm_encryption_master_key
            or self.token_encryption_key
            or self.oauth_state_secret
            or self.mongodb_uri
            or "devfix-byok-local-master-key"
        )
        keys[active_ver] = hashlib.sha256(raw_active.encode("utf-8")).digest()

        prev_raw = (self.llm_encryption_previous_keys or "").strip()
        if prev_raw:
            try:
                parsed = json.loads(prev_raw)
                if isinstance(parsed, dict):
                    for ver, secret in parsed.items():
                        if ver and secret:
                            keys[str(ver)] = hashlib.sha256(str(secret).encode("utf-8")).digest()
            except Exception:
                for pair in prev_raw.split(","):
                    if ":" in pair:
                        ver, secret = pair.split(":", 1)
                        if ver.strip() and secret.strip():
                            keys[ver.strip()] = hashlib.sha256(secret.strip().encode("utf-8")).digest()
        return keys

    @property
    def resolved_allowed_custom_hosts(self) -> set[str]:
        hosts: set[str] = set()
        if self.llm_allowed_custom_hosts:
            for h in self.llm_allowed_custom_hosts.split(","):
                cleaned = h.strip().lower()
                if cleaned:
                    hosts.add(cleaned)
        return hosts

    @property
    def resolved_cors_origins(self) -> list[str]:
        def _clean_origin(val: str) -> str:
            return val.strip().strip('"').strip("'").rstrip("/")

        origins: set[str] = set()
        if primary := _clean_origin(self.frontend_url):
            origins.add(primary)
        if self.environment == "development":
            origins.update(
                {
                    "http://localhost:5173",
                    "http://127.0.0.1:5173",
                    "http://localhost:5174",
                    "http://127.0.0.1:5174",
                }
            )
        if self.cors_origins:
            for item in self.cors_origins.split(","):
                cleaned = _clean_origin(item)
                if cleaned:
                    origins.add(cleaned)
        return sorted(origins)

    @property
    def resolved_cors_origin_regex(self) -> str | None:
        if self.environment == "development":
            return r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
        return None

    @property
    def resolved_service_account_path(self) -> Path | None:
        raw = self.firebase_service_account_path
        if not raw:
            return None
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = BACKEND_DIR / candidate
        return candidate if candidate.exists() else None

    @property
    def resolved_github_setup_url(self) -> str:
        return (
            self.github_setup_url
            or self.github_redirect_uri
            or f"{self.backend_url.rstrip('/')}/api/v1/github/callback"
        ).strip()

    @property
    def resolved_github_app_private_key(self) -> str:
        from cryptography.hazmat.primitives import serialization

        raw = (self.github_app_private_key or "").strip().strip('"').strip("'")
        if not raw:
            return ""
        candidate_pem = ""
        if "BEGIN" in raw and "PRIVATE KEY" in raw:
            candidate_pem = raw.replace("\\n", "\n")
        else:
            candidate = Path(raw)
            if not candidate.is_absolute():
                for base in (BACKEND_DIR, ROOT_DIR):
                    p = base / candidate
                    if p.exists() and p.is_file():
                        candidate_pem = p.read_text(encoding="utf-8").strip()
                        break
            elif candidate.exists() and candidate.is_file():
                candidate_pem = candidate.read_text(encoding="utf-8").strip()
            if not candidate_pem:
                try:
                    decoded = base64.b64decode(raw, validate=True).decode("utf-8")
                    if "BEGIN" in decoded and "PRIVATE KEY" in decoded:
                        candidate_pem = decoded.strip()
                except Exception:
                    candidate_pem = ""
        if not candidate_pem:
            return ""
        try:
            serialization.load_pem_private_key(candidate_pem.encode("utf-8"), password=None)
            return candidate_pem
        except Exception:
            return ""

    @property
    def github_app_config_error(self) -> str:
        if not self.github_app_id.strip():
            return "GITHUB_APP_ID is not configured."
        if not self.github_app_slug.strip():
            return "GITHUB_APP_SLUG is not configured."
        raw = (self.github_app_private_key or "").strip()
        if not raw:
            return "GITHUB_APP_PRIVATE_KEY is missing."
        if not self.resolved_github_app_private_key:
            return (
                "GITHUB_APP_PRIVATE_KEY is not a valid RSA PEM private key "
                "(download the .pem private key from your GitHub App settings instead of using a key fingerprint or secret)."
            )
        return ""

    @property
    def github_app_configured(self) -> bool:
        return bool(
            self.github_app_id.strip()
            and self.github_app_slug.strip()
            and self.resolved_github_app_private_key
        )

    @property
    def github_oauth_configured(self) -> bool:
        return bool(self.github_client_id.strip() and self.github_client_secret.strip())

    def resolve_frontend_origin(self, candidate: str | None) -> str:
        default_origin = self.frontend_url.rstrip("/")
        if not candidate:
            return default_origin
        cleaned = candidate.strip().rstrip("/")
        if cleaned in self.resolved_cors_origins:
            return cleaned
        regex = self.resolved_cors_origin_regex
        if regex and re.match(regex, cleaned):
            return cleaned
        return default_origin

    def validate_production_config(self) -> list[str]:
        """Validate mandatory configuration for production without exposing secret values."""
        missing: list[str] = []
        if not self.mongodb_uri or "localhost" in self.mongodb_uri or "127.0.0.1" in self.mongodb_uri:
            missing.append("MONGODB_URI (must be a non-localhost MongoDB Atlas URI)")
        if not self.firebase_service_account_json.strip() and not self.resolved_service_account_path:
            missing.append("FIREBASE_SERVICE_ACCOUNT_JSON or valid FIREBASE_SERVICE_ACCOUNT_PATH")
        if not self.token_encryption_key.strip():
            missing.append("TOKEN_ENCRYPTION_KEY")
        if not self.oauth_state_secret.strip():
            missing.append("OAUTH_STATE_SECRET")
        if not self.llm_encryption_master_key.strip():
            missing.append("LLM_ENCRYPTION_MASTER_KEY")
        if not self.frontend_url or "localhost" in self.frontend_url or "127.0.0.1" in self.frontend_url:
            missing.append("FRONTEND_URL (must be the production frontend HTTPS origin)")
        return missing


@lru_cache
def get_settings() -> Settings:
    return Settings()
