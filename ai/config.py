"""Central configuration for models, operations and priced usage estimates.

Model names exist only here.  Provider adapters must ask :func:`model_for`
instead of hardcoding a model string, so swapping a model never requires edits
in more than one module.
"""

from __future__ import annotations

import os

PROVIDER_LABELS = {
    "assemblyai": "AssemblyAI",
    "elevenlabs": "ElevenLabs",
    "openai": "OpenAI",
    "xai": "xAI Grok",
    "gemini": "Google Gemini",
    "openrouter": "OpenRouter",
    "groq": "Groq",
    "anthropic": "Claude (Anthropic)",
    "deepl": "DeepL",
    "speechmatics": "Speechmatics",
    "gladia": "Gladia",
    "ollama": "Ollama (yerel)",
}

SUPPORTED_OPERATIONS = {
    "stt": "Speech-to-text",
    "translation": "Translation",
    "analysis": "Conversation analysis",
}

# Premium current (2026) analysis model; scribe_v3 is optimized for recorded audio.
DEFAULT_MODELS = {
    "assemblyai": {"stt": "assemblyai-stt-3-7"},
    "elevenlabs": {"stt": "scribe_v3"},
    "openai": {"analysis": "gpt-6.2-astra", "review": "gpt-6.2-astra"},
    "xai": {"analysis": "grok-4.7"},
    "gemini": {"analysis": "gemini-3.8-flash"},
    "openrouter": {"analysis": "openai/gpt-6.2-astra"},
    "groq": {"analysis": "openai/gpt-oss-120b"},
    "anthropic": {"analysis": "claude-opus-5-5"},
    "deepl": {"translation": ""},
    "speechmatics": {"stt": "enhanced"},
    "gladia": {"stt": "solaria-3"},
    "ollama": {"analysis": "llama3.3"},
}

MODEL_ENV_VARS = {
    ("assemblyai", "stt"): "VY_ASSEMBLYAI_MODEL",
    ("elevenlabs", "stt"): "VY_ELEVENLABS_STT_MODEL",
    ("openai", "analysis"): "VY_OPENAI_ANALYSIS_MODEL",
    ("openai", "review"): "VY_OPENAI_ANALYSIS_MODEL",
    ("xai", "analysis"): "VY_XAI_ANALYSIS_MODEL",
    ("gemini", "analysis"): "VY_GEMINI_ANALYSIS_MODEL",
    ("openrouter", "analysis"): "VY_OPENROUTER_ANALYSIS_MODEL",
    ("groq", "analysis"): "VY_GROQ_ANALYSIS_MODEL",
    ("anthropic", "analysis"): "VY_ANTHROPIC_ANALYSIS_MODEL",
    ("deepl", "translation"): "VY_DEEPL_MODEL",
    ("speechmatics", "stt"): "VY_SPEECHMATICS_MODEL",
    ("gladia", "stt"): "VY_GLADIA_MODEL",
    ("ollama", "analysis"): "VY_OLLAMA_MODEL",
}

# Admin-adjustable estimates, not invoices.  Actual billed units are stored
# beside every estimate when a provider reports them.
DEFAULT_COST_RATES = {
    "assemblyai_stt_usd_per_minute": 0.0065,
    "elevenlabs_stt_usd_per_minute": 0.0060,
    "openai_usd_per_million_input": 8.0,
    "openai_usd_per_million_cached_input": 0.4,
    "openai_usd_per_million_output": 40.0,
    "gemini_usd_per_million_input": 0.75,
    "gemini_usd_per_million_cached_input": 0.075,
    "gemini_usd_per_million_output": 3.75,
    "xai_usd_per_million_input": 2.0,
    "xai_usd_per_million_cached_input": 0.5,
    "xai_usd_per_million_output": 6.0,
    "groq_usd_per_million_input": 0.15,
    "groq_usd_per_million_output": 0.60,
    "anthropic_usd_per_million_input": 8.0,
    "anthropic_usd_per_million_output": 40.0,
    "deepl_usd_per_character": 0.000022,
}

LANGUAGE_CODES = {
    "assemblyai": {"de": "de", "tr": "tr", "de-DE": "de", "tr-TR": "tr"},
    "elevenlabs": {"de": "deu", "tr": "tur", "de-DE": "deu", "tr-TR": "tur"},
    "deepl": {"de": "DE", "tr": "TR", "de-DE": "DE", "tr-TR": "TR"},
    "speechmatics": {"de": "de", "tr": "tr", "de-DE": "de", "tr-TR": "tr"},
    "gladia": {"de": "de", "tr": "tr", "de-DE": "de", "tr-TR": "tr"},
}

DEFAULT_ROUTING = {
    "stt": {
        "primary_provider": "elevenlabs",
        "alternative_provider": "assemblyai",
        "use_alternative": 1,
        "compare_enabled": 1,
        "fallback_on_error": 1,
    },
    "translation": {
        "primary_provider": "deepl",
        "alternative_provider": "",
        "use_alternative": 0,
        "compare_enabled": 0,
        "fallback_on_error": 0,
    },
    "analysis": {
        "primary_provider": "openai",
        "alternative_provider": "",
        "use_alternative": 0,
        "compare_enabled": 0,
        "fallback_on_error": 0,
    },
}

DEFAULT_COST_LIMITS = {
    "currency": "USD",
    "daily_usd": 5.0,
    "monthly_usd": 100.0,
    "alert_percent": 80,
}


def env_model(provider: str, operation: str) -> str:
    """Return an explicit operator override, or the central default."""
    variable = MODEL_ENV_VARS.get((provider, operation))
    override = os.getenv(variable, "").strip() if variable else ""
    return override or DEFAULT_MODELS.get(provider, {}).get(operation, "")


def model_for(provider: str, operation: str, stored_model: str | None = None) -> str:
    if stored_model and stored_model.strip():
        return stored_model.strip()
    configured = env_model(provider, operation)
    if configured:
        return configured
    # Text models reuse their main model for translation and proofreading.
    if operation in {"review", "translation"}:
        return env_model(provider, "analysis")
    return ""


def language_code(provider: str, language: str) -> str:
    mapping = LANGUAGE_CODES.get(provider, {})
    return mapping.get(language, mapping.get(language.split("-")[0], language))


def cost_rate(name: str) -> float:
    variable = "VY_" + name.upper()
    try:
        return float(os.getenv(variable, "") or DEFAULT_COST_RATES[name])
    except (TypeError, ValueError, KeyError):
        return DEFAULT_COST_RATES.get(name, 0.0)
