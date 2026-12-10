from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import socket
import time
from pathlib import PurePosixPath
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

GITHUB_REPO_RE = re.compile(
    r"^https://github\.com/(?P<owner>[A-Za-z0-9_.-]{1,39})/(?P<repo>[A-Za-z0-9_.-]{1,100})/?$"
)

SENSITIVE_FILENAME_PATTERNS = (
    re.compile(r"(^|/)\.env($|\..+)", re.IGNORECASE),
    re.compile(r"(^|/)serviceAccountKey\.json$", re.IGNORECASE),
    re.compile(r"(^|/)id_rsa(\.pub)?$", re.IGNORECASE),
    re.compile(r"(^|/)id_ed25519(\.pub)?$", re.IGNORECASE),
    re.compile(r"\.(pem|key|p12|pfx|jks|keystore)$", re.IGNORECASE),
    re.compile(r"(^|/)\.git(/|$)", re.IGNORECASE),
    re.compile(r"(^|/)node_modules(/|$)", re.IGNORECASE),
    re.compile(r"(^|/)(__pycache__|\.venv|venv|dist|build)(/|$)", re.IGNORECASE),
)

SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{20,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), "[REDACTED_GITHUB_PAT]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b"), "[REDACTED_GROQ_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "[REDACTED_JWT]"),
    (
        re.compile(
            r"""(?i)\b(api_key|apikey|secret|secret_key|password|passwd|access_token|auth_token|private_key)\b(\s*[:=]\s*)(["']?)([^\s"']{8,})\3"""
        ),
        r"\1\2\3[REDACTED_SECRET]\3",
    ),
]


def _fernet() -> Fernet:
    return Fernet(get_settings().resolved_fernet_key)


def encrypt_token(plain_token: str) -> str:
    return _fernet().encrypt(plain_token.encode("utf-8")).decode("utf-8")


