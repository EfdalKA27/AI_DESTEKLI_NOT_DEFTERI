"""Unit tests for Local and Hybrid AI engine (ai_engine.py)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai_engine import AIProviderError, HybridAIEngine, LocalAIEngine, turkish_lower


class TestAIEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.local = LocalAIEngine()
        self.hybrid = HybridAIEngine()

    def test_turkish_lower_handles_dotted_and_dotless_i(self) -> None:
        self.assertEqual(turkish_lower("İSTANBUL VE IĞDIR"), "istanbul ve ığdır")

    def test_local_summarize_and_tasks_extraction(self) -> None:
        text = (
            "Bugünkü toplantıda mobil uygulamanın arama hızı üzerine konuştuk. "
            "Önemli karar: Yeni indeksleme modülü gelecek hafta devreye alınacak. "
            "Ahmet performans testlerini Cuma gününe kadar tamamlamalı. "
            "Ayşe tasarım dokümanını güncellemeli ve ekiple paylaşmalı. "
            "- [ ] Sunucu loglarını kontrol et"
        )
        sum_res = self.local.run("summarize", "Mobil Arama Toplantısı", text)
        self.assertIn("### Özet", sum_res["result"])
        self.assertTrue(sum_res["summary_text"])

        task_res = self.local.run("tasks", "Mobil Arama Toplantısı", text)
        self.assertGreaterEqual(len(task_res["extracted_tasks"]), 3)
        joined = " ".join(task_res["extracted_tasks"]).lower()
        self.assertIn("sunucu loglarını kontrol et", joined)

    def test_local_improve_bulletize_expand_and_tags(self) -> None:
        raw = "ilk olarak api tasarlanacak.sonra veritabanı şeması kurulacak."
        improved = self.local.run("improve", "", raw)["result"]
        self.assertIn(". ", improved)
        self.assertTrue(improved.startswith("İlk"))

        bullets = self.local.run("bulletize", "", raw)["result"]
        self.assertEqual(len([l for l in bullets.splitlines() if l.startswith("- ")]), 2)

        expanded = self.local.run("expand", "API Planı", "- Kimlik doğrulama\n- Önbellekleme")["result"]
        self.assertIn("## Genel Bakış ve Amaç", expanded)
        self.assertIn("## Sonraki Adımlar", expanded)

        tags_out = self.local.run("tags", "", "Python SQLite backend toplantı kararları ve ürün roadmap")
        self.assertTrue(len(tags_out["suggested_tags"]) >= 2)
        self.assertTrue(tags_out["suggested_title"])

    def test_local_ask_across_multiple_notes_returns_citations(self) -> None:
        notes = [
            {"id": "n1", "title": "Alışveriş", "content": "Elma, süt ve kahve alınacak."},
            {
                "id": "n2",
                "title": "Q2 Yol Haritası",
                "content": "Beta davetiyeleri Salı günü gönderilecek ve indeksleme hızı iyileştirilecek.",
            },
        ]
        res = self.local.run(
            "ask",
            "",
            "",
            custom_prompt="Beta davetiyeleri ne zaman gönderilecek?",
            all_notes=notes,
        )
        self.assertIn("Salı", res["result"])
        self.assertEqual(res["citations"][0]["id"], "n2")

    def test_hybrid_fallback_to_local_when_external_fails(self) -> None:
        settings = {
            "ai_provider": "gemini",
            "gemini_api_key": "",
            "fallback_to_local": "true",
        }
        out = self.hybrid.run_action(
            settings=settings,
            action="summarize",
            title="Test",
            content="Birinci cümle oldukça önemlidir. İkinci cümle hedefleri açıklar. Üçüncü cümle sonucu özetler.",
        )
        self.assertEqual(out["provider_used"], "local")
        self.assertTrue(out["fallback_used"])
        self.assertIn("Yerel AI", out["notice"])

    def test_hybrid_uses_external_provider_when_mocked_ok(self) -> None:
        settings = {
            "ai_provider": "openai",
            "openai_api_key": "sk-test",
            "openai_model": "gpt-4o-mini",
            "openai_base_url": "https://api.openai.com/v1",
            "fallback_to_local": "true",
        }
        with patch.dict(
            "ai_engine.PROVIDER_DISPATCH",
            {"openai": lambda _s, _sys, _usr: "- [ ] Raporu hazırla\n- [ ] Ekibe gönder"},
        ):
            out = self.hybrid.run_action(settings=settings, action="tasks", content="Rapor hazırlanacak")
            self.assertEqual(out["provider_used"], "openai")
            self.assertFalse(out["fallback_used"])
            self.assertEqual(out["extracted_tasks"], ["Raporu hazırla", "Ekibe gönder"])

    def test_test_connection_reports_error_on_missing_key(self) -> None:
        res = self.hybrid.test_connection({"ai_provider": "gemini", "gemini_api_key": ""})
        self.assertFalse(res["ok"])
        self.assertIn("anahtarı", res["message"])

        with self.assertRaises(AIProviderError):
            self.hybrid.run_action(
                settings={"ai_provider": "gemini", "gemini_api_key": "", "fallback_to_local": "false"},
                action="summarize",
                content="Test metni.",
            )


if __name__ == "__main__":
    unittest.main()
