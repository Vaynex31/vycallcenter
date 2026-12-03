"""Provider registry and backend-only configuration resolution."""

from __future__ import annotations

import json
from typing import Any

from .. import store
from ..config import DEFAULT_MODELS, PROVIDER_LABELS, model_for
from app.config import get_env
from ..cost_tracking import usage_report
from ..http import ProviderError
from ..secrets import decrypt_secret, mask_secret
from .base import AIProvider, ProviderConfig, ProviderResult

PRIMARY_OPERATION = {
    "assemblyai": "stt",
    "elevenlabs": "stt",
    "openai": "analysis",
    "xai": "analysis",
    "gemini": "analysis",
    "openrouter": "analysis",
    "groq": "analysis",
    "anthropic": "analysis",
    "deepl": "translation",
    "speechmatics": "stt",
    "gladia": "stt",
    "ollama": "analysis",
}


def provider_config(provider: str, operation: str | None = None) -> ProviderConfig:
    if provider not in PROVIDER_LABELS:
        raise ProviderError(f"Desteklenmeyen AI sağlayıcı: {provider}")
    operation = operation or PRIMARY_OPERATION[provider]
    try:
        row = store.get_provider_row(provider)
    except Exception:
        store.init_ai_tables()
        row = store.get_provider_row(provider)
    if row is None:
        store.init_ai_tables()
        row = store.get_provider_row(provider)
    key = ""
    source = "none"
    model = ""
    endpoint = ""
    options: dict[str, Any] = {}
    active = True
    if row is not None:
        source = row["key_source"] or "none"
        if source == "db" and row["api_key_encrypted"]:
            key = decrypt_secret(row["api_key_encrypted"])
        elif source == "env":
            key = store.provider_api_key_from_env(provider)
        model = row["model"] or ""
        endpoint = row["endpoint"] or ""
        active = bool(row["active"])
        try:
            options = json.loads(row["options_json"] or "{}")
        except (TypeError, ValueError):
            options = {}
    if not endpoint:
        endpoint = get_env({
            "assemblyai": "VY_ASSEMBLYAI_API_URL",
            "elevenlabs": "VY_ELEVENLABS_API_URL",
            "openai": "VY_OPENAI_API_URL",
            "xai": "VY_XAI_API_URL",
            "gemini": "VY_GEMINI_API_URL",
            "openrouter": "VY_OPENROUTER_API_URL",
            "groq": "VY_GROQ_API_URL",
            "anthropic": "VY_ANTHROPIC_API_URL",
            "deepl": "VY_DEEPL_API_URL",
            "speechmatics": "VY_SPEECHMATICS_API_URL",
            "gladia": "VY_GLADIA_API_URL",
            "ollama": "VY_OLLAMA_API_URL",
        }[provider], "").strip()
    if not endpoint and provider == "openrouter":
        endpoint = "https://openrouter.ai/api/v1"
    if not endpoint and provider == "gemini":
        endpoint = "https://generativelanguage.googleapis.com/v1beta"
    if not endpoint and provider == "xai":
        endpoint = "https://api.x.ai/v1"
    if not endpoint and provider == "groq":
        endpoint = "https://api.groq.com/openai/v1"
    if not endpoint and provider == "anthropic":
        endpoint = "https://api.anthropic.com/v1"
    if not endpoint and provider == "speechmatics":
        endpoint = "https://eu1.asr.api.speechmatics.com/v2"
    if not endpoint and provider == "gladia":
        endpoint = "https://eu1.api.gladia.io"
    if not endpoint and provider == "ollama":
        endpoint = "http://127.0.0.1:11434"
    if not key and source != "db":
        key = store.provider_api_key_from_env(provider)
        if key and row is not None:
            source = "env"
    return ProviderConfig(
        name=provider,
        api_key=key,
        model=model_for(provider, operation, model),
        endpoint=endpoint,
        options=options if isinstance(options, dict) else {},
        active=active,
        key_source=source if key else "none",
    )


