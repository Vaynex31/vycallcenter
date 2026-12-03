"""AssemblyAI batch speech-to-text adapter."""

from __future__ import annotations

import http.client
import json
import tempfile
import time
import wave
from pathlib import Path
from urllib.parse import urlparse

from app.audio import AudioConversionError, convert_wma_to_mp3

from ..config import language_code
from ..http import ProviderError, request_json
from .base import AIProvider, ProviderResult

DEFAULT_ENDPOINT = "https://api.assemblyai.com"


class AssemblyAIProvider(AIProvider):
    name = "assemblyai"
    label = "AssemblyAI"
    operations = ("stt",)

    @property
    def endpoint(self) -> str:
        return (self.config.endpoint or DEFAULT_ENDPOINT).rstrip("/")

    def _upload(self, path: Path) -> str:
        key = self.api_key()
        parsed = urlparse(self.endpoint)
        connection_cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
        connection = connection_cls(parsed.hostname, port=parsed.port, timeout=180)
        try:
            with path.open("rb") as handle:
                size = path.stat().st_size
                connection.request(
                    "POST",
                    (parsed.path.rstrip("/") or "") + "/v2/upload",
                    body=handle,
                    headers={
                        "Authorization": key,
                        "Content-Type": "application/octet-stream",
                        "Content-Length": str(size),
                    },
                )
                response = connection.getresponse()
                payload = response.read(4000).decode("utf-8", errors="replace")
            if response.status >= 300:
                raise ProviderError(f"AssemblyAI yükleme hatası HTTP {response.status}: {payload[:600]}")
            data = json.loads(payload or "{}")
            upload_url = str(data.get("upload_url") or "")
            if not upload_url:
                raise ProviderError("AssemblyAI upload_url döndürmedi.")
            return upload_url
        except ProviderError:
            raise
        except (OSError, json.JSONDecodeError, http.client.HTTPException) as exc:
            raise ProviderError(f"AssemblyAI ses yüklemesi başarısız: {str(exc)[:400]}") from exc
        finally:
            connection.close()

    def _stt(
        self,
        path: Path,
        *,
        language: str = "de",
        keyterms: list[str] | None = None,
        speakers_expected: int | None = None,
        poll_timeout: int = 900,
    ) -> ProviderResult:
        key = self.api_key()
        source = Path(path)
        temporary: Path | None = None
        try:
            if source.suffix.lower() == ".wma":
                temporary = convert_wma_to_mp3(source, source.parent)
                source = temporary
            upload_url = self._upload(source)
            body: dict[str, object] = {
                "audio_url": upload_url,
                "speech_models": [self.config.model],
                "language_code": language_code("assemblyai", language),
                "speaker_labels": True,
                "punctuate": True,
                "format_text": True,
            }
            if speakers_expected and speakers_expected > 0:
                body["speakers_expected"] = speakers_expected
            # AssemblyAI rejects any individual keyterm longer than 15 words.
            terms = [
                " ".join(str(term).split()[:15])
                for term in (keyterms or [])
                if str(term).strip()
            ][:1000]
            if terms:
                body["keyterms_prompt"] = terms
            if bool(self.config.options.get("redact_pii", False)):
                body["redact_pii"] = True
            created = request_json(
                self.endpoint + "/v2/transcript",
                method="POST",
                headers={"Authorization": key, "Content-Type": "application/json"},
                body=json.dumps(body).encode("utf-8"),
                timeout=90,
                secret_values=(key,),
            )
            transcript_id = str(created.get("id") or "")
            if not transcript_id:
                raise ProviderError(f"AssemblyAI transcript kimliği alınamadı: {str(created)[:300]}")
            deadline = time.monotonic() + max(15, poll_timeout)
            while True:
                result = request_json(
                    self.endpoint + "/v2/transcript/" + transcript_id,
                    headers={"Authorization": key},
                    timeout=60,
                    secret_values=(key,),
                )
                status = str(result.get("status") or "")
                if status == "completed":
                    return ProviderResult(
                        data=result,
                        usage={"audio_duration_seconds": float(result.get("audio_duration") or 0)},
                        model=self.config.model,
                        metadata={"transcript_id": transcript_id},
                    )
                if status == "error":
                    raise ProviderError(f"AssemblyAI transkripsiyon hatası: {str(result.get('error'))[:700]}")
                if time.monotonic() >= deadline:
                    raise ProviderError("AssemblyAI transkripsiyon zaman aşımına uğradı.")
                time.sleep(2)
        except AudioConversionError as exc:
            raise ProviderError(f"WMA dönüştürme hatası: {exc}") from exc
        finally:
            if temporary and temporary != source:
                temporary.unlink(missing_ok=True)

    def test_connection(self) -> ProviderResult:
        """Transcribe a quarter-second silent WAV with the configured key."""
        handle = tempfile.NamedTemporaryFile(prefix="vy-assemblyai-test-", suffix=".wav", delete=False)
        handle.close()
        path = Path(handle.name)
        try:
            with wave.open(str(path), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(16000)
                wav.writeframes(b"\x00\x00" * 4000)
            result = self._stt(path, language="de", poll_timeout=120)
            return ProviderResult(
                data={"status": "connected", "transcript_id": result.metadata.get("transcript_id")},
                usage=result.usage,
                model=self.config.model,
                metadata=result.metadata,
            )
        finally:
            path.unlink(missing_ok=True)
