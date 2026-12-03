"""Gladia pre-recorded transcription adapter."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from ..http import ProviderError, multipart_body, request_json
from .base import AIProvider, ProviderResult


class GladiaProvider(AIProvider):
    name = "gladia"
    label = "Gladia"
    operations = ("stt",)

    @property
    def endpoint(self) -> str:
        return (self.config.endpoint or "https://eu1.api.gladia.io").rstrip("/")

    def _stt(self, path: str | Path, *, language: str = "de", keyterms: list[str] | None = None,
             speakers_expected: int | None = None, poll_timeout: int = 900) -> ProviderResult:
        key = self.api_key()
        file_path = Path(path)
        body, content_type = multipart_body({}, file_path, file_field="audio")
        uploaded = request_json(self.endpoint + "/v2/upload", method="POST", headers={
            "x-gladia-key": key, "Content-Type": content_type,
        }, body=body, timeout=300, secret_values=(key,))
        audio_url = str(uploaded.get("audio_url") or "")
        if not audio_url:
            raise ProviderError("Gladia ses yükleme adresi döndürmedi.")
        create: dict[str, Any] = {
            "audio_url": audio_url,
            "language_config": {"languages": [language.split("-")[0]]},
            "diarization": True,
            "custom_metadata": {"source": "vy-speech-ai"},
        }
        if self.config.model:
            create["model"] = self.config.model
        job = request_json(self.endpoint + "/v2/pre-recorded", method="POST", headers={
            "x-gladia-key": key, "Content-Type": "application/json",
        }, body=json.dumps(create, ensure_ascii=False).encode("utf-8"), timeout=60, secret_values=(key,))
        job_id = str(job.get("id") or "")
        if not job_id:
            raise ProviderError("Gladia iş kimliği döndürmedi.")
        deadline = time.monotonic() + max(30, poll_timeout)
        while time.monotonic() < deadline:
            result = request_json(self.endpoint + "/v2/pre-recorded/" + job_id,
                                  headers={"x-gladia-key": key}, timeout=60, secret_values=(key,))
            status = str(result.get("status") or "")
            if status == "done":
                trans = result.get("result", {}).get("transcription", {}) if isinstance(result.get("result"), dict) else {}
                utterances = trans.get("utterances") or []
                if not utterances:
                    utterances = trans.get("segments") or []
                normalized = []
                for item in utterances:
                    if not isinstance(item, dict):
                        continue
                    text = str(item.get("text") or "").strip()
                    if not text:
                        continue
                    normalized.append({"start": item.get("start", 0), "end": item.get("end", 0),
                                       "text": text, "speaker": item.get("speaker", "A"),
                                       "confidence": item.get("confidence")})
                if not normalized:
                    raise ProviderError("Gladia tamamlandı ancak konuşma parçaları boş döndü.")
                return ProviderResult(data={"gladia_utterances": normalized,
                                            "audio_duration": (result.get("result", {}).get("metadata", {}) or {}).get("audio_duration", 0)},
                                      model=self.config.model or "solaria-3", metadata={"job_id": job_id})
            if status == "error":
                raise ProviderError("Gladia işi tamamlanamadı: " + str(result.get("error_code") or result.get("error") or "bilinmeyen hata")[:500])
            time.sleep(2)
        raise ProviderError("Gladia transkripsiyon zaman aşımına uğradı.")

    def test_connection(self) -> ProviderResult:
        key = self.api_key()
        data = request_json(self.endpoint + "/v2/pre-recorded?limit=1", headers={"x-gladia-key": key},
                            timeout=30, secret_values=(key,))
        return ProviderResult(data={"status": "connected", "jobs_visible": isinstance(data.get("items"), list)},
                              model=self.config.model or "solaria-3")