def get_provider(provider: str, *, operation: str | None = None,
                 allow_inactive: bool = False) -> AIProvider:
    config = provider_config(provider, operation)
    if not allow_inactive and not config.active:
        raise ProviderError(f"{PROVIDER_LABELS[provider]} pasif durumda.")
    if provider == "assemblyai":
        from .assemblyai import AssemblyAIProvider
        return AssemblyAIProvider(config)
    if provider == "elevenlabs":
        from .elevenlabs import ElevenLabsProvider
        return ElevenLabsProvider(config)
    if provider == "openai":
        from .openai import OpenAIProvider
        return OpenAIProvider(config)
    if provider == "xai":
        from .xai import XAIProvider
        return XAIProvider(config)
    if provider == "gemini":
        from .gemini import GeminiProvider
        return GeminiProvider(config)
    if provider == "openrouter":
        from .openrouter import OpenRouterProvider
        return OpenRouterProvider(config)
    if provider == "groq":
        from .groq import GroqProvider
        return GroqProvider(config)
    if provider == "anthropic":
        from .anthropic import AnthropicProvider
        return AnthropicProvider(config)
    if provider == "deepl":
        from .deepl import DeepLProvider
        return DeepLProvider(config)
    if provider == "speechmatics":
        from .speechmatics import SpeechmaticsProvider
        return SpeechmaticsProvider(config)
    if provider == "gladia":
        from .gladia import GladiaProvider
        return GladiaProvider(config)
    if provider == "ollama":
        from .ollama import OllamaProvider
        return OllamaProvider(config)
    raise ProviderError(f"Desteklenmeyen AI sağlayıcı: {provider}")


def mark_test_result(provider: str, ok: bool, error: str = "") -> None:
    store.update_provider_row(
        provider,
        test_status="passed" if ok else "failed",
        last_success_at=store.utcnow() if ok else None,
        last_error=error[:900] if error else None,
        last_error_at=None if ok else store.utcnow(),
    )


def mark_operation_result(provider: str, ok: bool, error: str = "") -> None:
    fields: dict[str, Any] = {}
    if ok:
        fields.update({"test_status": "passed", "last_success_at": store.utcnow(), "last_error": None, "last_error_at": None})
    else:
        fields.update({"last_error": error[:900], "last_error_at": store.utcnow()})
    store.update_provider_row(provider, **fields)


def provider_status() -> list[dict[str, Any]]:
    rows = store.list_provider_rows()
    report = usage_report(30)
    cost_by_provider: dict[str, float] = {}
    for item in report["daily_rows"]:
        cost_by_provider[item["provider"]] = cost_by_provider.get(item["provider"], 0.0) + float(item["cost_usd"] or 0)
    result = []
    for row in rows:
        provider = row["provider"]
        config = provider_config(provider)
        try:
            operations = sorted(get_provider(provider, allow_inactive=True).operations)
        except Exception:
            operations = sorted(DEFAULT_MODELS.get(provider, {}))
        result.append({
            "provider": provider,
            "label": PROVIDER_LABELS.get(provider, provider),
            "configured": bool(config.api_key) if provider != "ollama" else bool(config.endpoint),
            "active": bool(row["active"]),
            "key_source": config.key_source,
            "key_hint": mask_secret(config.api_key),
            "model": config.model,
            "endpoint": config.endpoint,
            "operations": operations,
            "test_status": row["test_status"],
            "last_success_at": row["last_success_at"],
            "last_error": row["last_error"],
            "last_error_at": row["last_error_at"],
            "updated_at": row["updated_at"],
            "options": config.options,
            "estimated_cost_usd_30d": round(cost_by_provider.get(provider, 0.0), 6),
        })
    return result


__all__ = [
    "AIProvider", "ProviderConfig", "ProviderResult", "PRIMARY_OPERATION",
    "get_provider", "mark_operation_result", "mark_test_result",
    "provider_config", "provider_status",
]
