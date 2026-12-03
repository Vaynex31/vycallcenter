"""Offline tests for the modular V3 multi-AI package.

All provider HTTP calls are mocked; no real API keys or network are used.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from ai import cost_tracking, store, transcription
from ai.config import DEFAULT_MODELS, language_code, model_for
from ai.cost_tracking import calculate_cost
from ai.http import ProviderError
from ai.providers import ProviderConfig, ProviderResult, get_provider, provider_config
from ai.quality_control import normalize_analysis
from ai.router import process_audio, process_stored, test_provider
from ai.secrets import decrypt_secret, encrypt_secret, mask_secret


class ConfigTest(unittest.TestCase):
    def test_model_defaults_are_central(self):
        self.assertEqual(DEFAULT_MODELS["openai"]["analysis"], "gpt-6.2-sol")
        self.assertEqual(DEFAULT_MODELS["elevenlabs"]["stt"], "scribe_v3")
        self.assertEqual(DEFAULT_MODELS["assemblyai"]["stt"], "assemblyai-stt-3-7")

    def test_language_codes(self):
        self.assertEqual(language_code("assemblyai", "de"), "de")
        self.assertEqual(language_code("elevenlabs", "de"), "deu")
        self.assertEqual(language_code("deepl", "tr"), "TR")

    def test_model_override_precedence(self):
        self.assertEqual(model_for("openai", "analysis", "custom-model"), "custom-model")
        with patch.dict(os.environ, {"VY_OPENAI_ANALYSIS_MODEL": "env-model"}):
            self.assertEqual(model_for("openai", "analysis"), "env-model")

    def test_openai_review_uses_analysis_model(self):
        self.assertEqual(DEFAULT_MODELS["openai"]["review"], "gpt-6.2-sol")
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(model_for("openai", "review"), "gpt-6.2-sol")
        with patch.dict(os.environ, {"VY_OPENAI_ANALYSIS_MODEL": "env-model"}):
            self.assertEqual(model_for("openai", "review"), "env-model")


class SecretsTest(unittest.TestCase):
    def test_encrypt_decrypt_roundtrip(self):
        with patch.dict(os.environ, {"VY_SESSION_SECRET": "x" * 48}):
            blob = encrypt_secret("super-secret-key-12345")
            self.assertEqual(decrypt_secret(blob), "super-secret-key-12345")
            hint = mask_secret("super-secret-key-12345")
            self.assertNotIn("super-secret-key-12345", hint)
            self.assertIn("••••", hint)

    def test_requires_session_secret(self):
        with patch.dict(os.environ, {"VY_SESSION_SECRET": "short"}):
            with self.assertRaises(RuntimeError):
                encrypt_secret("abc")


class CostTrackingTest(unittest.TestCase):
    def test_openai_cost_calculation(self):
        cost, units, unit, estimate = calculate_cost("openai", {
            "input_tokens": 1_000_000,
            "cached_input_tokens": 0,
            "output_tokens": 1_000_000,
        })
        self.assertAlmostEqual(cost, 12.0, places=4)
        self.assertEqual(unit, "tokens")
        self.assertTrue(estimate)

    def test_deepl_cost_calculation(self):
        cost, units, unit, _ = calculate_cost("deepl", {"billed_characters": 1000})
        self.assertAlmostEqual(cost, 0.022, places=4)
        self.assertEqual(unit, "characters")

    def test_assemblyai_cost_calculation(self):
        cost, units, unit, _ = calculate_cost("assemblyai", {"audio_duration_seconds": 120})
        self.assertAlmostEqual(cost, 0.013, places=4)
        self.assertEqual(unit, "seconds")


class ProviderConfigTest(unittest.TestCase):
    def test_unknown_provider_raises(self):
        with self.assertRaises(ProviderError):
            provider_config("unknown")

    def test_provider_config_from_env(self):
        with patch.dict(os.environ, {"VY_DEEPL_API_KEY": "env-deepl-key"}):
            config = provider_config("deepl", "translation")
            self.assertEqual(config.api_key, "env-deepl-key")
            self.assertEqual(config.key_source, "env")
            self.assertTrue(config.active)


class TranscriptionTest(unittest.TestCase):
    def test_assemblyai_utterances(self):
        raw = {
            "utterances": [
                {"speaker": "A", "text": "Guten Tag.", "start": 1000, "end": 2500},
                {"speaker": "B", "text": "Ja, ich stimme zu.", "start": 2600, "end": 4000},
            ],
        }
        segments = transcription.segments_from_assemblyai(raw)
        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0]["id"], "1")
        self.assertEqual(segments[0]["start"], 1.0)
        self.assertEqual(segments[0]["speaker"], "A")
        self.assertEqual(segments[1]["text"], "Ja, ich stimme zu.")

    def test_elevenlabs_words(self):
        raw = {
            "text": "Guten Tag.",
            "words": [
                {"text": "Guten", "start": 0.0, "end": 0.4, "speaker_id": "speaker_0", "type": "word", "logprob": -0.1},
                {"text": "Tag.", "start": 0.5, "end": 0.9, "speaker_id": "speaker_0", "type": "word", "logprob": -0.2},
            ],
        }
        segments = transcription.segments_from_elevenlabs(raw)
        self.assertEqual(len(segments), 1)
        self.assertIn("Guten", segments[0]["text"])
        self.assertIn("Tag.", segments[0]["text"])

    def test_comparison_flags_differences_and_uncertainty(self):
        primary = [{"id": "1", "text": "IBAN DE89370400440532013000", "confidence": 0.4, "unclear": True}]
        alternative = [{"id": "1", "text": "IBAN DE89370400440532013001", "confidence": 0.9, "unclear": False}]
        result = transcription.compare_transcripts(
            primary, alternative, primary_provider="assemblyai", alternative_provider="elevenlabs"
        )
        self.assertTrue(result["differences"])
        self.assertTrue(result["uncertainty_flags"])
        self.assertTrue(result["review_required"])
        self.assertIn("kein Anbieter automatisch als korrekt", result["decision"])


class QualityControlTest(unittest.TestCase):
    def test_normalize_analysis_validates_quotes(self):
        segments = [
            {"id": "1", "speaker": "A", "text": "Das ist garantiert kostenlos.", "start": 0},
            {"id": "2", "speaker": "B", "text": "Ja, ich nehme das Angebot.", "start": 2},
        ]
        analysis = {
            "summary": "Test",
            "quality_score": 150,
            "sales_outcome": "successful",
            "qc_decision": "approved",
            "violations": [
                {"segment_id": "1", "phrase": "garantiert kostenlos", "severity": "high", "category": "sales"},
                {"segment_id": "2", "phrase": "Fake quote", "severity": "low", "category": "sales"},
            ],
            "evidence": [{"segment_id": "1", "quote": "garantiert kostenlos", "explanation": "Beleg"}],
            "qc_checks": {"qc_script_exact": "pass"},
            "criteria": {},
        }
        result = normalize_analysis(
            analysis, segments=segments, forbidden=[], qc_guideline="", quality_weights={}
        )
        self.assertEqual(result["quality_score"], 100)
        self.assertEqual(len(result["violations"]), 1)
        self.assertEqual(result["violations"][0]["segment_id"], "1")
        self.assertEqual(result["qc_checks"]["qc_script_exact"], "unknown")
        self.assertTrue(result["review_required"])  # high severity blocker


class RouterTest(unittest.TestCase):
    def setUp(self):
        store.init_ai_tables()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.audio = Path(self.temp_dir.name) / "test.wav"
        with wave.open(str(self.audio), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(b"\x00\x00" * 1600)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _routing(self, **overrides):
        policy = {
            "stt": {"primary_provider": "assemblyai", "alternative_provider": "",
                    "use_alternative": 0, "compare_enabled": 0, "fallback_on_error": 0},
            "translation": {"primary_provider": "deepl", "alternative_provider": "",
                            "use_alternative": 0, "compare_enabled": 0, "fallback_on_error": 0},
            "analysis": {"primary_provider": "openai", "alternative_provider": "",
                         "use_alternative": 0, "compare_enabled": 0, "fallback_on_error": 0},
        }
        policy.update(overrides)
        return policy

    def test_process_audio_success_path(self):
        stt_raw = {
            "utterances": [{"speaker": "A", "text": "Guten Tag.", "start": 0, "end": 1000}],
            "audio_duration": 1.0,
        }
        analysis_data = {
            "summary": "Özet", "quality_score": 85, "sales_outcome": "successful",
            "qc_decision": "approved", "criteria": {}, "evidence": [], "violations": [],
            "qc_checks": {}, "qc_check_evidence": [], "customer_consent": "explicit",
            "consent_evidence": "Ja", "review_required": False,
        }
        with patch("ai.router.store.get_routing", side_effect=lambda op: self._routing()[op]), \
             patch("ai.router.get_provider") as get_provider_mock, \
             patch("ai.analysis.get_provider") as analysis_get_provider_mock, \
             patch("ai.analysis.translate_segments", return_value={}), \
             patch("ai.router.cost_tracking.enforce_limits"), \
             patch("ai.router.cost_tracking.record_operation"), \
             patch("ai.router.cost_tracking.log_dispatch"), \
             patch("ai.router.mark_operation_result"):
            stt_provider = get_provider_mock.return_value
            stt_provider.name = "assemblyai"
            stt_provider.label = "AssemblyAI"
            stt_provider.config = ProviderConfig(name="assemblyai", model="assemblyai-stt-3-7")
            stt_provider.execute.return_value = ProviderResult(
                data=stt_raw, usage={"audio_duration_seconds": 1.0}, model="assemblyai-stt-3-7"
            )
            analysis_get_provider_mock.return_value.name = "openai"
            analysis_get_provider_mock.return_value.config = ProviderConfig(name="openai", model="gpt-6.2-sol")
            analysis_get_provider_mock.return_value.supports.return_value = True
            analysis_get_provider_mock.return_value.execute.return_value = ProviderResult(
                data=analysis_data, usage={"input_tokens": 100, "output_tokens": 50}, model="gpt-6.2-sol"
            )
            result = process_audio(
                self.audio, forbidden=[], agent_name="Test", qc_guideline="",
                quality_weights={}, call_id="test-call", language="de"
            )
        self.assertEqual(result["provider"], "assemblyai")
        self.assertEqual(result["analysis_provider"], "OpenAI")
        self.assertEqual(result["qc_decision"], "approved")
        self.assertEqual(len(result["transcript"]), 1)

    def test_fallback_when_primary_stt_fails(self):
        routing = self._routing(stt={
            "primary_provider": "assemblyai", "alternative_provider": "elevenlabs",
            "use_alternative": 0, "compare_enabled": 0, "fallback_on_error": 1,
        })
        primary_result = ProviderResult(data={}, usage={})
        fallback_raw = {"text": "Guten Tag.", "words": [
            {"text": "Guten", "start": 0.0, "end": 0.4, "speaker_id": "s0", "type": "word"},
            {"text": "Tag.", "start": 0.5, "end": 0.9, "speaker_id": "s0", "type": "word"},
        ]}
        fallback_result = ProviderResult(data=fallback_raw, usage={"audio_duration_seconds": 1.0})
        with patch("ai.router.store.get_routing", side_effect=lambda op: routing[op]), \
             patch("ai.router.get_provider") as get_provider_mock, \
             patch("ai.router.cost_tracking.enforce_limits"), \
             patch("ai.router.cost_tracking.record_operation"), \
             patch("ai.router.cost_tracking.log_dispatch"), \
             patch("ai.router.cost_tracking.save_comparison"), \
             patch("ai.router.mark_operation_result"):
            def side_effect(name, **kwargs):
                provider = get_provider_mock.return_value
                provider.name = name
                provider.label = name
                provider.config = ProviderConfig(name=name, model="m")
                if name == "assemblyai":
                    provider.execute.side_effect = ProviderError("primary down")
                else:
                    provider.execute.side_effect = None
                    provider.execute.return_value = fallback_result
                return provider
            get_provider_mock.side_effect = side_effect
            # Use process_audio but patch run_analysis to avoid full pipeline
            with patch("ai.router.run_analysis", side_effect=lambda segs, **kw: {
                **(kw.get("transcript_info") or {}),
                "provider": "elevenlabs", "transcript": segs, "review_required": True,
            }):
                result = process_audio(
                    self.audio, forbidden=[], call_id="fallback-test", language="de"
                )
        self.assertEqual(result["provider"], "elevenlabs")
        self.assertEqual(result["provider_role"], "fallback_alternative")
        self.assertTrue(result["review_required"])
        self.assertIn("primary down", result.get("primary_error", ""))


if __name__ == "__main__":
    unittest.main()
