"""Batch translation with speaker context, phrase highlighting and AI review."""

from __future__ import annotations

import hashlib
import html
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from . import cost_tracking, store
from .config import PROVIDER_LABELS
from .http import ProviderError
from .providers import get_provider, mark_operation_result, provider_config


def _highlight_metadata(violation: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_phrase": str(violation.get("phrase") or ""),
        "match_type": str(violation.get("match_type") or "exact"),
        "explanation": str(violation.get("explanation") or ""),
        "category": str(violation.get("category") or "General"),
        "highlight_color": str(violation.get("highlight_color") or "yellow"),
    }


def _mark_text(text: str, violations: list[dict[str, Any]]) -> tuple[str, dict[str, dict[str, Any]]]:
    """Wrap recognized source phrases in DeepL <ph> placeholders."""
    spans: list[tuple[int, int, dict[str, Any]]] = []
    for violation in violations:
        phrase = str(violation.get("phrase") or "").strip()
        if not phrase or not str(violation.get("segment_id", "")):
            continue
        for match in re.finditer(re.escape(phrase), text, flags=re.IGNORECASE):
            spans.append((match.start(), match.end(), violation))
    def priority(violation: dict[str, Any]) -> int:
        if violation.get("highlight_color") == "red":
            return 3
        if violation.get("match_type") in {"similar", "contextual"} or violation.get("highlight_color") == "blue":
            return 1
        return 2
    spans.sort(key=lambda item: (
        item[0],
        -priority(item[2]),
        -(item[1] - item[0]),
    ))
    chosen: list[tuple[int, int, dict[str, Any]]] = []
    occupied_until = -1
    for start, end, violation in spans:
        if start < occupied_until:
            continue
        chosen.append((start, end, violation))
        occupied_until = end
    pieces: list[str] = []
    mapping: dict[str, dict[str, Any]] = {}
    cursor = 0
    for index, (start, end, violation) in enumerate(chosen, start=1):
        placeholder_id = f"h{index}"
        pieces.append(html.escape(text[cursor:start]))
        pieces.append(f'<ph id="{placeholder_id}">{html.escape(text[start:end])}</ph>')
        mapping[placeholder_id] = _highlight_metadata(violation)
        cursor = end
    pieces.append(html.escape(text[cursor:]))
    return "".join(pieces), mapping


