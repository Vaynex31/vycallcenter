"""AI analysis orchestration: OpenAI result + deterministic QC + translation."""

from __future__ import annotations

import time
from typing import Any

from . import cost_tracking, store
from .authority_review import review_public_authority
from .config import PROVIDER_LABELS
from .http import ProviderError
from .providers import get_provider, mark_operation_result, provider_config
from .quality_control import normalize_analysis, propagate_translation_highlights
from .translation import translate_segments, translation_model_label


def run_analysis(
    segments: list[dict[str, Any]],
    *,
    forbidden: list[dict[str, Any]] | None = None,
    agent_name: str = "",
    qc_guideline: str = "",
    quality_weights: dict[str, int] | None = None,
    call_id: str = "",
    language: str = "de",
    transcript_info: dict[str, Any] | None = None,
    translate: bool = True,
) -> dict[str, Any]:
    """Produce the stored analysis result for one call."""
    policy = store.get_routing("analysis") or {}
    provider_name = str(policy.get("primary_provider") or "openai")
    validator_name = str(policy.get("alternative_provider") or "")
    # Keep the selected analysis provider first. Providers marked inactive or
    # with a recent billing/authentication failure are filtered below; do not
    # silently route back through OpenRouter after it has been disabled.
    fallback_names = [validator_name, "xai", "anthropic", "groq", "openai", "gemini", "ollama"]
    provider_names = list(dict.fromkeys([provider_name, *fallback_names]))
    configured = []
    unavailable: list[str] = []
    for name in provider_names:
        try:
            config = provider_config(name, operation="analysis")
            if config.active and (config.api_key or name == "ollama"):
                row = store.get_provider_row(name)
                last_error = str(row["last_error"] or "") if row else ""
                normalized_error = last_error.lower()
                if any(marker in normalized_error for marker in (
                    "http 402", "insufficient_quota", "no credits remaining",
                    "insufficient credits", "billing hard limit",
                )):
                    unavailable.append(f"{PROVIDER_LABELS.get(name, name)}: önceki API hatası kredi/bakiye yetersizliği gösteriyor")
                    continue
                configured.append(name)
        except Exception:
            continue
    if provider_name not in configured:
        configured = [name for name in configured if name != provider_name]
    if not configured:
        detail = "; ".join(unavailable)
        raise ProviderError("Görüşme analizi için çalışan bir AI sağlayıcısı yok. " + detail)

    def call_analysis(name: str) -> tuple[Any, dict[str, Any], int]:
        provider = get_provider(name, operation="analysis")
        if not provider.supports("analysis"):
            raise ProviderError(f"{name} görüşme analizini desteklemiyor.")
        started_at = time.monotonic()
        try:
            options: dict[str, Any] = {}
            if name == "gemini":
                # Gemini's default medium thinking caused multi-minute analysis runs.
                # Low thinking preserves the same schema and evidence requirements while
                # reducing latency; one bounded attempt lets the router fail over promptly.
                options = {"thinking_level": "low", "timeout_seconds": 240, "retry_count": 0}
            response = provider.execute(
                "analysis", segments=segments, forbidden=forbidden or [],
                agent_name=agent_name or "", qc_guideline=qc_guideline,
                quality_weights=quality_weights or {}, language=language, **options,
            )
            cost_tracking.record_operation(
                provider=name, operation="analysis", status="success", model=response.model,
                call_id=call_id, usage=response.usage,
                duration_ms=int((time.monotonic() - started_at) * 1000),
                request_summary=f"segments={len(segments)} forbidden={len(forbidden or [])}",
                response_summary="structured analysis received",
            )
            mark_operation_result(name, True)
            return response, response.data, int((time.monotonic() - started_at) * 1000)
        except Exception as exc:
            cost_tracking.record_operation(
                provider=name, operation="analysis", status="error",
                model=provider.config.model, call_id=call_id,
                duration_ms=int((time.monotonic() - started_at) * 1000),
                request_summary=f"segments={len(segments)}", error=str(exc),
            )
            mark_operation_result(name, False, str(exc))
            raise

    translations: dict[str, dict[str, Any]] = {}
    response = None
    used_provider = ""
    failed_providers: list[str] = []
    provider_errors: list[str] = []
    primary_error = ""
    for name in configured:
        try:
            response, raw_result, _ = call_analysis(name)
            used_provider = name
            break
        except Exception as exc:
            failed_providers.append(name)
            primary_error = str(exc)
            lowered = primary_error.casefold()
            if "http 503" in lowered:
                reason = "geçici servis yoğunluğu (HTTP 503)"
            elif "http 402" in lowered or "credit" in lowered or "kredi" in lowered:
                reason = "kredi/bakiye yetersizliği"
            elif "http 401" in lowered or "http 403" in lowered:
                reason = "API anahtarı veya erişim yetkisi hatası"
            else:
                reason = primary_error[:260]
            provider_errors.append(f"{PROVIDER_LABELS.get(name, name)}: {reason}")
    if response is None:
        details = provider_errors + unavailable
        raise ProviderError(
            "Görüşme analizi tamamlanamadı. " + "; ".join(details)
            if details else primary_error or "Tüm yapılandırılmış AI analiz sağlayıcıları başarısız oldu."
        )

    try:
        result = normalize_analysis(
            raw_result,
            segments=segments,
            forbidden=forbidden or [],
            qc_guideline=qc_guideline,
            quality_weights=quality_weights,
        )
        cost_tracking.log_dispatch(
            call_id=call_id, provider=used_provider, operation="analysis",
            fields=["transcript", "speaker", "timestamps", "forbidden_phrases", "qc_guideline", "quality_weights"],
            purpose="German sales/QC analysis with Turkish explanations",
            record_count=len(segments),
        )
    except Exception as exc:
        raise

    # Run an independent model check when configured. A disagreement on the
    # decision is surfaced as uncertain rather than silently choosing a side.
    review_names = list(dict.fromkeys([validator_name, "xai", "gemini", "anthropic", "groq"]))
    review_names = [name for name in review_names if name in configured and name != used_provider and name not in failed_providers]
    review = {"provider": "Claude + Groq", "status": "skipped", "reason": "İkinci karar sağlayıcılarının API anahtarları henüz yapılandırılmamış."}
    if policy.get("compare_enabled") and review_names:
        reviewers = []
        disagreements = []
        review_errors = []
        for review_provider_name in review_names:
            try:
                _, review_raw, _ = call_analysis(review_provider_name)
                second = normalize_analysis(
                    review_raw, segments=segments, forbidden=forbidden or [],
                    qc_guideline=qc_guideline, quality_weights=quality_weights,
                )
                reviewers.append(PROVIDER_LABELS.get(review_provider_name, review_provider_name))
                for field in ("qc_decision", "sales_outcome"):
                    first_value, second_value = result.get(field), second.get(field)
                    if first_value and second_value and first_value != second_value:
                        disagreements.append({
                            "field": field, "primary": first_value,
                            "review": second_value,
                            "provider": PROVIDER_LABELS.get(review_provider_name, review_provider_name),
                        })
            except Exception as exc:
                review_errors.append(PROVIDER_LABELS.get(review_provider_name, review_provider_name))
                mark_operation_result(review_provider_name, False, str(exc))
        review = {
            "provider": " + ".join(reviewers or ["İkinci AI"]),
            "status": "disagreement" if disagreements else "error" if review_errors else "completed",
            "reason": "Kararlar uyuşmadı; QC ve satış sonucu belirsiz bırakıldı." if disagreements else "Karar ikinci AI sağlayıcılarıyla karşılaştırıldı." if reviewers else "İkinci AI kontrolü tamamlanamadı.",
            "disagreements": disagreements,
            "errors": review_errors,
        }
        if disagreements or review_errors:
            result["qc_decision"] = "uncertain"
            result["sales_outcome"] = "uncertain"
            result["review_required"] = True
    if failed_providers:
        result["review_required"] = True
        result["provider_fallback"] = {
            "failed": [PROVIDER_LABELS.get(name, name) for name in failed_providers],
            "selected": PROVIDER_LABELS.get(used_provider, used_provider),
        }
    result["analysis_review"] = review

    # A separate, optional Perplexity pass looks only for public/legal-authority
    # signals. It never changes QC, sales outcome, or the existing color marks.
    result["authority_review"] = review_public_authority(segments)

    result.update(transcript_info or {})
    result["transcript"] = segments
    result["language"] = language
    result["ai_engine"] = "vy-multi-ai-v3"
    result["analysis_provider"] = PROVIDER_LABELS.get(used_provider, used_provider)
    result["analysis_model"] = response.model
    result["transcription_review"] = {
        "provider": "Multi-AI comparison",
        "status": "completed" if transcript_info and transcript_info.get("compared") else "pending",
        "reason": (transcript_info or {}).get("comparison_note")
        or "Tek transkripsiyon sağlayıcısı kullanıldı; ikinci sağlayıcı karşılaştırması yapılmadı.",
    }
    result.pop("translation_error", None)
    if translate:
        try:
            translations = translate_segments(
                segments, result.get("violations", []), call_id=call_id,
                source_lang=language, target_lang="tr",
            )
            for segment in segments:
                translated = translations.get(str(segment.get("id")))
                if not translated:
                    continue
                segment["translation_tr"] = translated["text_tr"]
                segment["translation_highlights"] = translated["highlights_tr"]
                segment["translation_source"] = translated["original_text"]
            from .translation import _review_status
            result["translation_review"] = _review_status(translations)
            result["translation_language"] = "tr"
            result["translation_model"] = translation_model_label(translations)
            propagate_translation_highlights(result)
        except Exception as exc:
            result["translation_error"] = str(exc)[:700]
            result["translation_review"] = {
                "provider": "DeepL", "status": "error", "reason": str(exc)[:500],
            }
    return result
