"""Google Gemini Developer API adapter for structured call analysis."""

from __future__ import annotations

import json
import os
from typing import Any
from urllib.parse import quote

from ..http import ProviderError, request_json
from .base import ProviderResult
from .openai import OpenAIProvider


class GeminiProvider(OpenAIProvider):
    """Reuse the canonical analysis prompt/schema with Gemini generateContent."""

    name = "gemini"
    label = "Google Gemini"
    operations = ("analysis", "review", "translation")

    @property
    def endpoint(self) -> str:
        return (self.config.endpoint or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")

    def _request_responses(self, payload: dict[str, Any]) -> dict[str, Any]:
        key = self.api_key()
        raw_input = payload.get("input", "")
        items = raw_input if isinstance(raw_input, list) else [{"role": "user", "content": raw_input}]
        contents: list[dict[str, Any]] = []
        system_parts: list[str] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "user")
            content = item.get("content", "")
            if isinstance(content, list):
                text = "\n".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
            else:
                text = str(content or "")
            if not text:
                continue
            if role == "system":
                system_parts.append(text)
            else:
                contents.append({"role": "model" if role == "assistant" else "user", "parts": [{"text": text}]})

        if not contents:
            raise ProviderError("Gemini isteğinde analiz metni bulunamadı.")
        body: dict[str, Any] = {"contents": contents}
        if system_parts:
            body["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        generation: dict[str, Any] = {
            "maxOutputTokens": int(payload.get("max_output_tokens") or 12000),
            "temperature": 0.1,
            "thinkingConfig": {"thinkingLevel": str(payload.get("thinking_level") or "medium")},
        }
        format_info = ((payload.get("text") or {}).get("format") or {})
        if format_info.get("type") == "json_schema":
            generation["responseMimeType"] = "application/json"
            generation["responseJsonSchema"] = format_info.get("schema") or {}
        body["generationConfig"] = generation
        models = [self.config.model]
        fallback_model = os.getenv("VY_GEMINI_ANALYSIS_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip()
        if (payload.get("thinking_level") and self.config.model == "gemini-3.8-flash"
                and fallback_model and fallback_model != self.config.model):
            models.append(fallback_model)
        response: dict[str, Any] | None = None
        last_error: ProviderError | None = None
        for index, model in enumerate(models):
            try:
                response = request_json(
                    f"{self.endpoint}/models/{quote(model, safe='')}:generateContent",
                    method="POST",
                    headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                    body=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                    timeout=max(5, min(300, int(payload.get("timeout_seconds") or 300))),
                    retries=max(0, min(2, int(payload.get("retry_count", 2)))),
                    secret_values=(key,),
                )
                break
            except ProviderError as exc:
                last_error = exc
                if index + 1 >= len(models) or "HTTP 503" not in str(exc):
                    raise
        if response is None:
            raise last_error or ProviderError("Gemini yedek modeli yanıt vermedi.")

        candidates = response.get("candidates") or []
        candidate = candidates[0] if candidates and isinstance(candidates[0], dict) else {}
        content = candidate.get("content") if isinstance(candidate.get("content"), dict) else {}
        parts = content.get("parts") or []
        text = "".join(str(part.get("text") or "") for part in parts if isinstance(part, dict)).strip()
        feedback = response.get("promptFeedback") or {}
        if not text:
            reason = str(candidate.get("finishReason") or feedback.get("blockReason") or "yanıt yok")
            raise ProviderError(f"Gemini kullanılabilir metin döndürmedi ({reason}).")

        raw_usage = response.get("usageMetadata") if isinstance(response.get("usageMetadata"), dict) else {}
        usage = {
            "input_tokens": int(raw_usage.get("promptTokenCount", 0) or 0),
            "cached_input_tokens": int(raw_usage.get("cachedContentTokenCount", 0) or 0),
            "output_tokens": int(raw_usage.get("candidatesTokenCount", 0) or 0)
                + int(raw_usage.get("thoughtsTokenCount", 0) or 0),
        }
        finish = str(candidate.get("finishReason") or "")
        return {
            "id": response.get("responseId"),
            "status": "incomplete" if finish == "MAX_TOKENS" else "completed",
            "output_text": text,
            "usage": usage,
            "model": str(response.get("modelVersion") or model),
        }

    def test_connection(self) -> ProviderResult:
        key = self.api_key()
        data = request_json(
            f"{self.endpoint}/models/{quote(self.config.model, safe='')}",
            headers={"x-goog-api-key": key},
            timeout=30,
            secret_values=(key,),
        )
        methods = data.get("supportedGenerationMethods") or []
        if methods and "generateContent" not in methods:
            raise ProviderError("Gemini anahtarı geçerli ancak seçili model generateContent desteklemiyor.")
        return ProviderResult(
            data={"status": "connected", "model_accessible": True},
            model=str(data.get("name") or self.config.model),
        )