def _parse_translation(translated: str, mapping: dict[str, dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    cleaned = translated.strip()
    if not mapping:
        return re.sub(r"<[^>]+>", "", cleaned), []
    try:
        root = ET.fromstring(f"<root>{cleaned}</root>")
    except ET.ParseError:
        return re.sub(r"<[^>]+>", "", cleaned), []
    text = "".join(root.itertext())
    highlights: list[dict[str, Any]] = []
    for node in root.iter("ph"):
        identifier = str(node.attrib.get("id") or "")
        metadata = dict(mapping.get(identifier) or {})
        phrase = "".join(node.itertext()).strip()
        if not metadata or not phrase:
            continue
        metadata["text_tr"] = phrase
        highlights.append(metadata)
    return text, highlights


def _contexts(segments: list[dict[str, Any]], index: int) -> str:
    current = segments[index]
    speaker = str(current.get("speaker") or "")
    nearby: list[str] = []
    for other in segments[max(0, index - 3):index]:
        if str(other.get("speaker") or "") == speaker:
            nearby.append(str(other.get("text") or ""))
    for other in segments[index + 1:index + 4]:
        if str(other.get("speaker") or "") == speaker:
            nearby.append(str(other.get("text") or ""))
    prefix = f"Speaker {speaker}: " if speaker else ""
    # Keep context useful without multiplying every neighboring segment into
    # large DeepL/LLM requests for long calls.
    return (prefix + " | ".join(part for part in nearby if part))[:1200]


def translation_model_label(items: dict[str, dict[str, Any]] | None = None) -> str:
    if items:
        names = list(dict.fromkeys(str(item.get("translation_provider") or "") for item in items.values()))
        names = [name for name in names if name]
        if names:
            labels = []
            for name in names:
                try:
                    model = provider_config(name, "translation").model or "varsayılan model"
                except Exception:
                    model = "model yapılandırması bekleniyor"
                labels.append(f"{PROVIDER_LABELS.get(name, name)} ({model})")
            return " + ".join(labels)
    policy = store.get_routing("translation") or {}
    name = str(policy.get("primary_provider") or "deepl")
    try:
        provider = get_provider(name, operation="translation", allow_inactive=True)
        model = provider.config.model or "varsayılan model"
    except Exception:
        model = "model yapılandırması bekleniyor"
    return f"{PROVIDER_LABELS.get(name, name)} ({model})"


def _review_status(items: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if not items:
        return {"provider": "", "status": "pending", "reason": "Çevrilecek parça yok."}
    reviewers = list(dict.fromkeys(
        str(item.get("translation_review_provider") or "")
        for item in items.values() if item.get("translation_reviewed") and item.get("translation_review_provider")
    ))
    failed = list(dict.fromkeys(
        str(item.get("translation_review_error") or "")
        for item in items.values() if item.get("translation_review_error")
    ))
    translators = list(dict.fromkeys(
        str(item.get("translation_provider") or "")
        for item in items.values() if item.get("translation_provider")
    ))
    translator_label = " + ".join(PROVIDER_LABELS.get(name, name) for name in translators) or "Çeviri sağlayıcısı"
    if reviewers:
        labels = [PROVIDER_LABELS.get(name, name) for name in reviewers]
        status = "partial" if failed else "completed"
        correction_count = sum(bool(item.get("translation_review_note")) for item in items.values())
        reason = f"{translator_label} çevirisi {len(reviewers)} AI sağlayıcısıyla kontrol edildi; {correction_count} düzeltme uygulandı."
        if failed:
            reason += f" Bazı sağlayıcılar kontrolü tamamlayamadı; ana çeviri korundu. Ayrıntı: {failed[0][:220]}"
        return {"provider": " + ".join(labels), "status": status, "reason": reason}
    if failed:
        return {"provider": "", "status": "skipped", "reason": f"{translator_label} çevirisi tamamlandı; AI kontrolü kullanılamadığı için sonuç korundu."}
    return {"provider": "", "status": "skipped", "reason": f"{translator_label} çevirisi tamamlandı; etkin metin AI kontrol sağlayıcısı yok."}


def _provider_block_reason(name: str) -> str:
    """Avoid known-broken/over-quota providers until the master tests them again."""
    row = store.get_provider_row(name)
    if not row:
        return ""
    error = str(row["last_error"] or "").casefold()
    known_failures = (
        "more credits", "insufficient_quota", "credit_balance_exhausted", "openrouter_credits",
        "invalid api key", "incorrect api key", "invalid or missing", "http 401:", "http 403:",
        "currently experiencing high demand", "http 503:",
    )
    return str(row["last_error"] or "")[:300] if any(token in error for token in known_failures) else ""


def translate_segments(
    segments: list[dict[str, Any]],
    violations: list[dict[str, Any]] | None = None,
    *,
    call_id: str = "",
    source_lang: str = "de",
    target_lang: str = "tr",
    review: bool = True,
) -> dict[str, dict[str, Any]]:
    """Batch-translate segments, then use available text AIs for parallel proofreading."""
    policy = store.get_routing("translation") or {}
    primary_name = str(policy.get("primary_provider") or "deepl")
    if not policy.get("fallback_on_error", True) and primary_name:
        fallback_names: list[str] = []
    else:
        fallback_names = list(dict.fromkeys([
            str(policy.get("alternative_provider") or ""), "deepl", "openrouter", "openai",
            "xai", "anthropic", "groq", "gemini", "ollama",
        ]))
    provider_names = list(dict.fromkeys([primary_name, *fallback_names]))
    provider_names = [name for name in provider_names if name]
    providers = []
    provider_errors: list[str] = []
    for name in provider_names:
        try:
            blocked_reason = _provider_block_reason(name)
            if blocked_reason:
                provider_errors.append(f"{PROVIDER_LABELS.get(name, name)}: son hata nedeniyle bağlantı testi yenilenene kadar atlandı.")
                continue
            provider = get_provider(name, operation="translation")
            if not provider.supports("translation"):
                continue
            if not provider.config.api_key and name != "ollama":
                continue
            providers.append(provider)
        except Exception as exc:
            provider_errors.append(f"{PROVIDER_LABELS.get(name, name)}: {str(exc)[:200]}")
    primary = next((provider for provider in providers if provider.name == primary_name), None)
    ordered_providers = ([primary] if primary else []) + [provider for provider in providers if provider is not primary]
    if not ordered_providers:
        detail = " | ".join(provider_errors[:3])
        raise ProviderError("Çeviri için etkin sağlayıcı bulunamadı. DeepL veya etkin bir metin AI sağlayıcısını bağlayın." + (f" {detail}" if detail else ""))
    violations_by_segment: dict[str, list[dict[str, Any]]] = {}
    for violation in violations or []:
        if not isinstance(violation, dict):
            continue
        key = str(violation.get("segment_id") or "")
        violations_by_segment.setdefault(key, []).append(violation)
    prepared: list[dict[str, Any]] = []
    for index, segment in enumerate(segments):
        segment_id = str(segment.get("id") or index + 1)
        original = str(segment.get("text") or "").strip()
        if not original:
            continue
        marked_text, mapping = _mark_text(original, violations_by_segment.get(segment_id, []))
        prepared.append({
            "id": segment_id, "original": original, "marked": marked_text,
            "mapping": mapping, "speaker": str(segment.get("speaker") or ""),
            "start": segment.get("start"), "end": segment.get("end"),
            "context": _contexts(segments, index),
        })
    if not prepared:
        return {}

    # DeepL accepts arrays of independent texts up to 128 KiB. Keep batches
    # comfortably below that limit while replacing one request per segment.
    chunks: list[list[dict[str, Any]]] = []
    chunk: list[dict[str, Any]] = []
    chunk_chars = 0
    for item in prepared:
        item_chars = len(item["marked"].encode("utf-8"))
        if chunk and (len(chunk) >= 40 or chunk_chars + item_chars > 48_000):
            chunks.append(chunk)
            chunk, chunk_chars = [], 0
        chunk.append(item)
        chunk_chars += item_chars
    if chunk:
        chunks.append(chunk)

    result: dict[str, dict[str, Any]] = {}
    used_providers: set[str] = set()
    failed_providers: dict[str, str] = {}
    for chunk_index, batch in enumerate(chunks, start=1):
        last_error = ""
        translated_batch = None
        chunk_provider_name = ""
        for provider in ordered_providers:
            if provider.name in failed_providers:
                last_error = failed_providers[provider.name]
                continue
            started = time.monotonic()
            try:
                mapping_enabled = any(item["mapping"] for item in batch)
                if provider.name == "deepl":
                    response = provider.execute(
                        "translation", texts=[item["marked"] for item in batch],
                        source_lang=source_lang, target_lang=target_lang,
                        contexts=["\n".join(item["context"] for item in batch if item["context"])[:9000]],
                        xml_tags=mapping_enabled,
                    )
                    raw_texts = response.data.get("translations", [])
                    if len(raw_texts) != len(batch):
                        raise ProviderError("DeepL beklenen sayıda çeviri döndürmedi.")
                    translated_batch = [str(value) for value in raw_texts]
                else:
                    llm_items = [
                        {"id": item["id"], "text": item["marked"], "context": item["context"]}
                        for item in batch
                    ]
                    response = provider.execute(
                        "translation", items=llm_items,
                        source_lang=source_lang, target_lang=target_lang,
                    )
                    returned = response.data.get("translations", [])
                    by_id = {str(entry.get("id")): str(entry.get("text_tr") or "") for entry in returned if isinstance(entry, dict)}
                    if set(by_id) != {item["id"] for item in batch} or any(not value.strip() for value in by_id.values()):
                        raise ProviderError(f"{provider.label} çeviri parçaları eksik veya yinelenmiş döndürdü.")
                    translated_batch = [by_id[item["id"]] for item in batch]
                parsed_batch = []
                for item, raw_text in zip(batch, translated_batch):
                    translated_text, highlights = _parse_translation(raw_text, item["mapping"])
                    if item["mapping"] and len(highlights) != len(item["mapping"]):
                        raise ProviderError(f"{provider.label} yasaklı ifade işaretlerini koruyamadı; bu parça başka sağlayıcıyla yeniden çevrilecek.")
                    parsed_batch.append((translated_text, highlights))
                translated_batch = parsed_batch
                duration_ms = int((time.monotonic() - started) * 1000)
                source_digest = hashlib.sha256("\n".join(item["original"] for item in batch).encode("utf-8")).hexdigest()[:16]
                cost_tracking.record_operation(
                    provider=provider.name, operation="translation", status="success",
                    model=response.model, call_id=call_id, usage=response.usage,
                    duration_ms=duration_ms,
                    idempotency_key=f"translation:{call_id}:{provider.name}:{chunk_index}:{source_digest}",
                    request_summary=f"{source_lang}->{target_lang} batch={chunk_index}/{len(chunks)} segments={len(batch)} chars={sum(len(item['original']) for item in batch)}",
                    response_summary=f"segments={len(batch)}",
                )
                cost_tracking.log_dispatch(
                    call_id=call_id, provider=provider.name, operation="translation",
                    fields=["text", "speaker", "context", "source_lang", "target_lang", "glossary_id"],
                    purpose="German/Turkish segment translation and phrase-highlight preservation",
                    record_count=len(batch),
                )
                mark_operation_result(provider.name, True)
                used_providers.add(provider.name)
                chunk_provider_name = provider.name
                break
            except Exception as exc:
                last_error = str(exc)
                failed_providers[provider.name] = last_error
                cost_tracking.record_operation(
                    provider=provider.name, operation="translation", status="error",
                    model=provider.config.model, call_id=call_id,
                    duration_ms=int((time.monotonic() - started) * 1000), error=last_error,
                    request_summary=f"batch={chunk_index}/{len(chunks)} segments={len(batch)}",
                )
                mark_operation_result(provider.name, False, last_error)
        if translated_batch is None:
            raise ProviderError(f"Çeviri sağlayıcıları batch {chunk_index}/{len(chunks)} parçasını çeviremedi: {last_error[:500]}")
        for item, (translated_text, highlights) in zip(batch, translated_batch):
            result[item["id"]] = {
                "text_tr": translated_text,
                "highlights_tr": highlights,
                "original_text": item["original"],
                "context": item["context"],
                "speaker": item["speaker"], "start": item["start"], "end": item["end"],
                "translation_reviewed": False,
                "translation_provider": chunk_provider_name or primary_name,
            }
    if review and result:
        _apply_llm_reviews(result, call_id, excluded_providers=used_providers)
    return result


def _review_one(provider_name: str, pairs: list[dict[str, str]], call_id: str) -> tuple[str, dict[str, str] | None, str]:
    provider = get_provider(provider_name, operation="review")
    started = time.monotonic()
    try:
        response = provider.execute("review", pairs=pairs, language="de")
        raw_items = response.data.get("items") if isinstance(response.data, dict) else None
        if not isinstance(raw_items, list):
            raise ProviderError(f"{provider.label} beklenen düzeltme listesini döndürmedi.")
        requested = {str(pair["id"]) for pair in pairs}
        corrections: dict[str, str] = {}
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            identifier = str(entry.get("id") or "")
            text = str(entry.get("text_tr") or "").strip()
            if identifier not in requested or not text:
                raise ProviderError(f"{provider.label} geçersiz çeviri düzeltmesi döndürdü.")
            corrections[identifier] = text
        cost_tracking.record_operation(
            provider=provider_name, operation="translation_review", status="success",
            model=response.model, call_id=call_id, usage=response.usage,
            duration_ms=int((time.monotonic() - started) * 1000),
            request_summary=f"segments={len(pairs)}", response_summary=f"corrections={len(corrections)}",
        )
        cost_tracking.log_dispatch(
            call_id=call_id, provider=provider_name, operation="translation_review",
            fields=["German source", "Turkish translation draft"],
            purpose="Independent German-to-Turkish translation proofreading",
            record_count=len(pairs),
        )
        mark_operation_result(provider_name, True)
        return provider_name, corrections, ""
    except Exception as exc:
        error = str(exc)[:400]
        cost_tracking.record_operation(
            provider=provider_name, operation="translation_review", status="error",
            model=provider.config.model, call_id=call_id,
            duration_ms=int((time.monotonic() - started) * 1000), error=error,
            request_summary=f"segments={len(pairs)}",
        )
        mark_operation_result(provider_name, False, error)
        return provider_name, None, error


def _apply_llm_reviews(
    items: dict[str, dict[str, Any]], call_id: str, *, excluded_providers: set[str] | None = None,
) -> None:
    translation_policy = store.get_routing("translation") or {}
    if not translation_policy.get("compare_enabled"):
        return
    preferred_reviewer = str(translation_policy.get("alternative_provider") or "")
    candidates = list(dict.fromkeys([
        preferred_reviewer, "openai", "openrouter", "xai", "anthropic", "gemini", "groq", "ollama",
    ]))
    candidates = [name for name in candidates if name and name not in (excluded_providers or set())]
    reviewers: list[str] = []
    selection_errors: list[str] = []
    for candidate in candidates:
        try:
            config = provider_config(candidate, operation="review")
            if not config.active or (not config.api_key and candidate != "ollama"):
                continue
            blocked_reason = _provider_block_reason(candidate)
            if blocked_reason:
                error = blocked_reason.casefold()
                reason = "kredi/limit hatası" if any(token in error for token in ("more credits", "insufficient_quota", "credit_balance_exhausted", "openrouter_credits", "http 402")) else "önceki bağlantı/servis hatası"
                selection_errors.append(f"{PROVIDER_LABELS.get(candidate, candidate)} {reason} nedeniyle atlandı; entegrasyondan bağlantı testi yapınca yeniden denenecek.")
                continue
            provider = get_provider(candidate, operation="review")
            if provider.supports("review"):
                reviewers.append(candidate)
        except Exception as exc:
            selection_errors.append(f"{PROVIDER_LABELS.get(candidate, candidate)}: {str(exc)[:200]}")
    if not reviewers:
        if selection_errors:
            for item in items.values():
                item["translation_review_error"] = selection_errors[0][:300]
        return
    pairs = [
        {
            "id": key,
            "german": value["original_text"],
            "draft_turkish": value["text_tr"],
            "context": value.get("context", ""),
            "protected_terms": [str(entry.get("text_tr") or "") for entry in value.get("highlights_tr", []) if entry.get("text_tr")],
        }
        for key, value in items.items()
    ]
    outcomes: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=min(8, len(reviewers))) as pool:
        futures = [pool.submit(_review_one, name, pairs, call_id) for name in reviewers]
        for future in as_completed(futures):
            provider_name, corrections, error = future.result()
            if corrections is not None:
                outcomes[provider_name] = corrections
            elif error:
                errors.append(f"{PROVIDER_LABELS.get(provider_name, provider_name)}: {error[:200]}")
    if selection_errors:
        errors.extend(selection_errors[:2])
    if not outcomes:
        for item in items.values():
            if errors:
                item["translation_review_error"] = errors[0][:300]
        return

    successes = len(outcomes)
    quorum = 1 if successes == 1 else 2
    for key, item in items.items():
        base = str(item["text_tr"])
        protected = [str(entry.get("text_tr") or "").casefold() for entry in item.get("highlights_tr", []) if entry.get("text_tr")]
        votes: dict[str, list[str]] = {}
        raw_text: dict[str, str] = {}
        for provider_name, corrections in outcomes.items():
            corrected = str(corrections.get(key) or "").strip()
            if not corrected or corrected.casefold() == base.casefold():
                continue
            if any(term not in corrected.casefold() for term in protected):
                continue
            normalized = re.sub(r"\s+", " ", corrected).strip().casefold()
            votes.setdefault(normalized, []).append(provider_name)
            raw_text[normalized] = corrected
        winners = [(normalized, names) for normalized, names in votes.items() if len(names) >= quorum]
        item["translation_reviewed"] = True
        item["translation_review_provider"] = ",".join(outcomes)
        if len(winners) == 1:
            normalized, names = winners[0]
            item["text_tr"] = raw_text[normalized]
            item["translation_review_provider"] = ",".join(names)
            item["translation_review_note"] = "corrected"
        elif votes:
            # Disagreement never overwrites the complete primary translation.
            item["translation_review_error"] = "AI çeviri düzeltmeleri uyuşmadı; güvenli olması için ana çeviri korundu."


__all__ = ["translate_segments", "translation_model_label", "PROVIDER_LABELS"]
