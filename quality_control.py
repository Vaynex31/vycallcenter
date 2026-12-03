"""Deterministic QC validation layered on top of OpenAI analysis."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

QC_CHECKS = (
    "qc_script_exact", "relevant_questions", "sales_promise_compliance",
    "customer_data_match", "contract_customer_match", "professional_behavior",
)
RED_AUTHORITY_PATTERN = re.compile(
    r"\b(?:rechtsanwalt\w*|rechtsbeistand\w*|anwalt\w*|polizei\w*|gericht\w*|klage\w*|"
    r"rechtliche\s+schritte|verbraucherschutz\w*|verbraucherzentrale\w*|staatsanwalt\w*|richter\w*|"
    r"datenschutzbeh(?:ö|oe)rde\w*|beh(?:ö|oe)rde\w*|bürgermeister\w*|buergermeister\w*|"
    r"landrat\w*|regierungspräsident\w*|regierungspräsidentin\w*|öffentliche[rn]?\s+amt|"
    r"öffentliche[rn]?\s+dienst|public\s+authority|government\s+office|avukat\w*|polis\w*|"
    r"mahkeme\w*|savcılık\w*|tüketici\s+haklar\w*|tüketici\s+merkez\w*|hukuki\s+işlem\w*|dava\w*)\b",
    re.IGNORECASE,
)


def _normalise(value: str) -> str:
    return re.sub(r"[^\w]+", " ", unicodedata.normalize("NFKC", str(value)).casefold()).strip()


def highlight_color(violation: dict[str, Any]) -> str:
    # Only the matched phrase/category controls red; explanations can mention
    # authorities as context and must not recolor an unrelated phrase.
    text = f"{violation.get('category', '')} {violation.get('phrase', '')}"
    if RED_AUTHORITY_PATTERN.search(text):
        return "red"
    if violation.get("match_type") in {"similar", "contextual"}:
        return "blue"
    return "yellow"


def exact_forbidden_highlights(
    segments: list[dict[str, Any]], forbidden: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Find literal configured phrases even when an external analysis model is down."""
    findings: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for rule in forbidden or []:
        if not isinstance(rule, dict):
            continue
        configured = str(rule.get("phrase") or "").strip()
        if not configured:
            continue
        for variant in re.split(r"\s*(?:/|\|)\s*", configured):
            words = [word for word in re.split(r"\s+", variant.strip()) if word]
            if not words:
                continue
            pattern = re.compile(
                r"(?<!\w)" + r"[\W_]+".join(re.escape(word) for word in words) + r"(?!\w)",
                re.IGNORECASE,
            )
            for segment in segments:
                if not isinstance(segment, dict):
                    continue
                sid = str(segment.get("id") or "")
                for match in pattern.finditer(str(segment.get("text") or "")):
                    key = (sid, _normalise(match.group(0)))
                    if key in seen:
                        continue
                    seen.add(key)
                    finding = {
                        "segment_id": sid,
                        "phrase": match.group(0),
                        "speaker": str(segment.get("speaker") or "unknown"),
                        "timestamp": segment.get("start", 0),
                        "category": str(rule.get("category") or "Yasaklı ifade")[:120],
                        "severity": rule.get("severity") if rule.get("severity") in {"low", "medium", "high"} else "high",
                        "match_type": "exact",
                        "source": "configured_phrase",
                        "explanation": "Yasaklı ifade listesinde birebir eşleşme bulundu. AI analizi başarısız olduğu için QC kararı verilmedi.",
                    }
                    finding["highlight_color"] = highlight_color(finding)
                    findings.append(finding)
    return findings


def refresh_highlight_colors(
    analysis: dict[str, Any], forbidden: list[dict[str, Any]] | None = None,
) -> None:
    """Rebuild exact configured hits and normalize saved color metadata for display."""
    segments = analysis.get("transcript") if isinstance(analysis.get("transcript"), list) else []
    violations = analysis.get("violations") if isinstance(analysis.get("violations"), list) else []
    by_key = {
        (str(item.get("segment_id") or ""), _normalise(str(item.get("phrase") or ""))): item
        for item in violations if isinstance(item, dict)
    }
    for finding in exact_forbidden_highlights(segments, forbidden):
        key = (finding["segment_id"], _normalise(finding["phrase"]))
        existing = by_key.get(key)
        if existing:
            existing["match_type"] = "exact"
            existing["highlight_color"] = finding["highlight_color"]
            existing["source"] = "configured_phrase"
        else:
            violations.append(finding)
            by_key[key] = finding
    for item in violations:
        if isinstance(item, dict):
            item["highlight_color"] = highlight_color(item)
    analysis["violations"] = violations