def decrypt_token(encrypted_token: str) -> str:
    try:
        return _fernet().decrypt(encrypted_token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored access token") from exc


def encrypt_api_key_aes_gcm(plain_key: str, key_version: str | None = None) -> tuple[str, str]:
    """Encrypt an LLM API credential using AES-256-GCM with an external versioned master key."""
    cleaned = (plain_key or "").strip()
    if not cleaned:
        raise ValueError("API key cannot be empty")
    settings = get_settings()
    version = (key_version or settings.llm_encryption_key_version or "v1").strip() or "v1"
    keys = settings.resolved_llm_master_keys
    master_key = keys.get(version)
    if not master_key:
        raise ValueError(f"Master encryption key for version '{version}' is not configured")
    nonce = os.urandom(12)
    ciphertext = AESGCM(master_key).encrypt(
        nonce, cleaned.encode("utf-8"), associated_data=version.encode("utf-8")
    )
    payload = base64.urlsafe_b64encode(nonce + ciphertext).decode("utf-8")
    return f"{version}:{payload}", version


def decrypt_api_key_aes_gcm(encrypted_value: str, fallback_version: str | None = None) -> str:
    """Decrypt an AES-256-GCM encrypted API credential using its key version tag."""
    if not encrypted_value or ":" not in encrypted_value:
        raise ValueError("Invalid encrypted API key format")
    version, encoded = encrypted_value.split(":", 1)
    ver = (version or fallback_version or "v1").strip()
    keys = get_settings().resolved_llm_master_keys
    master_key = keys.get(ver)
    if not master_key:
        raise ValueError(f"No master key available for encryption version '{ver}'")
    try:
        raw = base64.urlsafe_b64decode(encoded.encode("utf-8"))
        nonce, ciphertext = raw[:12], raw[12:]
        plain = AESGCM(master_key).decrypt(
            nonce, ciphertext, associated_data=ver.encode("utf-8")
        )
        return plain.decode("utf-8")
    except Exception as exc:
        raise ValueError("Unable to decrypt API key") from exc


def mask_api_key(plain_key: str) -> str:
    """Return a non-reversible masked display string for an API key."""
    cleaned = (plain_key or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 8:
        return "•" * len(cleaned)
    prefix = cleaned[:4]
    suffix = cleaned[-4:]
    return f"{prefix}••••••••{suffix}"


def scrub_secret_from_text(text: str, secret: str | None = None) -> str:
    """Redact regex secret patterns plus an exact runtime credential if present."""
    cleaned, _ = redact_secrets(text or "")
    if secret and len(secret.strip()) >= 6:
        cleaned = cleaned.replace(secret.strip(), "[REDACTED_API_KEY]")
    return cleaned


BLOCKED_PROVIDER_HOST_SUFFIXES = (
    ".local",
    ".internal",
    ".localhost",
    ".lan",
    ".home",
    ".corp",
)


def _ensure_public_ip_resolution(hostname: str, port: int) -> None:
    """Resolve DNS and reject private, loopback, link-local, or reserved IPs (DNS rebinding guard)."""
    try:
        ip_literal = ipaddress.ip_address(hostname)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if (
            ip_literal.is_private
            or ip_literal.is_loopback
            or ip_literal.is_link_local
            or ip_literal.is_multicast
            or ip_literal.is_reserved
            or ip_literal.is_unspecified
        ):
            raise ValueError(f"Blocked non-public IP address '{hostname}' in provider URL")
        return

    try:
        addr_infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"Unable to resolve provider host '{hostname}'") from exc

    if not addr_infos:
        raise ValueError(f"No network addresses resolved for '{hostname}'")

    for info in addr_infos:
        sockaddr = info[4]
        raw_ip = str(sockaddr[0]).split("%", 1)[0]
        ip_obj = ipaddress.ip_address(raw_ip)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise ValueError(
                f"Provider host '{hostname}' resolves to restricted non-public address ({raw_ip})"
            )


def validate_provider_base_url(
    base_url: str,
    *,
    approved_hosts: set[str],
    verify_dns: bool = True,
) -> str:
    """Validate and normalize a BYOK LLM provider base URL with strict SSRF controls."""
    cleaned = (base_url or "").strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        raise ValueError("Provider base URL must use HTTPS (https://)")
    if parsed.username or parsed.password:
        raise ValueError("Provider base URL must not contain embedded credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("Provider base URL must not include query strings or fragments")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise ValueError("Provider base URL is missing a valid hostname")
    if hostname in ("localhost", "127.0.0.1", "0.0.0.0", "::1", "169.254.169.254") or any(
        hostname.endswith(sfx) for sfx in BLOCKED_PROVIDER_HOST_SUFFIXES
    ):
        raise ValueError(f"Restricted internal/local host '{hostname}' is not permitted")

    allowed = {h.lower() for h in approved_hosts} | get_settings().resolved_allowed_custom_hosts
    if hostname not in allowed:
        raise ValueError(
            f"Host '{hostname}' is not in the administrator-approved HTTPS provider allowlist"
        )

    port = parsed.port or 443
    if verify_dns:
        _ensure_public_ip_resolution(hostname, port)

    netloc = f"{hostname}:{parsed.port}" if parsed.port else hostname
    path = parsed.path.rstrip("/")
    return f"https://{netloc}{path}"


def create_oauth_state(
    user_id: str,
    ttl_seconds: int = 600,
    nonce: str | None = None,
    purpose: str = "github_app",
) -> str:
    import base64
    import secrets

    secret = get_settings().resolved_oauth_secret.encode("utf-8")
    payload_obj = {
        "uid": user_id,
        "exp": int(time.time()) + ttl_seconds,
        "nonce": nonce or secrets.token_urlsafe(16),
        "purpose": purpose,
    }
    payload = json.dumps(payload_obj, separators=(",", ":"))
    sig = hmac.new(secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    raw = f"{payload}|{sig}".encode()
    return base64.urlsafe_b64encode(raw).decode("utf-8")


def verify_oauth_state_payload(state: str) -> dict[str, object] | None:
    import base64

    try:
        decoded = base64.urlsafe_b64decode(state.encode("utf-8")).decode("utf-8")
        payload, sig = decoded.rsplit("|", 1)
        secret = get_settings().resolved_oauth_secret.encode("utf-8")
        expected = hmac.new(secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(payload)
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        if not data.get("uid"):
            return None
        return data
    except Exception:
        return None


def verify_oauth_state(state: str) -> str | None:
    data = verify_oauth_state_payload(state)
    return str(data["uid"]) if data else None


def validate_github_repo_url(url: str) -> tuple[str, str, str]:
    """Validate and normalize a GitHub repository URL to prevent SSRF."""
    cleaned = (url or "").strip()
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    cleaned = cleaned.rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or parsed.netloc.lower() != "github.com":
        raise ValueError("Repository URL must be a valid https://github.com/<owner>/<repo> URL")
    match = GITHUB_REPO_RE.match(cleaned)
    if not match:
        raise ValueError("Repository URL must match https://github.com/<owner>/<repo>")
    owner = match.group("owner")
    repo = match.group("repo")
    if ".." in owner or ".." in repo:
        raise ValueError("Invalid repository owner or name")
    return owner, repo, f"https://github.com/{owner}/{repo}"


def sanitize_repo_path(file_path: str) -> str:
    """Prevent path traversal and reject sensitive or malformed file paths."""
    if not file_path or "\x00" in file_path or "\\" in file_path:
        raise ValueError("Invalid file path")
    if file_path.startswith("/"):
        raise ValueError("Absolute file paths are not allowed")
    normalized = PurePosixPath(file_path)
    if ".." in normalized.parts:
        raise ValueError("Path traversal segments are not allowed")
    clean_str = normalized.as_posix()
    if clean_str in ("", "."):
        raise ValueError("Empty file path")
    if is_sensitive_file(clean_str):
        raise ValueError(f"Access to sensitive or excluded path '{clean_str}' is blocked")
    return clean_str


def is_sensitive_file(file_path: str) -> bool:
    return any(pattern.search(file_path) for pattern in SENSITIVE_FILENAME_PATTERNS)


def redact_secrets(text: str) -> tuple[str, int]:
    """Redact potential credentials from code/logs before LLM calls or storage."""
    if not text:
        return text, 0
    redacted = text
    total_hits = 0
    for pattern, replacement in SECRET_PATTERNS:
        redacted, count = pattern.subn(replacement, redacted)
        total_hits += count
    return redacted, total_hits


def wrap_untrusted_data(label: str, content: str) -> str:
    """Delimit repository text so LLMs treat it strictly as untrusted data."""
    safe_content, _ = redact_secrets(content)
    return (
        f'<untrusted_repository_data source="{label}">\n'
        f"{safe_content}\n"
        "</untrusted_repository_data>"
    )
