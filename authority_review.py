"""Optional Perplexity review for public-authority signals in call transcripts.

Only short, matching transcript segments are sent, after common contact and
financial identifiers are redacted. This review never changes QC decisions or
transcript highlight colors.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from app.config import get_env

from .http import request_json

DEFAULT_MODEL = "perplexity/sonar"
ENDPOINT = "https://api.perplexity.ai/v1/agent"

_AUTHORITY = re.compile(
    r"\b(?:polizei(?:beamter|beamtin|behörde)?|staatsanwaltschaft|staatsanwalt|"
    r"gericht|richter|anwalt|rechtsanwalt|verbraucherschutz|verbraucherzentrale|"
    r"datenschutzbehörde|datenschutzbeauftragter|behörde|bürgeramt|bürgermeister|"
    r"rathaus|finanzamt|jobcenter|arbeitsagentur|sozialamt|gesundheitsamt|"
    r"ordnungsamt|zollamt|zoll|ministerium|minister|regierung|parlament|"
    r"beamter|beamtin|staatsbediensteter|"
    r"gesetzlicher\s+betreuer|betreuungsgericht|rentenversicherung|pflegekasse|"
    r"polisi|savcılık|mahkeme|hakim|avukat|tüketici\s+hakları|tüketici\s+merkezi|"
    r"veri\s+koruma\s+kurumu|belediye|bakanlık|bakan|devlet\s+kurumu|kamu\s+kurumu|"
    r"kamu\s+görevlisi|memur|"
    r"vergi\s+dairesi|iş\s+kurumu|sosyal\s+yardım|gümrük|kolluk\s+kuvveti)\b",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[\s-]?[A-Z0-9]){11,30}\b", re.I)
_LONG_DIGITS = re.compile(r"(?<!\w)(?:\+?\d[\d\s()./-]{7,}\d)(?!\w)")
_NAME_INTRO = re.compile(
    r"\b(mein\s+name\s+ist|ich\s+heiße|ich\s+heisse|my\s+name\s+is|"
    r"adım|ismim)\s+[A-ZÄÖÜ][\wÄÖÜäöüß-]*(?:\s+[A-ZÄÖÜ][\wÄÖÜäöüß-]*){0,2}",
    re.I,
)


def _redact(text: str) -> str:
    text = _EMAIL.sub("[e-posta gizlendi]", text)
    text = _IBAN.sub("[banka bilgisi gizlendi]", text)
    text = _LONG_DIGITS.sub("[telefon/numara gizlendi]", text)
    text = _NAME_INTRO.sub(r"\1 [isim gizlendi]", text)
    return text[:420]


def matching_segments(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    matches = []
    seen: set[str] = set()
    for segment in segments:
        text = str(segment.get("text") or "").strip()
        if not text or not _AUTHORITY.search(text):
            continue
        segment_id = str(segment.get("id") or "")
        if segment_id and segment_id in seen:
            continue
        if segment_id:
            seen.add(segment_id)
        matches.append({
            "segment_id": segment_id,
            "timestamp": segment.get("start"),
            "speaker": str(segment.get("speaker") or "")[:32],
            "text": _redact(text),
        })
        if len(matches) >= 8:
            break
    return matches


def review_public_authority(segments: list[dict[str, Any]]) -> dict[str, Any]:
    matches = matching_segments(segments)
    if not matches:
        return {"provider": "Perplexity", "status": "not_applicable", "matches": []}
    key = get_env("VY_PERPLEXITY_API_KEY", "").strip()
    if not key:
        return {
            "provider": "Perplexity", "status": "waiting_for_key", "matches": matches,
            "reason": "Eşleşen ifade var; Perplexity API anahtarı eklenince incelenecek.",
        }

    model = get_env("VY_PERPLEXITY_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    prompt = (
        "İşin: verilen Almanca/Türkçe çağrı parçalarında kamu kurumu, devlet görevlisi, "
        "polis, mahkeme, avukat veya yasal makamın gerçekten devreye sokulduğuna dair "
        "açık bir ifade bulunup bulunmadığını ikinci göz olarak incele. Sadece kelime "
        "geçmesini yeterli sayma; bağlamı değerlendir. Transkriptte olmayan hiçbir olgu "
        "ekleme. Hukuki tavsiye verme ve QC/satış kararı verme. Kısa Türkçe yanıt ver: "
        "her segment için id, sınıf (açık_sinyal / yalnızca_bahis / belirsiz), kısa gerekçe. "
        "İnternet aramasını gerekiyorsa yalnızca genel kurum/terim bilgisi için kullan; "
        "transkript cümlelerini, kişi adlarını veya kişisel verileri arama sorgusuna koyma. "
        "Cevabı en fazla 180 kelimeyle sınırla.\n\nParçalar:\n"
        + json.dumps(matches, ensure_ascii=False)
    )
    body = json.dumps({
        "model": model,
        "input": prompt,
        "tools": [{"type": "web_search"}],
        "instructions": "Use web_search only for general public/legal terminology, never search quoted transcript text or names.",
        "max_output_tokens": 500,
        "store": False,
    }, ensure_ascii=False).encode("utf-8")
    try:
        response = request_json(
            ENDPOINT, method="POST",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            body=body, timeout=35, retries=0, secret_values=(key,),
        )
        text_parts: list[str] = []
        citations: list[dict[str, str]] = []
        for item in response.get("output", []) if isinstance(response.get("output"), list) else []:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "message":
                for block in item.get("content", []):
                    if isinstance(block, dict) and block.get("type") == "output_text":
                        text_parts.append(str(block.get("text") or ""))
            for result in item.get("results", []) if isinstance(item.get("results"), list) else []:
                if isinstance(result, dict) and result.get("url", "").startswith(("https://", "http://")):
                    citations.append({"title": str(result.get("title") or "Kaynak")[:180], "url": result["url"][:1000]})
        summary = "\n".join(text_parts).strip()
        if not summary:
            raise ValueError("Perplexity yanıtında inceleme metni bulunamadı.")
        unique_citations = []
        seen_urls = set()
        for citation in citations:
            if citation["url"] not in seen_urls:
                seen_urls.add(citation["url"])
                unique_citations.append(citation)
        return {
            "provider": "Perplexity", "model": str(response.get("model") or model),
            "status": "completed", "matches": matches, "summary": summary[:3500],
            "citations": unique_citations[:5],
        }
    except Exception as exc:
        return {
            "provider": "Perplexity", "model": model, "status": "error",
            "matches": matches, "reason": str(exc)[:500],
        }


def configured() -> bool:
    return bool(get_env("VY_PERPLEXITY_API_KEY", "").strip())


def configured_model() -> str:
    return get_env("VY_PERPLEXITY_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