def _known_segments(segments: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(segment.get("id")): segment for segment in segments if isinstance(segment, dict)}


def _quote_found(segment: dict[str, Any] | None, quote: str) -> bool:
    return bool(segment and quote and _normalise(quote) in _normalise(str(segment.get("text") or "")))


def normalize_analysis(
    analysis: dict[str, Any],
    *,
    segments: list[dict[str, Any]],
    forbidden: list[dict[str, Any]] | None = None,
    qc_guideline: str = "",
    quality_weights: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Validate model output and add deterministic, auditable guardrails."""
    by_id = _known_segments(segments)
    result = dict(analysis) if isinstance(analysis, dict) else {}
    result.setdefault("summary", "")
    result["summary"] = str(result.get("summary") or "")[:5000]

    try:
        score = int(result.get("quality_score", 0))
    except (TypeError, ValueError):
        score = 0
    result["quality_score"] = max(0, min(100, score))
    result["quality_category"] = "İYİ" if score >= 80 else "ORTA" if score >= 60 else "KÖTÜ"

    if result.get("sales_outcome") not in {"successful", "failed", "uncertain"}:
        result["sales_outcome"] = "uncertain"
    if result.get("qc_decision") not in {"approved", "rejected", "uncertain"}:
        result["qc_decision"] = "uncertain"
    if result.get("customer_consent") not in {"explicit", "refused", "unclear"}:
        result["customer_consent"] = "unclear"
    for key in ("sales_reason", "qc_decision_reason", "consent_evidence"):
        result[key] = str(result.get(key) or "")[:2000]

    weights = quality_weights or {}
    criteria = result.get("criteria") if isinstance(result.get("criteria"), dict) else {}
    cleaned_criteria: dict[str, int] = {}
    for key, default in (weights or {}).items():
        try:
            cleaned_criteria[str(key)] = max(0, min(100, int(criteria.get(key, 0))))
        except (TypeError, ValueError):
            cleaned_criteria[str(key)] = 0
    result["criteria"] = cleaned_criteria

    evidence = []
    for item in result.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        segment = by_id.get(str(item.get("segment_id") or ""))
        quote = str(item.get("phrase") or item.get("quote") or "").strip()
        if not _quote_found(segment, quote):
            continue
        evidence.append({
            "segment_id": str(item["segment_id"]),
            "quote": quote,
            "explanation": str(item.get("explanation") or "")[:1000],
            "speaker": segment.get("speaker", ""),
            "timestamp": segment.get("start", 0),
        })
    result["evidence"] = evidence

    violations: list[dict[str, Any]] = []
    seen_violations: dict[tuple[str, str], dict[str, Any]] = {}
    for item in result.get("violations") or []:
        if not isinstance(item, dict):
            continue
        segment = by_id.get(str(item.get("segment_id") or ""))
        phrase = str(item.get("phrase") or "").strip()
        if not _quote_found(segment, phrase):
            continue
        key = (str(item["segment_id"]), _normalise(phrase))
        if key in seen_violations:
            continue
        violation = {
            "segment_id": str(item["segment_id"]),
            "phrase": phrase,
            "speaker": segment.get("speaker", ""),
            "timestamp": segment.get("start", 0),
            "category": str(item.get("category") or "General")[:120],
            "severity": item.get("severity") if item.get("severity") in {"low", "medium", "high"} else "medium",
            "match_type": item.get("match_type") if item.get("match_type") in {"exact", "similar", "contextual"} else "similar",
            "explanation": str(item.get("explanation") or "")[:1000],
            "source": "openai_contextual",
        }
        violation["highlight_color"] = highlight_color(violation)
        seen_violations[key] = violation
        violations.append(violation)

    # Deterministic exact phrase detection prevents an LLM from missing a configured phrase.
    for phrase_item in forbidden or []:
        if not isinstance(phrase_item, dict):
            continue
        phrase = str(phrase_item.get("phrase") or "").strip()
        if not phrase:
            continue
        for segment in segments:
            if not _quote_found(segment, phrase):
                continue
            key = (str(segment.get("id")), _normalise(phrase))
            existing = seen_violations.get(key)
            if existing:
                # The configured list is authoritative when an AI calls the
                # same literal hit a similar candidate.
                existing["match_type"] = "exact"
                existing["category"] = str(phrase_item.get("category") or existing.get("category") or "General")[:120]
                existing["highlight_color"] = highlight_color(existing)
                existing["source"] = "configured_phrase"
                continue
            violation = {
                "segment_id": str(segment.get("id")),
                "phrase": phrase,
                "speaker": segment.get("speaker", ""),
                "timestamp": segment.get("start", 0),
                "category": str(phrase_item.get("category") or "General"),
                "severity": str(phrase_item.get("severity") or "medium"),
                "match_type": "exact",
                "explanation": f"Tanımlı yasaklı ifade birebir tespit edildi: {phrase}",
                "source": "configured_phrase",
            }
            violation["highlight_color"] = highlight_color(violation)
            seen_violations[key] = violation
            violations.append(violation)
    result["violations"] = violations

    checks = result.get("qc_checks") if isinstance(result.get("qc_checks"), dict) else {}
    qc_checks = {
        name: checks.get(name) if checks.get(name) in {"pass", "fail", "unknown"} else "unknown"
        for name in QC_CHECKS
    }
    guideline_normalised = _normalise(qc_guideline)
    agent_text = " ".join(
        str(segment.get("text") or "") for segment in segments
        if str(segment.get("speaker") or "").casefold() in {"agent", "a", "satıcı"}
    )
    if not guideline_normalised or not _normalise(agent_text):
        qc_checks["qc_script_exact"] = "unknown"
    elif guideline_normalised in _normalise(agent_text):
        qc_checks["qc_script_exact"] = "pass"
    elif qc_checks["qc_script_exact"] != "fail":
        qc_checks["qc_script_exact"] = "unknown"
    qc_checks["customer_data_match"] = "unknown"
    qc_checks["contract_customer_match"] = "unknown"
    result["qc_checks"] = qc_checks

    qc_evidence = []
    for item in result.get("qc_check_evidence") or []:
        if not isinstance(item, dict) or item.get("check") not in QC_CHECKS:
            continue
        segment = by_id.get(str(item.get("segment_id") or ""))
        phrase = str(item.get("phrase") or "").strip()
        if not _quote_found(segment, phrase):
            continue
        qc_evidence.append({
            "check": item["check"],
            "segment_id": str(item["segment_id"]),
            "phrase": phrase,
            "speaker": segment.get("speaker", ""),
            "timestamp": segment.get("start", 0),
        })
    result["qc_check_evidence"] = qc_evidence
    evidenced = {item["check"] for item in qc_evidence}
    for name in QC_CHECKS:
        if qc_checks[name] == "fail" and name not in evidenced:
            qc_checks[name] = "unknown"

    blockers = [item["phrase"] for item in violations if item.get("severity") == "high"]
    blockers.extend(name for name in QC_CHECKS if qc_checks[name] == "fail")
    result["qc_blockers"] = list(dict.fromkeys(blockers))[:50]
    result["qc_external_pending"] = any(
        qc_checks[name] == "unknown" for name in ("customer_data_match", "contract_customer_match")
    )
    result["review_required"] = bool(
        result.get("review_required") or result["qc_decision"] == "uncertain" or blockers
    )
    result["human_review_required"] = bool(result["review_required"])
    for key in ("quality_reasons", "storno_reasons"):
        values = result.get(key) or []
        result[key] = [str(value)[:500] for value in values if str(value).strip()][:50]
    result["objections"] = [
        item for item in (result.get("objections") or []) if isinstance(item, dict)
    ][:50]
    result["missing_contract_info"] = [
        item for item in (result.get("missing_contract_info") or []) if isinstance(item, dict)
    ][:50]
    performance = result.get("agent_performance") if isinstance(result.get("agent_performance"), dict) else {}
    result["agent_performance"] = {
        "communication": _score(performance.get("communication")),
        "product_knowledge": _score(performance.get("product_knowledge")),
        "objection_handling": _score(performance.get("objection_handling")),
        "closing": _score(performance.get("closing")),
        "notes": str(performance.get("notes") or "")[:1200],
    }
    result["forbidden_analysis"] = [
        item for item in (result.get("forbidden_analysis") or []) if isinstance(item, dict)
    ][:100]
    return result


def _score(value: Any) -> int:
    try:
        return max(0, min(100, int(value)))
    except (TypeError, ValueError):
        return 0


def propagate_translation_highlights(analysis: dict[str, Any]) -> None:
    """Copy violation metadata onto translated highlights, as the UI expects."""
    segments = analysis.get("transcript")
    if not isinstance(segments, list):
        return
    violations = {
        (str(item.get("segment_id") or ""), _normalise(str(item.get("phrase") or ""))): item
        for item in (analysis.get("violations") or [])
        if isinstance(item, dict)
    }
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        highlights = segment.get("translation_highlights")
        if not isinstance(highlights, list):
            continue
        for highlight in highlights:
            if not isinstance(highlight, dict):
                continue
            source = violations.get((str(segment.get("id") or ""), _normalise(str(highlight.get("source_phrase") or ""))))
            if not source:
                continue
            for key in ("match_type", "category", "explanation", "highlight_color"):
                if source.get(key):
                    highlight[key] = source[key]
