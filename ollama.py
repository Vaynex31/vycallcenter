"""Local Ollama adapter using its native chat API and JSON-schema mode."""
from __future__ import annotations

import json
from typing import Any

from ..http import ProviderError, request_json
from .base import AIProvider, ProviderResult
from .openai import OpenAIProvider


class OllamaProvider(OpenAIProvider):
    name = "ollama"
    label = "Ollama (yerel)"
    operations = ("analysis", "review", "translation")

    @property
    def endpoint(self) -> str:
        return (self.config.endpoint or "http://127.0.0.1:11434").rstrip("/")

    def _request_responses(self, payload: dict[str, Any]) -> dict[str, Any]:
        source = payload.get("input") or []
        if isinstance(source, str):
            messages = [{"role": "user", "content": source}]
        else:
            messages = [{"role": item.get("role", "user"), "content": item.get("content", "")}
                        for item in source if isinstance(item, dict)]
        text_format = (payload.get("text") or {}).get("format") or {}
        body: dict[str, Any] = {"model": payload.get("model") or self.config.model,
                                "messages": messages, "stream": False}
        if text_format.get("type") == "json_schema":
            body["format"] = text_format.get("schema") or "json"
        data = request_json(self.endpoint + "/api/chat", method="POST",
                            headers={"Content-Type": "application/json"},
                            body=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                            timeout=max(5, min(600, int(payload.get("timeout_seconds") or 600))),
                            retries=max(0, min(2, int(payload.get("retry_count", 2)))))
        message = data.get("message") if isinstance(data.get("message"), dict) else {}
        content = str(message.get("content") or "").strip()
        if not content:
            raise ProviderError("Ollama boş yanıt verdi.")
        if text_format.get("type") == "json_schema":
            try:
                json.loads(content)
            except json.JSONDecodeError as exc:
                raise ProviderError("Ollama istenen JSON analiz biçimini döndürmedi.") from exc
        return {"status": "completed", "output_text": content,
                "model": data.get("model") or body["model"],
                "usage": {"input_tokens": data.get("prompt_eval_count", 0),
                          "output_tokens": data.get("eval_count", 0)}}

    def test_connection(self) -> ProviderResult:
        data = request_json(self.endpoint + "/api/tags", timeout=20)
        installed = [str(item.get("name") or "") for item in data.get("models", []) if isinstance(item, dict)]
        model = self.config.model
        if model and not any(name == model or name.startswith(model + ":") for name in installed):
            raise ProviderError(f"Ollama erişilebilir ancak '{model}' modeli yüklü değil. Ollama'da bu modeli indirin veya model adını değiştirin.")
        return ProviderResult(data={"status": "connected", "models": installed[:20]}, model=model)
