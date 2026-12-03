"""Offline tests for the provider adapter and analysis validation."""
import json
import os
import unittest
from unittest.mock import patch

from app import ai


class AIAdapterTest(unittest.TestCase):
    def test_requires_provider_key(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ai.ProviderError):
                ai.analyze_audio(__import__("pathlib").Path("unused.mp3"), [])

    def test_stored_transcript_can_be_reanalyzed_without_audio_upload(self):
        previous = {
            "transcript": [{"id": "1", "start": 1.25, "end": 2.4, "speaker": "A", "text": "Das Angebot gilt nur heute."}],
            "language": "de", "duration_seconds": 10, "provider": "AssemblyAI",
            "analysis_error": "Previous model was unavailable",
        }
        with patch.dict(os.environ, {"YS_ASSEMBLYAI_API_KEY": "test-key"}), \
             patch.object(ai, "_analyze", return_value={"quality_score": 80, "sales_outcome": "uncertain"}) as analyze, \
             patch.object(ai, "translate_transcript", return_value={"1": {"text_tr": "Teklif yalnızca bugün geçerlidir.", "highlights_tr": []}}), \
             patch.object(ai, "_transcribe", side_effect=AssertionError("Stored transcript should be reused")):
            result = ai.analyze_transcript(previous, [])
        self.assertEqual(result["transcript"], previous["transcript"])
        self.assertEqual(result["quality_score"], 80)
        self.assertEqual(result["transcript"][0]["translation_tr"], "Teklif yalnızca bugün geçerlidir.")
        self.assertEqual(result["translation_language"], "tr")
        self.assertNotIn("analysis_error", result)
        self.assertFalse(result["human_review_required"])
        analyze.assert_called_once()

    def test_diarized_transcript_and_contextual_analysis(self):
        completion = {
            "summary": "Agent ürünü tanıttı ve müşteri kabul etti.",
            "speaker_roles": {"A": "agent", "B": "customer"},
            "speaker_role_confidence": 0.91,
            "sales_outcome": "successful",
            "sales_reason": "Müşteri siparişi açıkça kabul etti.",
            "quality_score": 91,
            "quality_category": "İYİ",
            "criteria": {"customer_communication": 9, "speech_quality": 9, "sales_approach": 9,
                         "product_explanation": 9, "compliance": 9, "closing": 9},
            "quality_reasons": ["Ürün net anlatıldı."],
            "evidence": [{"segment_id": "1", "reason": "Açılış"}],
            "violations": [
                {"segment_id": "1", "phrase": "garantiert kostenlos", "speaker": "A", "category": "sales",
                 "severity": "high", "explanation": "Yanıltıcı vaat."},
                {"segment_id": "2", "phrase": "Fake quote", "speaker": "B", "category": "sales",
                 "severity": "low", "explanation": "Bu alıntı metinde yok."},
            ],
            "human_review_required": False,
        }
        raw = {"utterances": [
            {"speaker": "A", "text": "Das ist garantiert kostenlos.", "start": 1250, "end": 2400, "confidence": 0.99},
            {"speaker": "B", "text": "Ja, ich nehme das Angebot.", "start": 2400, "end": 3900, "confidence": 0.95},
        ], "language_code": "de", "audio_duration": 4, "speech_model_used": "test-model"}
        with patch.dict(os.environ, {"YS_ASSEMBLYAI_API_KEY": "test-key"}), \
             patch.object(ai, "_transcribe", return_value=raw), \
             patch.object(ai, "_request", return_value={"choices": [{"message": {"content": json.dumps(completion)}}]}):
            result = ai.analyze_audio(__import__("pathlib").Path("unused.mp3"), [{"phrase": "kostenlos", "category": "sales", "severity": "high"}])
        self.assertEqual(result["transcript"][0]["start"], 1.25)
        self.assertEqual(result["quality_category"], "İYİ")
        self.assertEqual(len(result["violations"]), 2)  # AI violation + deterministic LOTTO promise scan
        self.assertEqual(result["violations"][0]["timestamp"], 1.25)
        self.assertFalse(result["human_review_required"])

    def test_qc_yes_can_pass_audio_checks_without_external_connections(self):
        completion = {
            "speaker_roles": {"A": "agent", "B": "customer"},
            "sales_outcome": "successful", "quality_score": 90,
            "customer_consent": "explicit",
            "consent_evidence": {"segment_id": "2", "phrase": "Ja, ich bin einverstanden."},
            "qc_checks": {"qc_script_exact": "pass", "relevant_questions": "pass",
                          "sales_promise_compliance": "pass",
                          "customer_data_match": "pass", "contract_customer_match": "pass",
                          "professional_behavior": "pass"},
            "storno_reasons": [],
        }
        segments = [
            {"id": "1", "start": 0, "end": 1, "speaker": "A", "text": "Stimmen Sie dem Vertrag jetzt zu?"},
            {"id": "2", "start": 1, "end": 2, "speaker": "B", "text": "Ja, ich bin einverstanden."},
        ]
        with patch.dict(os.environ, {"YS_ASSEMBLYAI_API_KEY": "test-key"}), \
             patch.object(ai, "_request", return_value={"choices": [{"message": {"content": json.dumps(completion)}}]}):
            result = ai._analyze({}, segments, [], "Test Agent")
        self.assertEqual(result["customer_consent"], "explicit")
        self.assertEqual(result["qc_checks"]["qc_script_exact"], "unknown")
        self.assertEqual(result["qc_checks"]["customer_data_match"], "unknown")
        self.assertEqual(result["qc_decision"], "approved")
        self.assertEqual(len(result["qc_external_pending"]), 4)

    def test_qc_guide_pass_requires_exact_agent_text(self):
        completion = {
            "speaker_roles": {"A": "agent", "B": "customer"}, "sales_outcome": "successful", "quality_score": 90,
            "customer_consent": "explicit", "consent_evidence": {"segment_id": "2", "phrase": "Ja, ich stimme zu."},
            "qc_checks": {"qc_script_exact": "pass", "relevant_questions": "pass",
                          "sales_promise_compliance": "pass", "professional_behavior": "pass"},
        }
        segments = [
            {"id": "1", "start": 0, "end": 1, "speaker": "A", "text": "Bitte bestätigen Sie den Vertrag."},
            {"id": "2", "start": 1, "end": 2, "speaker": "B", "text": "Ja, ich stimme zu."},
        ]
        with patch.dict(os.environ, {"YS_ASSEMBLYAI_API_KEY": "test-key"}), \
             patch.object(ai, "_request", return_value={"choices": [{"message": {"content": json.dumps(completion)}}]}):
            result = ai._analyze({}, segments, [], "Test Agent", "Bitte bestätigen Sie den Vertrag.")
        self.assertEqual(result["qc_checks"]["qc_script_exact"], "pass")
        self.assertEqual(result["qc_checks"]["customer_data_match"], "unknown")
        self.assertEqual(result["qc_decision"], "approved")

    def test_storno_reason_requires_customer_quote_and_rejects_qc(self):
        completion = {
            "speaker_roles": {"A": "agent", "B": "customer"},
            "sales_outcome": "uncertain", "quality_score": 40,
            "customer_consent": "unclear",
            "storno_reasons": [{"segment_id": "2", "phrase": "Ich habe einen Anwalt", "reason": "Anwalt", "explanation": "Kunde will rechtlichen Rat."}],
            "qc_checks": {"professional_behavior": "pass"},
        }
        segments = [
            {"id": "1", "start": 0, "end": 1, "speaker": "A", "text": "Guten Tag."},
            {"id": "2", "start": 1, "end": 2, "speaker": "B", "text": "Ich habe einen Anwalt."},
        ]
        with patch.dict(os.environ, {"YS_ASSEMBLYAI_API_KEY": "test-key"}), \
             patch.object(ai, "_request", return_value={"choices": [{"message": {"content": json.dumps(completion)}}]}):
            result = ai._analyze({}, segments, [], "Test Agent")
        self.assertEqual(result["qc_decision"], "rejected")
        self.assertEqual(result["storno_reasons"][0]["phrase"], "Ich habe einen Anwalt")

    def test_qc_fail_without_quote_evidence_is_uncertain(self):
        completion = {"sales_outcome": "uncertain", "quality_score": 50,
                      "qc_checks": {"professional_behavior": "fail"}}
        segments = [{"id": "1", "start": 0, "end": 1, "speaker": "A", "text": "Guten Tag."}]
        with patch.dict(os.environ, {"YS_ASSEMBLYAI_API_KEY": "test-key"}), \
             patch.object(ai, "_request", return_value={"choices": [{"message": {"content": json.dumps(completion)}}]}):
            result = ai._analyze({}, segments, [], "Test Agent")
        self.assertEqual(result["qc_checks"]["professional_behavior"], "unknown")
        self.assertEqual(result["qc_decision"], "uncertain")

    def test_invalid_model_json_gets_one_repair_attempt(self):
        repaired = {"quality_score": 70, "sales_outcome": "uncertain"}
        replies = [
            {"choices": [{"message": {"content": "The result is not JSON"}}]},
            {"choices": [{"message": {"content": json.dumps(repaired)}}]},
            {"choices": [{"message": {"content": json.dumps({"customer_consent":"unclear","qc_checks":{},"storno_reasons":[],"qc_check_evidence":[]})}}]},
        ]
        segments = [{"id": "1", "start": 0, "end": 1, "speaker": "A", "text": "Guten Tag."}]
        with patch.dict(os.environ, {"YS_ASSEMBLYAI_API_KEY": "test-key"}), \
             patch.object(ai, "_request", side_effect=replies) as request:
            result = ai._analyze({}, segments, [], "Test Agent")
        self.assertEqual(result["quality_score"], 70)
        self.assertEqual(result["qc_decision"], "uncertain")
        self.assertEqual(request.call_count, 3)

    def test_weighted_quality_requires_every_criterion(self):
        completion = {"quality_score": 90, "sales_outcome": "uncertain", "criteria": {"compliance": 9}}
        segments = [{"id": "1", "start": 0, "end": 1, "speaker": "A", "text": "Guten Tag."}]
        with patch.dict(os.environ, {"YS_ASSEMBLYAI_API_KEY": "test-key"}), \
             patch.object(ai, "_request", return_value={"choices": [{"message": {"content": json.dumps(completion)}}]}):
            with self.assertRaises(ai.ProviderError):
                ai._analyze({}, segments, [], "Test Agent", quality_weights=ai.DEFAULT_QUALITY_WEIGHTS)

    def test_saved_completed_qc_is_reclassified_without_api_call(self):
        stored = {
            "transcript": [{"id": "1", "start": 0, "end": 1, "speaker": "B", "text": "Ja, ich bin einverstanden."}],
            "customer_consent": "explicit", "qc_decision": "uncertain",
            "qc_checks": {"relevant_questions": "pass", "professional_behavior": "unknown",
                          "qc_script_exact": "unknown", "customer_data_match": "unknown",
                          "contract_customer_match": "unknown"},
        }
        result = ai.refresh_saved_qc_decision(stored, False)
        self.assertEqual(result["qc_decision"], "approved")
        self.assertEqual(result["qc_checks"]["customer_data_match"], "unknown")
        self.assertTrue(result["qc_external_pending"])

    def test_translate_transcript_preserves_ids_and_translates_to_turkish(self):
        segments = [{"id": "3", "text": "Ja, ich bin einverstanden."}]
        translated = {"translations": [{"segment_id": "3", "text": "Evet, kabul ediyorum."}]}
        with patch.dict(os.environ, {"YS_ASSEMBLYAI_API_KEY": "test-key"}), \
             patch.object(ai, "_request", return_value={"choices": [{"message": {"content": json.dumps(translated)}}]}):
            result = ai.translate_transcript(segments)
        self.assertEqual(result["3"]["text_tr"], "Evet, kabul ediyorum.")
        self.assertEqual(result["3"]["highlights_tr"], [])


if __name__ == "__main__":
    unittest.main()

