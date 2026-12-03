"""OpenRouter adapter using its OpenAI-compatible Chat Completions API."""

from __future__ import annotations

import json
from typing import Any

from ..http import ProviderError, request_json
from .openai import OpenAIProvider
from .base import ProviderResult


class OpenRouterProvider(OpenAIProvider):
    name = "openrouter"
    label = "OpenRouter"
    require_parameters = True

    @property
    def extra_headers(self) -> dict[str, str]:
        return {"X-OpenRouter-Title": "VY Speech AI"}

    @staticmethod
    def _usage(data: dict[str, Any]) -> dict[str, float]:
        usage = OpenAIProvider._usage(data)
        raw_usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        if raw_usage.get("cost") is not None:
            try:
                usage["provider_cost_usd"] = float(raw_usage["cost"])
            except (TypeError, ValueError):
                pass
        return usage

    @property
    def endpoint(self) -> str:
        return (self.config.endpoint or "https://openrouter.ai/api/v1").rstrip("/")

    def _request_responses(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Adapt the app's Responses-shaped request to OpenRouter chat completions."""
        key = self.api_key()
        source_messages = payload.get("input") or []
        if isinstance(source_messages, str):
            source_messages = [{"role": "user", "content": source_messages}]
        messages = [
            {"role": item.get("role", "user"), "content": item.get("content", "")}
            for item in source_messages
            if isinstance(item, dict)
        ]
        body: dict[str, Any] = {
            "model": payload.get("model") or self.config.model,
            "messages": messages,
            "max_tokens": payload.get("max_output_tokens", 4096),
            "stream": False,
        }
        text_format = (payload.get("text") or {}).get("format") or {}
        if text_format.get("type") == "json_schema":
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": text_format.get("name", "vy_structured_response"),
                    "strict": bool(text_format.get("strict", True)),
                    "schema": text_format.get("schema", {}),
                },
            }
            # Do not silently route to a model endpoint that ignores the schema.
            if self.require_parameters:
                body["provider"] = {"require_parameters": True}
        if payload.get("reasoning"):
            body["reasoning"] = payload["reasoning"]

        data = request_json(
            self.endpoint + "/chat/completions",
            method="POST",
            headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
                **self.extra_headers,
            },
            body=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            timeout=max(5, min(300, int(payload.get("timeout_seconds") or 300))),
            retries=max(0, min(2, int(payload.get("retry_count", 2)))),
            secret_values=(key,),
        )
        choices = data.get("choices") or []
        choice = choices[0] if choices and isinstance(choices[0], dict) else {}
        message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
        content = message.get("content") or ""
        if isinstance(content, list):
            content = "".join(
                str(part.get("text") or "")
                for part in content if isinstance(part, dict)
            )
        if message.get("refusal"):
            raise ProviderError(f"{self.label} analizi güvenlik nedeniyle reddetti.")
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        return {
            "id": data.get("id"),
            "status": "completed" if content else "incomplete",
            "output_text": str(content).strip(),
            "usage": {
                "input_tokens": usage.get("prompt_tokens", 0),
                "output_tokens": usage.get("completion_tokens", 0),
                "input_tokens_details": {"cached_tokens": usage.get("prompt_tokens_details", {}).get("cached_tokens", 0)
                                          if isinstance(usage.get("prompt_tokens_details"), dict) else 0},
                **({"cost": usage["cost"]} if usage.get("cost") is not None else {}),
            },
            "model": data.get("model") or body["model"],
        }

    def test_connection(self) -> ProviderResult:
        data = self._request_responses({
            "model": self.config.model,
            "input": "Antworte genau mit OK.",
            "max_output_tokens": 16,
        })
        text = self._extract_text(data)
        if not text:
            raise ProviderError(f"{self.label} test yanıtı boş.")
        return ProviderResult(
            data={"status": "connected", "response": text[:40]},
            usage=self._usage(data),
            model=str(data.get("model") or self.config.model),
        )
