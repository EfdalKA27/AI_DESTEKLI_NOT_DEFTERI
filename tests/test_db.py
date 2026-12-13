"""Unit tests for SQLite persistence layer (db.py)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db import NoteDatabase


class TestNoteDatabase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self.db = NoteDatabase(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_initial_seed_populated_once(self) -> None:
        notes = self.db.list_notes(view="all")
        self.assertGreaterEqual(len(notes), 3)
        folders = self.db.list_folders()
        self.assertGreaterEqual(len(folders), 2)

        # Deleting all notes and reopening DB should NOT re-seed
        for n in notes:
            self.db.delete_note(n["id"], permanent=True)
        reopened = NoteDatabase(self.db_path)
        self.assertEqual(len(reopened.list_notes(view="all")), 0)

    def test_note_crud_lifecycle_and_filtering(self) -> None:
        folder = self.db.create_folder("Araştırma", "#10b981")
        created = self.db.create_note(
            {
                "title": "Test Notu",
                "content": "Python ile yapay zeka geliştirme notları.",
                "folder_id": folder["id"],
                "tags": ["Python", "#yapay zeka", "python"],
                "action_items": ["Dokümanı oku", {"text": "Test yaz", "done": True}],
                "is_pinned": True,
            }
        )
        self.assertEqual(created["tags"], ["python", "yapay-zeka"])
        self.assertEqual(len(created["action_items"]), 2)
        self.assertTrue(created["is_pinned"])
        self.assertGreater(created["word_count"], 0)

        # Search and tag filter
        found = self.db.list_notes(query="yapay zeka", folder_id=folder["id"], tag="python")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["id"], created["id"])

        # Soft delete moves to trash and unpins
        self.assertTrue(self.db.delete_note(created["id"], permanent=False))
        trashed = self.db.list_notes(view="trash")
        self.assertEqual(len(trashed), 1)
        self.assertFalse(trashed[0]["is_pinned"])

        # Permanent delete removes completely
        self.assertTrue(self.db.delete_note(created["id"], permanent=True))
        self.assertIsNone(self.db.get_note(created["id"]))

    def test_settings_secret_masking_and_clearing(self) -> None:
        self.db.update_settings({"gemini_api_key": "AIzaSecretTestKey9876", "ai_provider": "gemini"})
        safe = self.db.get_settings(include_secrets=False)
        self.assertEqual(safe["ai_provider"], "gemini")
        self.assertTrue(safe["has_gemini_api_key"])
        self.assertEqual(safe["gemini_api_key"], "")
        self.assertIn("••••", safe["gemini_api_key_masked"])
        self.assertNotIn("SecretTestKey", safe["gemini_api_key_masked"])

        # Updating another field preserves existing secret
        self.db.update_settings({"ai_tone": "kısa"})
        raw = self.db.get_settings(include_secrets=True)
        self.assertEqual(raw["gemini_api_key"], "AIzaSecretTestKey9876")

        # Explicit clear removes secret
        self.db.update_settings({"clear_gemini_api_key": True})
        raw_after = self.db.get_settings(include_secrets=True)
        self.assertEqual(raw_after["gemini_api_key"], "")


if __name__ == "__main__":
    unittest.main()
