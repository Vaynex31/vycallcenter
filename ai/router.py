"""Central smart router: STT -> comparison -> translation -> analysis -> storage."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Any

from . import cost_tracking, store
from .analysis import run_analysis
from .config import PROVIDER_LABELS, SUPPORTED_OPERATIONS
from .http import ProviderError
from .quality_control import exact_forbidden_highlights
from .providers import get_provider, mark_operation_result, mark_test_result, provider_config
from .transcription import (
    compare_transcripts,
    segments_from_assemblyai,
    segments_from_elevenlabs,
    segments_from_speechmatics,
    segments_from_gladia,
)

SEGMENT_CONVERTERS = {
    "assemblyai": segments_from_assemblyai,
    "elevenlabs": segments_from_elevenlabs,
    "speechmatics": segments_from_speechmatics,
    "gladia": segments_from_gladia,
}


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _segments(provider: str, raw: dict[str, Any]) -> list[dict[str, Any]]:
    converter = SEGMENT_CONVERTERS.get(provider)
    if not converter:
        raise ProviderError(f"{provider} transkript biçimi desteklenmiyor.")
    return converter(raw)


def _stt_attempt(
    provider_name: str,
    path: Path,
    *,
    call_id: str,
    language: str,
    keyterms: list[str],
    digest: str,
) -> dict[str, Any]:
    started = time.monotonic()
    provider = get_provider(provider_name, operation="stt")
    try:
        response = provider.execute(
            "stt", path=path, language=language, keyterms=keyterms,
        )
        segments = _segments(provider_name, response.data)
        if not segments:
            raise ProviderError(f"{provider.label} transkript parçası üretmedi.")
        cost_tracking.record_operation(
            provider=provider.name, operation="stt", status="success",
            model=response.model, call_id=call_id, usage=response.usage,
            duration_ms=int((time.monotonic() - started) * 1000),
            idempotency_key=f"stt:{call_id}:{provider.name}:{digest[:16]}",
            request_summary=f"language={language} bytes={path.stat().st_size}",
            response_summary=f"segments={len(segments)}",
        )
        cost_tracking.log_dispatch(
            call_id=call_id, provider=provider.name, operation="stt",
            fields=["audio", "language", "keyterms", "speaker_labels", "timestamps"],
            purpose="German/Turkish speech recognition", record_count=len(segments),
        )
        mark_operation_result(provider.name, True)
        return {
            "provider": provider.name,
            "model": response.model,
            "segments": segments,
            "raw": response.data,
            "usage": response.usage,
        }
    except Exception as exc:
        cost_tracking.record_operation(
            provider=provider.name, operation="stt", status="error",
            model=provider.config.model, call_id=call_id,
            duration_ms=int((time.monotonic() - started) * 1000),
            request_summary=f"language={language} bytes={path.stat().st_size}",
            error=str(exc),
        )
        mark_operation_result(provider.name, False, str(exc))
        raise


def _transcribe(
    path: Path,
    *,
    call_id: str,
    language: str,
    forbidden: list[dict[str, Any]],
    agent_name: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    policy = store.get_routing("stt") or {}
    primary = str(policy.get("primary_provider") or "assemblyai")
    alternative = str(policy.get("alternative_provider") or "")
    use_alternative = bool(policy.get("use_alternative"))
    compare = bool(policy.get("compare_enabled"))
    fallback = bool(policy.get("fallback_on_error"))
    keyterms = [str(item.get("phrase") or "") for item in forbidden[:200] if str(item.get("phrase") or "").strip()]
    if agent_name:
        keyterms.insert(0, agent_name)
    digest = _file_digest(path)

    primary_attempt: dict[str, Any] | None = None
    primary_error = ""
    try:
        primary_attempt = _stt_attempt(
            primary, path, call_id=call_id, language=language,
            keyterms=keyterms, digest=digest,
        )
    except Exception as exc:
        primary_error = str(exc)

    alternative_attempt: dict[str, Any] | None = None
    alternative_error = ""
    can_use_alternative = bool(alternative) and (use_alternative or fallback)
    if alternative_attempt is None and can_use_alternative and (primary_error or compare):
        try:
            alternative_attempt = _stt_attempt(
                alternative, path, call_id=call_id, language=language,
                keyterms=keyterms, digest=digest,
            )
        except Exception as exc:
            alternative_error = str(exc)

    fallback_attempt: dict[str, Any] | None = None
    fallback_errors: list[str] = []
    if primary_attempt is None and alternative_attempt is None and fallback:
        # Extra providers are a tertiary safety net only: they are called only
        # when both the selected STT and comparison provider fail.
        for fallback_name in ("speechmatics", "gladia"):
            if fallback_name in {primary, alternative}:
                continue
            try:
                config = provider_config(fallback_name, operation="stt")
                if not config.active or not config.api_key:
                    continue
                fallback_attempt = _stt_attempt(
                    fallback_name, path, call_id=call_id, language=language,
                    keyterms=keyterms, digest=digest,
                )
                break
            except Exception as exc:
                fallback_errors.append(f"{fallback_name}: {exc}")

    if primary_attempt is None and alternative_attempt is None and fallback_attempt is None:
        detail = " | ".join(part for part in (primary_error, alternative_error, *fallback_errors) if part)
        raise ProviderError(f"Transkripsiyon sağlayıcılarının tamamı başarısız: {detail[:700]}")

    selected = primary_attempt or alternative_attempt or fallback_attempt
    segments = list(selected["segments"])
    info: dict[str, Any] = {
        "provider": selected["provider"],
        "model": selected["model"],
        "alternative_provider": alternative_attempt["provider"] if alternative_attempt else fallback_attempt["provider"] if fallback_attempt else "",
        "primary_provider": primary,
        "provider_role": "primary" if primary_attempt else "fallback_alternative" if alternative_attempt else "tertiary_fallback",
        "compared": bool(primary_attempt and alternative_attempt),
        "comparison_note": "",
        "review_required": False,
        "selection_reason": "Yapılandırılmış birincil sağlayıcı kullanıldı; bağımsız doğrulama yapılmadı."
        if primary_attempt else "Birincil sağlayıcı başarısız olduğu için yedek metin kullanıldı; mutlaka insan incelemesi gerekir.",
    }
    if primary_error and primary_attempt is None:
        info["primary_error"] = primary_error[:700]
    if alternative_error:
        info["alternative_error"] = alternative_error[:700]
    if fallback_errors:
        info["fallback_provider_errors"] = fallback_errors[:3]

    if primary_attempt and alternative_attempt:
        comparison = compare_transcripts(
            primary_attempt["segments"], alternative_attempt["segments"],
            primary_provider=primary_attempt["provider"],
            alternative_provider=alternative_attempt["provider"],
        )
        cost_tracking.save_comparison(
            call_id=call_id,
            primary_provider=primary_attempt["provider"],
            alternative_provider=alternative_attempt["provider"],
            differences=comparison["differences"],
            uncertainty_flags=comparison["uncertainty_flags"],
            selected_provider=selected["provider"],
            review_required=comparison["review_required"],
        )
        info.update({
            "compared": True,
            "review_required": bool(comparison["review_required"]),
            "differences": comparison["differences"],
            "uncertainty_flags": comparison["uncertainty_flags"],
            "comparison_note": (
                f"{len(comparison['differences'])} fark, "
                f"{len(comparison['uncertainty_flags'])} belirsizlik işareti. "
                "Hiçbir sağlayıcı otomatik olarak doğru kabul edilmedi."
            ),
        })
    elif primary_error and primary_attempt is None:
        info["review_required"] = True
        info["comparison_note"] = "Birincil sağlayıcı başarısız; yedek transkript insan incelemesine alındı."
    elif compare and alternative and not can_use_alternative:
        info["comparison_note"] = "İkinci sağlayıcı karşılaştırması yönetici politikası kapalı olduğu için yapılmadı."
    return segments, info


def _base_result(call_id: str, language: str, transcript_info: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = dict(transcript_info)
    result["call_id"] = call_id
    result["language"] = language
    result["ai_engine"] = "vy-multi-ai-v3"
    return result


def process_audio(
    path: Path,
    *,
    forbidden: list[dict[str, Any]] | None = None,
    agent_name: str = "",
    qc_guideline: str = "",
    quality_weights: dict[str, int] | None = None,
    call_id: str = "",
    language: str = "de",
) -> dict[str, Any]:
    forbidden = forbidden or []
    cost_tracking.enforce_limits()
    try:
        segments, transcript_info = _transcribe(
            path, call_id=call_id, language=language,
            forbidden=forbidden, agent_name=agent_name or "",
        )
    except ProviderError as exc:
        return {
            **_base_result(call_id, language, {"provider": "", "review_required": True}),
            "fatal_error": str(exc)[:900],
            "transcript": [],
            "summary": str(exc)[:900],
        }
    try:
        return run_analysis(
            segments,
            forbidden=forbidden,
            agent_name=agent_name or "",
            qc_guideline=qc_guideline,
            quality_weights=quality_weights,
            call_id=call_id,
            language=language,
            transcript_info=transcript_info,
        )
    except Exception as exc:
        result = _base_result(call_id, language, transcript_info)
        result.update({
            "transcript": segments,
            "violations": exact_forbidden_highlights(segments, forbidden),
            "analysis_error": str(exc)[:900],
            "summary": f"Transkript oluşturuldu; AI analizi tamamlanamadı: {str(exc)[:400]}",
            "quality_score": None,
            "review_required": True,
        })
        return result


def process_stored(
    previous: dict[str, Any],
    *,
    forbidden: list[dict[str, Any]] | None = None,
    agent_name: str = "",
    qc_guideline: str = "",
    quality_weights: dict[str, int] | None = None,
    call_id: str = "",
    language: str = "de",
    audio_path: Path | None = None,
) -> dict[str, Any]:
    """Re-analyse a stored transcript without uploading audio again."""
    segments = previous.get("transcript") if isinstance(previous, dict) else None
    if not isinstance(segments, list) or not segments:
        if audio_path is not None:
            return process_audio(
                audio_path, forbidden=forbidden, agent_name=agent_name,
                qc_guideline=qc_guideline, quality_weights=quality_weights,
                call_id=call_id, language=language,
            )
        raise ProviderError("Saklanmış transkript bulunamadı.")
    cost_tracking.enforce_limits()
    transcript_info = {
        "provider": previous.get("provider") or "",
        "model": previous.get("model") or "",
        "primary_provider": previous.get("provider") or "",
        "alternative_provider": previous.get("alternative_provider") or "",
        "provider_role": "stored_transcript",
        "compared": bool(previous.get("compared")),
        "comparison_note": previous.get("comparison_note") or "Önceden oluşturulmuş transkript yeniden analiz edildi.",
        "review_required": bool(previous.get("review_required")),
        "selection_reason": "Saklanmış transkript yeniden kullanıldı; ses yüklenmedi.",
    }
    try:
        return run_analysis(
            segments, forbidden=forbidden or [], agent_name=agent_name or "",
            qc_guideline=qc_guideline, quality_weights=quality_weights,
            call_id=call_id, language=language, transcript_info=transcript_info,
        )
    except Exception as exc:
        result = _base_result(call_id, language, transcript_info)
        result.update({
            "transcript": segments,
            "violations": exact_forbidden_highlights(segments, forbidden),
            "analysis_error": str(exc)[:900],
            "summary": f"Transkript korundu; AI analizi tamamlanamadı: {str(exc)[:400]}",
            "quality_score": None, "review_required": True,
        })
        return result


def translate_saved(
    segments: list[dict[str, Any]],
    violations: list[dict[str, Any]] | None,
    *,
    call_id: str = "",
) -> dict[str, dict[str, Any]]:
    cost_tracking.enforce_limits()
    from .translation import translate_segments
    return translate_segments(
        segments, violations or [], call_id=call_id, source_lang="de", target_lang="tr"
    )


def test_provider(provider_name: str) -> dict[str, Any]:
    if provider_name not in PROVIDER_LABELS:
        raise ProviderError(f"Desteklenmeyen AI sağlayıcı: {provider_name}")
    provider = get_provider(provider_name, allow_inactive=True)
    if not provider.config.api_key and provider_name != "ollama":
        mark_test_result(provider_name, False, "API anahtarı yapılandırılmamış.")
        raise ProviderError(f"{PROVIDER_LABELS[provider_name]} API anahtarı yapılandırılmamış.")
    cost_tracking.enforce_limits()
    started = time.monotonic()
    try:
        result = provider.test_connection()
        cost, units, unit = cost_tracking.record_operation(
            provider=provider_name, operation="connection_test", status="success",
            model=result.model, usage=result.usage,
            duration_ms=int((time.monotonic() - started) * 1000),
            request_summary="low-cost connection test",
            response_summary=str(result.data)[:200],
        )
        mark_test_result(provider_name, True)
        return {
            "provider": provider_name, "status": "connected", "model": result.model,
            "cost_usd": cost, "units": units, "unit": unit,
            "response": result.data,
        }
    except Exception as exc:
        cost_tracking.record_operation(
            provider=provider_name, operation="connection_test", status="error",
            model=provider.config.model,
            duration_ms=int((time.monotonic() - started) * 1000), error=str(exc),
            request_summary="low-cost connection test",
        )
        mark_test_result(provider_name, False, str(exc))
        raise


def get_routing() -> dict[str, dict[str, Any]]:
    result = {}
    for row in store.list_routing():
        item = dict(row)
        item.pop("updated_at", None)
        result[item.pop("operation")] = item
    return result


def update_routing(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if not isinstance(payload.get("routing"), dict):
        raise ProviderError("routing nesnesi gerekli.")
    for operation, values in payload["routing"].items():
        if operation not in SUPPORTED_OPERATIONS or not isinstance(values, dict):
            raise ProviderError(f"Geçersiz işlem: {operation}")
        updates: dict[str, Any] = {}
        for key in ("primary_provider", "alternative_provider"):
            if key in values:
                provider = str(values[key] or "").strip()
                if provider and provider not in PROVIDER_LABELS:
                    raise ProviderError(f"Geçersiz sağlayıcı: {provider}")
                if provider:
                    try:
                        instance = get_provider(provider, operation=operation, allow_inactive=True)
                    except Exception as exc:
                        raise ProviderError(str(exc)) from exc
                    if not instance.supports(operation):
                        raise ProviderError(f"{PROVIDER_LABELS[provider]} {SUPPORTED_OPERATIONS[operation]} görevini desteklemiyor.")
                updates[key] = provider
        for key in ("use_alternative", "compare_enabled", "fallback_on_error"):
            if key in values:
                updates[key] = int(bool(values[key]))
        store.set_routing(operation, **updates)
    return get_routing()
