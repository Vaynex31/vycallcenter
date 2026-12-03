"""Anthropic Claude adapter for structured call analysis via Messages API."""

from __future__ import annotations

import json
from typing import Any

from ..http import ProviderError, request_json
from .base import ProviderResult
from .openai import OpenAIProvider


class AnthropicProvider(OpenAIProvider):
    name = "anthropic"
    label = "Claude (Anthropic)"

    @property
    def endpoint(self) -> str:
        return (self.config.endpoint or "https://api.anthropic.com/v1").rstrip("/")

    def _request_responses(self, payload: dict[str, Any]) -> dict[str, Any]:
        key = self.api_key()
        source = payload.get("input") or []
        if isinstance(source, str):
            source = [{"role": "user", "content": source}]
        system = ""
        messages = []
        for item in source:
            if not isinstance(item, dict):
                continue
            if item.get("role") == "system":
                system += str(item.get("content") or "") + "\n"
            else:
                messages.append({"role": item.get("role", "user"), "content": item.get("content", "")})
        body: dict[str, Any] = {
            "model": payload.get("model") or self.config.model,
            "max_tokens": payload.get("max_output_tokens", 12000),
            "system": system.strip(),
            "messages": messages,
        }
        fmt = (payload.get("text") or {}).get("format") or {}
        if fmt.get("type") == "json_schema":
            body["output_config"] = {
                "effort": "high",
                "format": {"type": "json_schema", "schema": fmt.get("schema", {})},
            }
        response = request_json(
            self.endpoint + "/messages", method="POST",
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            body=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            timeout=max(5, min(300, int(payload.get("timeout_seconds") or 300))),
            retries=max(0, min(2, int(payload.get("retry_count", 2)))), secret_values=(key,),
        )
        content = "".join(
            str(block.get("text") or "")
            for block in response.get("content", [])
            if isinstance(block, dict) and block.get("type") == "text"
        ).strip()
        usage = response.get("usage") if isinstance(response.get("usage"), dict) else {}
        return {
            "id": response.get("id"),
            "status": "completed" if response.get("stop_reason") == "end_turn" and content else "incomplete",
            "output_text": content,
            "usage": {"input_tokens": usage.get("input_tokens", 0), "output_tokens": usage.get("output_tokens", 0)},
            "model": response.get("model") or body["model"],
        }

    def test_connection(self) -> ProviderResult:
        data = self._request_responses({
            "model": self.config.model,
            "input": "Antworte genau mit OK.",
            "max_output_tokens": 16,
        })
        answer = self._extract_text(data)
        if not answer:
            raise ProviderError("Claude test yanıtı boş.")
        return ProviderResult(
            data={"status": "connected", "response": answer[:40]},
            usage=self._usage(data), model=str(data.get("model") or self.config.model),
        )
