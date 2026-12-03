"""xAI Grok Responses API adapter for structured call analysis and review."""

from __future__ import annotations

import json
from typing import Any

from ..http import request_json
from .openai import OpenAIProvider


class XAIProvider(OpenAIProvider):
    name = "xai"
    label = "xAI Grok"

    @property
    def endpoint(self) -> str:
        return (self.config.endpoint or "https://api.x.ai/v1").rstrip("/")

    def _request_responses(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Use xAI Responses API without retaining call transcripts remotely."""
        key = self.api_key()
        request_payload = {**payload, "store": False}
        return request_json(
            self.endpoint + "/responses",
            method="POST",
            headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
            },
            body=json.dumps(request_payload, ensure_ascii=False).encode("utf-8"),
            timeout=max(5, min(300, int(payload.get("timeout_seconds") or 300))),
            retries=max(0, min(2, int(payload.get("retry_count", 2)))),
            secret_values=(key,),
        )
