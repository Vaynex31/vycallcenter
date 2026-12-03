"""Groq hosted inference using its OpenAI-compatible structured-output API."""

from __future__ import annotations

from .openrouter import OpenRouterProvider


class GroqProvider(OpenRouterProvider):
    name = "groq"
    label = "Groq"
    require_parameters = False

    @property
    def endpoint(self) -> str:
        return (self.config.endpoint or "https://api.groq.com/openai/v1").rstrip("/")

    @property
    def extra_headers(self) -> dict[str, str]:
        return {}
