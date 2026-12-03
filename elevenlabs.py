"""ElevenLabs Scribe batch speech-to-text adapter."""

from __future__ import annotations

import tempfile
import wave
from pathlib import Path

from app.audio import AudioConversionError, convert_wma_to_mp3

from ..config import language_code
from ..http import ProviderError, multipart_body, request_json
from .base import AIProvider, ProviderResult

DEFAULT_ENDPOINT = "https://api.elevenlabs.io/v1"


class ElevenLabsProvider(AIProvider):
    name = "elevenlabs"
    label = "ElevenLabs"
    operations = ("stt",)

    @property
    def endpoint(self) -> str:
        return (self.config.endpoint or DEFAULT_ENDPOINT).rstrip("/")

    def _stt(
        self,
        path: Path,
        *,
        language: str = "de",
        keyterms: list[str] | None = None,
        speakers_expected: int | None = None,
    ) -> ProviderResult:
        key = self.api_key()
        source = Path(path)
        temporary: Path | None = None
        try:
            if source.suffix.lower() == ".wma":
                temporary = convert_wma_to_mp3(source, source.parent)
                source = temporary
            fields = {
                "model_id": self.config.model,
                "language_code": language_code("elevenlabs", language),
                "diarize": "true",
                "timestamps_granularity": "word",
            }
            if speakers_expected and speakers_expected > 0:
                fields["num_speakers"] = str(max(1, min(int(speakers_expected), 32)))
            if bool(self.config.options.get("detect_speaker_roles", True)):
                fields["detect_speaker_roles"] = "true"
            if bool(self.config.options.get("tag_audio_events", False)):
                fields["tag_audio_events"] = "true"
            terms = [str(term).strip() for term in (keyterms or []) if str(term).strip()]
            # Scribe accepts up to 1000 keyterms; longer prompts are rejected.
            clean_terms = [
                term for term in terms[:1000]
                if len(term.split()) <= 5 and not any(ch in term for ch in "<>{}[]\\")
            ]
            if clean_terms:
                fields["keyterms"] = clean_terms
            mime = "audio/mpeg" if source.suffix.lower() == ".mp3" else "audio/wav" if source.suffix.lower() == ".wav" else "application/octet-stream"
            body, content_type = multipart_body(fields, source, file_field="file", mime_type=mime)
            data = request_json(
                self.endpoint + "/speech-to-text",
                method="POST",
                headers={"xi-api-key": key, "Content-Type": content_type},
                body=body,
                timeout=900,
                secret_values=(key,),
            )
            if not str(data.get("text") or "").strip():
                raise ProviderError("ElevenLabs boş transkript döndürdü.")
            return ProviderResult(
                data=data,
                usage={"audio_duration_seconds": float(data.get("audio_duration_secs") or 0)},
                model=self.config.model,
                metadata={"language_probability": data.get("language_probability")},
            )
        except AudioConversionError as exc:
            raise ProviderError(f"WMA dönüştürme hatası: {exc}") from exc
        finally:
            if temporary and temporary != source:
                temporary.unlink(missing_ok=True)

    def test_connection(self) -> ProviderResult:
        """Verify key/model with a short silent WAV.

        Scribe legitimately returns an empty ``text`` for silence, so a valid
        JSON response counts as a successful connection test.
        """
        key = self.api_key()
        handle = tempfile.NamedTemporaryFile(prefix="vy-elevenlabs-test-", suffix=".wav", delete=False)
        handle.close()
        path = Path(handle.name)
        try:
            with wave.open(str(path), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(16000)
                wav.writeframes(b"\x00\x00" * 4000)
            fields = {
                "model_id": self.config.model,
                "language_code": language_code("elevenlabs", "de"),
                "diarize": "false",
                "timestamps_granularity": "word",
            }
            body, content_type = multipart_body(fields, path, file_field="file", mime_type="audio/wav")
            data = request_json(
                self.endpoint + "/speech-to-text",
                method="POST",
                headers={"xi-api-key": key, "Content-Type": content_type},
                body=body,
                timeout=180,
                secret_values=(key,),
            )
            if "text" not in data:
                raise ProviderError("ElevenLabs yanıtında 'text' alanı yok; bağlantı doğrulanamadı.")
            return ProviderResult(
                data={"status": "connected", "language": data.get("language_code")},
                usage={"audio_duration_seconds": float(data.get("audio_duration_secs") or 0)},
                model=self.config.model,
                metadata={},
            )
        finally:
            path.unlink(missing_ok=True)
