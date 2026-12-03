"""Transcript normalization and provider-to-provider comparison."""

from __future__ import annotations

import difflib
import math
import re
import unicodedata
from typing import Any

_TOKEN_RE = re.compile(
    r"\b(?:DE\d{2}\s?\d{2}(?:\s?\d{4}){3}\s?\d{2}|[A-Z]{2}\d{2}[A-Z0-9]{10,30}|\d+(?:[.,]\d+)?|[^\W\d_]+)\b",
    re.UNICODE,
)
_IBAN_RE = re.compile(r"\b(?:DE\d{2}|[A-Z]{2}\d{2})[\sA-Z0-9]{10,30}\b", re.IGNORECASE)
_NUMBER_RE = re.compile(r"\b\d+(?:[.,]\d+)?\b")
_NEGATION_RE = re.compile(r"\b(nicht|kein|keine|keinen|nie|niemals|ohne|ausgeschlossen|niemand)\b", re.IGNORECASE)
_UMLAUT_RE = re.compile(r"[äöüßÄÖÜ]", re.UNICODE)


def _confidence(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    if number > 1:
        # ElevenLabs reports log probabilities; convert to a 0..1 confidence.
        try:
            number = math.exp(number)
        except OverflowError:
            number = 1.0
    return max(0.0, min(1.0, number))


def segments_from_assemblyai(raw: dict[str, Any]) -> list[dict[str, Any]]:
    words = [item for item in (raw.get("words") or []) if isinstance(item, dict)]
    by_text: dict[float, list[dict[str, Any]]] = {}
    for word in words:
        try:
            start = float(word.get("start", 0)) / 1000
        except (TypeError, ValueError):
            continue
        by_text.setdefault(round(start, 3), []).append(word)
    segments: list[dict[str, Any]] = []
    utterances = [item for item in (raw.get("utterances") or []) if isinstance(item, dict)]
    if utterances:
        for index, item in enumerate(utterances, start=1):
            try:
                start = float(item.get("start", 0)) / 1000
                end = float(item.get("end", 0)) / 1000
            except (TypeError, ValueError):
                continue
            confidences = [
                confidence for word in words
                if start - 0.01 <= float(word.get("start", 0)) / 1000 <= end + 0.01
                if (confidence := _confidence(word.get("confidence"))) is not None
            ]
            confidence_value = round(sum(confidences) / len(confidences), 3) if confidences else None
            segments.append({
                "id": str(index),
                "start": round(start, 3),
                "end": round(end, 3),
                "speaker": str(item.get("speaker") or "A"),
                "text": str(item.get("text") or "").strip(),
                "confidence": confidence_value,
                "unclear": bool(confidence_value is not None and confidence_value < 0.55),
            })
    if segments:
        return [segment for segment in segments if segment["text"]]
    # Fallback when utterance data is unavailable: group words into turns.
    current: dict[str, Any] | None = None
    for word in words:
        try:
            start = float(word.get("start", 0)) / 1000
            end = float(word.get("end", 0)) / 1000
        except (TypeError, ValueError):
            continue
        speaker = str(word.get("speaker") or "A")
        if current is None or current["speaker"] != speaker or start - current["end"] > 1.15:
            if current:
                segments.append(current)
            current = {"id": str(len(segments) + 1), "start": start, "end": end,
                       "speaker": speaker, "text": str(word.get("text") or "").strip(),
                       "confidence": _confidence(word.get("confidence")), "unclear": False}
        else:
            current["end"] = end
            current["text"] = (current["text"] + " " + str(word.get("text") or "").strip()).strip()
    if current and current["text"]:
        segments.append(current)
    for segment in segments:
        segment["unclear"] = bool(segment.get("confidence") is not None and segment["confidence"] < 0.55)
    return segments


def segments_from_elevenlabs(raw: dict[str, Any]) -> list[dict[str, Any]]:
    words = [item for item in (raw.get("words") or []) if isinstance(item, dict)]
    segments: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for word in words:
        if str(word.get("type") or "word") != "word":
            continue
        try:
            start = float(word.get("start"))
            end = float(word.get("end"))
        except (TypeError, ValueError):
            continue
        text = str(word.get("text") or "").strip()
        if not text:
            continue
        speaker = str(word.get("speaker_id") or "unknown")
        confidence = _confidence(word.get("logprob"))
        new_turn = (
            current is None
            or current["speaker"] != speaker
            or start - current["end"] > 1.15
            or (current["text"].endswith((".", "?", "!")) and start - current["end"] > 0.25)
        )
        if new_turn:
            if current:
                segments.append(current)
            current = {"id": str(len(segments) + 1), "start": round(start, 3), "end": round(end, 3),
                       "speaker": speaker, "text": text, "confidence": confidence, "unclear": bool(confidence is not None and confidence < 0.55)}
        else:
            current["end"] = round(end, 3)
            separator = "" if text.startswith((",", ".", "!", "?", ":", ";")) else " "
            current["text"] = (current["text"] + separator + text).strip()
            if confidence is not None and current["confidence"] is not None:
                current["confidence"] = round(min(current["confidence"], confidence), 3)
    if current and current["text"]:
        segments.append(current)
    if not segments and str(raw.get("text") or "").strip():
        segments.append({
            "id": "1", "start": 0.0, "end": float(raw.get("audio_duration_secs") or 0),
            "speaker": "unknown", "text": str(raw.get("text") or "").strip(),
            "confidence": _confidence(raw.get("language_probability")), "unclear": True,
        })
    return segments


def segments_from_speechmatics(raw: dict[str, Any]) -> list[dict[str, Any]]:
    utterances = raw.get("speechmatics_results") or []
    segments: list[dict[str, Any]] = []
    for item in utterances:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if item.get("type") == "punctuation":
            if segments and text:
                segments[-1]["text"] += text
            continue
        if not text:
            continue
        start, end = float(item.get("start") or 0), float(item.get("end") or 0)
        speaker = str(item.get("speaker") or "unknown")
        if segments and segments[-1]["speaker"] == speaker and start - segments[-1]["end"] < 1.2:
            separator = "" if text[:1] in ",.!?:;" else " "
            segments[-1]["text"] += separator + text
            segments[-1]["end"] = end
            continue
        confidence = _confidence(item.get("confidence"))
        segments.append({"id": str(len(segments) + 1), "start": round(start, 3), "end": round(end, 3),
                         "speaker": speaker, "text": text, "confidence": confidence,
                         "unclear": bool(confidence is not None and confidence < 0.55)})
    return segments


def segments_from_gladia(raw: dict[str, Any]) -> list[dict[str, Any]]:
    utterances = raw.get("gladia_utterances") or []
    segments = []
    for index, item in enumerate(utterances, 1):
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        confidence = _confidence(item.get("confidence"))
        segments.append({"id": str(index), "start": round(float(item.get("start") or 0), 3),
                         "end": round(float(item.get("end") or 0), 3),
                         "speaker": str(item.get("speaker") or "unknown"), "text": text,
                         "confidence": confidence,
                         "unclear": bool(confidence is not None and confidence < 0.55)})
    return segments


def _tokenize(text: str) -> list[str]:
    return [match.group(0) for match in _TOKEN_RE.finditer(str(text or ""))]


def _normalise(token: str) -> str:
    return unicodedata.normalize("NFKC", token).casefold()


def _token_owner(index: int, owners: list[str]) -> tuple[str, float]:
    owner = owners[index] if index < len(owners) else (owners[-1] if owners else "")
    return owner, 0.0


def compare_transcripts(
    primary_segments: list[dict[str, Any]],
    alternative_segments: list[dict[str, Any]],
    *,
    primary_provider: str,
    alternative_provider: str,
) -> dict[str, Any]:
    """Compare two transcripts without declaring either one correct."""
    primary_tokens: list[str] = []
    alternative_tokens: list[str] = []
    primary_owners: list[str] = []
    alternative_owners: list[str] = []
    for segment in primary_segments:
        for token in _tokenize(segment.get("text", "")):
            primary_tokens.append(token)
            primary_owners.append(str(segment.get("id", "")))
    for segment in alternative_segments:
        for token in _tokenize(segment.get("text", "")):
            alternative_tokens.append(token)
            alternative_owners.append(str(segment.get("id", "")))
    primary_norm = [_normalise(token) for token in primary_tokens]
    alternative_norm = [_normalise(token) for token in alternative_tokens]
    matcher = difflib.SequenceMatcher(None, primary_norm, alternative_norm, autojunk=False)
    differences: list[dict[str, Any]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        primary_text = " ".join(primary_tokens[i1:i2])
        alternative_text = " ".join(alternative_tokens[j1:j2])
        owner = primary_owners[i1] if i1 < len(primary_owners) else (alternative_owners[j1] if j1 < len(alternative_owners) else "")
        difference_type = {
            "delete": "missing_from_alternative",
            "insert": "extra_in_alternative",
            "replace": "different_wording",
        }.get(tag, tag)
        differences.append({
            "type": difference_type,
            "segment_id": owner,
            "primary_text": primary_text,
            "alternative_text": alternative_text,
            "primary_index": i1,
            "alternative_index": j1,
        })
    uncertainty_flags: list[dict[str, Any]] = []
    for index, token in enumerate(primary_tokens):
        flags = []
        if _IBAN_RE.search(token):
            flags.append("iban_or_account_number")
        elif _NUMBER_RE.search(token):
            flags.append("number_or_amount")
        if _NEGATION_RE.search(token):
            flags.append("negation")
        if _UMLAUT_RE.search(token):
            flags.append("german_special_character")
        if not flags:
            continue
        uncertainty_flags.append({
            "type": "sensitive_token",
            "flags": flags,
            "text": token,
            "segment_id": primary_owners[index],
        })
    for segment in primary_segments:
        if segment.get("unclear") or (segment.get("confidence") is not None and float(segment["confidence"]) < 0.55):
            uncertainty_flags.append({
                "type": "low_confidence",
                "flags": ["low_confidence"],
                "text": str(segment.get("text", "")),
                "segment_id": str(segment.get("id", "")),
                "confidence": segment.get("confidence"),
            })
    for difference in differences:
        combined = f"{difference['primary_text']} {difference['alternative_text']}"
        sensitive = []
        if _IBAN_RE.search(combined):
            sensitive.append("iban_mismatch")
        if _NUMBER_RE.search(combined):
            sensitive.append("number_mismatch")
        if _NEGATION_RE.search(combined):
            sensitive.append("negation_mismatch")
        if sensitive:
            uncertainty_flags.append({
                "type": "provider_disagreement",
                "flags": sensitive,
                "text": combined,
                "segment_id": difference["segment_id"],
            })
    return {
        "primary_provider": primary_provider,
        "alternative_provider": alternative_provider,
        "differences": differences,
        "uncertainty_flags": uncertainty_flags,
        "review_required": bool(differences or uncertainty_flags),
        "decision": "kein Anbieter automatisch als korrekt akzeptiert; menschliche Prüfung bei Abweichungen",
    }
