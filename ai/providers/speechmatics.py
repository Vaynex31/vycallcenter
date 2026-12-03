"""Speechmatics batch transcription adapter for recorded calls."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from ..http import ProviderError, multipart_body, request_json
from .base import AIProvider, ProviderResult


class SpeechmaticsProvider(AIProvider):
    name = "speechmatics"
    label = "Speechmatics"
    operations = ("stt",)

    @property
    def endpoint(self) -> str:
        return (self.config.endpoint or "https://eu1.asr.api.speechmatics.com/v2").rstrip("/")

    def _stt(self, path: str | Path, *, language: str = "de", keyterms: list[str] | None = None,
             speakers_expected: int | None = None, poll_timeout: int = 900) -> ProviderResult:
        key = self.api_key()
        file_path = Path(path)
        config: dict[str, Any] = {
            "type": "transcription",
            "transcription_config": {
                "language": language.split("-")[0],
                "operating_point": "enhanced",
                "diarization": "speaker",
                "enable_partials": False,
            },
        }
        terms = [str(term).strip() for term in (keyterms or []) if str(term).strip()][:100]
        if terms:
            config["transcription_config"]["additional_vocab"] = [{"content": term} for term in terms]
        body, content_type = multipart_body({"config": json.dumps(config, ensure_ascii=False)}, file_path,
                                             file_field="data_file")
        created = request_json(self.endpoint + "/jobs", method="POST", headers={
            "Authorization": "Bearer " + key, "Content-Type": content_type,
        }, body=body, timeout=300, secret_values=(key,))
        job_id = str(created.get("id") or "")
        if not job_id:
            raise ProviderError("Speechmatics iş kimliği döndürmedi.")
        deadline = time.monotonic() + max(30, poll_timeout)
        while time.monotonic() < deadline:
            job = request_json(self.endpoint + "/jobs/" + job_id, headers={"Authorization": "Bearer " + key},
                               timeout=60, secret_values=(key,))
            status = str(job.get("job", {}).get("status") or job.get("status") or "")
            if status == "done":
                raw = request_json(self.endpoint + f"/jobs/{job_id}/transcript?format=json-v2",
                                   headers={"Authorization": "Bearer " + key}, timeout=120, secret_values=(key,))
                utterances = []
                for index, item in enumerate(raw.get("results") or [], 1):
                    if not isinstance(item, dict):
                        continue
                    alternatives = item.get("alternatives") or []
                    alt = alternatives[0] if alternatives and isinstance(alternatives[0], dict) else {}
                    word = str(alt.get("content") or "").strip()
                    if not word:
                        continue
                    utterances.append({
                        "start": float(item.get("start_time") or 0),
                        "end": float(item.get("end_time") or 0),
                        "text": word,
                        "speaker": str(alt.get("speaker") or "A"),
                        "confidence": alt.get("confidence"),
                        "type": item.get("type", "word"),
                        "index": index,
                    })
                if not utterances:
                    raise ProviderError("Speechmatics tamamlandı ancak konuşma parçaları boş döndü.")
                return ProviderResult(data={"speechmatics_results": utterances, "audio_duration": 0},
                                      model=self.config.model or "enhanced", metadata={"job_id": job_id})
            if status in {"rejected", "deleted", "failed", "error"}:
                raise ProviderError("Speechmatics işi tamamlanamadı: " + str(job.get("job", {}).get("errors") or job.get("errors") or status)[:500])
            time.sleep(2)
        raise ProviderError("Speechmatics transkripsiyon zaman aşımına uğradı.")

    def test_connection(self) -> ProviderResult:
        key = self.api_key()
        data = request_json(self.endpoint + "/jobs?limit=1", headers={"Authorization": "Bearer " + key},
                            timeout=30, secret_values=(key,))
        return ProviderResult(data={"status": "connected", "jobs_visible": isinstance(data.get("jobs"), list)},
                              model=self.config.model or "enhanced")
