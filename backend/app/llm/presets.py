from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ProviderType = Literal[
    "openai",
    "groq",
    "openrouter",
    "gemini",
    "deepseek",
    "together",
    "mistral",
    "huggingface",
    "anthropic",
    "custom_openai",
]

APIProtocol = Literal[
    "openai_compatible",
    "anthropic_native",
    "gemini_native",
]


class ProviderPreset(BaseModel):
    provider_type: ProviderType
    display_name: str
    default_protocol: APIProtocol
    supported_protocols: list[APIProtocol]
    official_base_url: str
    approved_hosts: list[str]
    supports_model_listing: bool = True
    default_models_hint: list[str] = Field(default_factory=list)
    is_free_default: bool = False
    pricing_note: str = ""
    privacy_notice: str = ""


PROVIDER_PRESETS: dict[ProviderType, ProviderPreset] = {
    "openai": ProviderPreset(
        provider_type="openai",
        display_name="OpenAI",
        default_protocol="openai_compatible",
        supported_protocols=["openai_compatible"],
        official_base_url="https://api.openai.com/v1",
        approved_hosts=["api.openai.com"],
        supports_model_listing=True,
        default_models_hint=["gpt-4o", "gpt-4o-mini", "o3-mini", "gpt-4.1-mini"],
        is_free_default=False,
        pricing_note="Usage billed to your OpenAI API account.",
        privacy_notice="Repository code snippets (with secrets redacted) will be sent to OpenAI.",
    ),
    "groq": ProviderPreset(
        provider_type="groq",
        display_name="Groq",
        default_protocol="openai_compatible",
        supported_protocols=["openai_compatible"],
        official_base_url="https://api.groq.com/openai/v1",
        approved_hosts=["api.groq.com"],
        supports_model_listing=True,
        default_models_hint=["openai/gpt-oss-120b", "qwen/qwen3-32b", "llama-3.3-70b-versatile"],
        is_free_default=True,
        pricing_note="Subject to your personal Groq account rate limits and plan.",
        privacy_notice="Repository code snippets (with secrets redacted) will be sent to Groq.",
    ),
    "openrouter": ProviderPreset(
        provider_type="openrouter",
        display_name="OpenRouter",
        default_protocol="openai_compatible",
        supported_protocols=["openai_compatible"],
        official_base_url="https://openrouter.ai/api/v1",
        approved_hosts=["openrouter.ai"],
        supports_model_listing=True,
        default_models_hint=["qwen/qwen3-coder:free", "meta-llama/llama-3.3-70b-instruct:free"],
        is_free_default=False,
        pricing_note="Billed to your OpenRouter credits unless using :free models.",
        privacy_notice="Repository code snippets (with secrets redacted) will be routed via OpenRouter.",
    ),
    "gemini": ProviderPreset(
        provider_type="gemini",
        display_name="Google Gemini",
        default_protocol="gemini_native",
        supported_protocols=["gemini_native", "openai_compatible"],
        official_base_url="https://generativelanguage.googleapis.com/v1beta",
        approved_hosts=["generativelanguage.googleapis.com"],
        supports_model_listing=True,
        default_models_hint=["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
        is_free_default=False,
        pricing_note="Subject to your Google AI Studio / Gemini API quota or billing.",
        privacy_notice="Repository code snippets (with secrets redacted) will be sent to Google Gemini API.",
    ),
    "deepseek": ProviderPreset(
        provider_type="deepseek",
        display_name="DeepSeek",
        default_protocol="openai_compatible",
        supported_protocols=["openai_compatible"],
        official_base_url="https://api.deepseek.com/v1",
        approved_hosts=["api.deepseek.com"],
        supports_model_listing=True,
        default_models_hint=["deepseek-chat", "deepseek-reasoner"],
        is_free_default=False,
        pricing_note="Usage billed to your DeepSeek API balance.",
        privacy_notice="Repository code snippets (with secrets redacted) will be sent to DeepSeek API.",
    ),
    "together": ProviderPreset(
        provider_type="together",
        display_name="Together AI",
        default_protocol="openai_compatible",
        supported_protocols=["openai_compatible"],
        official_base_url="https://api.together.xyz/v1",
        approved_hosts=["api.together.xyz"],
        supports_model_listing=True,
        default_models_hint=[
            "Qwen/Qwen2.5-Coder-32B-Instruct",
            "meta-llama/Llama-3.3-70B-Instruct-Turbo",
        ],
        is_free_default=False,
        pricing_note="Usage billed to your Together AI account.",
        privacy_notice="Repository code snippets (with secrets redacted) will be sent to Together AI.",
    ),
    "mistral": ProviderPreset(
        provider_type="mistral",
        display_name="Mistral AI",
        default_protocol="openai_compatible",
        supported_protocols=["openai_compatible"],
        official_base_url="https://api.mistral.ai/v1",
        approved_hosts=["api.mistral.ai"],
        supports_model_listing=True,
        default_models_hint=["codestral-latest", "mistral-large-latest", "mistral-small-latest"],
        is_free_default=False,
        pricing_note="Usage billed to your Mistral AI console account.",
        privacy_notice="Repository code snippets (with secrets redacted) will be sent to Mistral AI.",
    ),
    "huggingface": ProviderPreset(
        provider_type="huggingface",
        display_name="Hugging Face Inference",
        default_protocol="openai_compatible",
        supported_protocols=["openai_compatible"],
        official_base_url="https://router.huggingface.co/v1",
        approved_hosts=["router.huggingface.co", "api-inference.huggingface.co"],
        supports_model_listing=True,
        default_models_hint=["Qwen/Qwen2.5-Coder-32B-Instruct", "meta-llama/Llama-3.3-70B-Instruct"],
        is_free_default=False,
        pricing_note="Uses your Hugging Face Inference token quota / credits.",
        privacy_notice="Repository code snippets (with secrets redacted) will be sent to Hugging Face Inference.",
    ),
    "anthropic": ProviderPreset(
        provider_type="anthropic",
        display_name="Anthropic",
        default_protocol="anthropic_native",
        supported_protocols=["anthropic_native"],
        official_base_url="https://api.anthropic.com/v1",
        approved_hosts=["api.anthropic.com"],
        supports_model_listing=True,
        default_models_hint=[
            "claude-sonnet-4-20250514",
            "claude-3-7-sonnet-20250219",
            "claude-3-5-haiku-20241022",
        ],
        is_free_default=False,
        pricing_note="Usage billed to your Anthropic Console account.",
        privacy_notice="Repository code snippets (with secrets redacted) will be sent to Anthropic API.",
    ),
    "custom_openai": ProviderPreset(
        provider_type="custom_openai",
        display_name="Custom OpenAI-Compatible",
        default_protocol="openai_compatible",
        supported_protocols=["openai_compatible"],
        official_base_url="",
        approved_hosts=[],
        supports_model_listing=True,
        default_models_hint=[],
        is_free_default=False,
        pricing_note="Billed according to your approved custom endpoint provider.",
        privacy_notice="Repository code snippets (with secrets redacted) will be sent to this custom HTTPS endpoint.",
    ),
}


def get_approved_hosts_for_preset(provider_type: ProviderType) -> set[str]:
    preset = PROVIDER_PRESETS.get(provider_type)
    if not preset:
        return set()
    return set(preset.approved_hosts)


def list_presets_payload() -> list[dict[str, Any]]:
    return [preset.model_dump() for preset in PROVIDER_PRESETS.values()]
