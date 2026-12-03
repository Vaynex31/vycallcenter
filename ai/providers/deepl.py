"""DeepL translation adapter (translation only, as required)."""

from __future__ import annotations

import json
from typing import Any, Sequence

from ..config import language_code
from ..http import ProviderError, request_json
from .base import AIProvider, ProviderResult

DEFAULT_ENDPOINT_PRO = "https://api.deepl.com"
DEFAULT_ENDPOINT_FREE = "https://api-free.deepl.com"


class DeepLProvider(AIProvider):
    name = "deepl"
    label = "DeepL"
    operations = ("translation",)

    @property
    def endpoint(self) -> str:
        if self.config.endpoint:
            return self.config.endpoint.rstrip("/")
        return DEFAULT_ENDPOINT_FREE if self.config.api_key.endswith(":fx") else DEFAULT_ENDPOINT_PRO

    def _translation(
        self,
        texts: Sequence[str],
        *,
        source_lang: str = "de",
        target_lang: str = "tr",
        contexts: Sequence[str] | None = None,
        xml_tags: bool = False,
    ) -> ProviderResult:
        key = self.api_key()
        values = [str(text) for text in texts]
        if not values or any(not value.strip() for value in values):
            raise ProviderError("DeepL için boş metin gönderilemez.")
        body: dict[str, Any] = {
            "text": values,
            "source_lang": language_code("deepl", source_lang),
            "target_lang": language_code("deepl", target_lang),
            "model_type": "quality_optimized",
            "preserve_formatting": True,
            "split_sentences": "nonewlines",
            "show_billed_characters": True,
        }
        if contexts:
            body["context"] = "\n".join(str(item) for item in contexts if str(item).strip())[:10000]
        if xml_tags:
            body["tag_handling"] = "xml"
            body["tag_handling_version"] = "v2"
            body["outline_detection"] = False
        glossary = str(self.config.options.get("glossary_id") or "").strip()
        if glossary:
            body["glossary_id"] = glossary
        target = language_code("deepl", target_lang)
        if target == "DE":
            formality = str(self.config.options.get("formality_de") or "prefer_more")
            if formality in {"default", "more", "less", "prefer_more", "prefer_less"}:
                body["formality"] = formality
        # DeepL does not support formality for Turkish targets; do not send it.
        data = request_json(
            self.endpoint + "/v2/translate",
            method="POST",
            headers={"Authorization": "DeepL-Auth-Key " + key, "Content-Type": "application/json"},
            body=json.dumps(body).encode("utf-8"),
            timeout=120,
            secret_values=(key,),
        )
        translations = data.get("translations")
        if not isinstance(translations, list) or len(translations) != len(values):
            raise ProviderError("DeepL beklenen sayıda çeviri döndürmedi.")
        rendered = [str(item.get("text") or "") for item in translations if isinstance(item, dict)]
        if len(rendered) != len(values) or any(not item.strip() for item in rendered):
            raise ProviderError("DeepL çevirisi boş veya eksik.")
        billed = sum(
            float(item.get("billed_characters") or len(str(item.get("text") or "")))
            for item in translations if isinstance(item, dict)
        )
        return ProviderResult(
            data={"translations": rendered},
            usage={"billed_characters": billed, "characters": sum(len(value) for value in values)},
            model="quality_optimized",
            metadata={"source_lang": body["source_lang"], "target_lang": body["target_lang"]},
        )

    def test_connection(self) -> ProviderResult:
        result = self._translation(
            ["Guten Tag, wir bestätigen Ihre Bestellung."],
            source_lang="de",
            target_lang="tr",
        )
        return ProviderResult(
            data={"status": "connected", "sample_translation": result.data["translations"][0]},
            usage=result.usage,
            model=result.model,
            metadata=result.metadata,
        )
