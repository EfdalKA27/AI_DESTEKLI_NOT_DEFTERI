"""Integration tests for NotZeka HTTP server and REST API (server.py)."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import STATIC_DIR
from db import NoteDatabase
from server import NotZekaServer


class TestNotZekaAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = NoteDatabase(Path(self.tmp.name) / "api_test.db")
        self.server = NotZekaServer(("127.0.0.1", 0), db=self.db, static_dir=STATIC_DIR)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def _req(self, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, bytes, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as err:
            try:
                return err.code, err.read(), dict(err.headers)
            finally:
                err.close()

    def test_static_spa_and_health(self) -> None:
        status, html, _ = self._req("/")
        self.assertEqual(status, 200)
        self.assertIn("NotZeka", html.decode("utf-8"))

        status, raw, _ = self._req("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["status"], "ok")

    def test_notes_crud_ai_run_and_export(self) -> None:
        # Create note
        status, raw, _ = self._req(
            "/api/notes",
            method="POST",
            body={
                "title": "API Entegrasyon Testi",
                "content": "Sunum slaytları hazırlanmalı. Önemli karar: Demo Cuma günü yapılacak.",
                "tags": ["demo"],
            },
        )
        self.assertEqual(status, 201)
        note_id = json.loads(raw)["note"]["id"]

        # Run AI tasks extraction
        status, ai_raw, _ = self._req(
            "/api/ai/run",
            method="POST",
            body={"note_id": note_id, "action": "tasks"},
        )
        self.assertEqual(status, 200)
        ai_data = json.loads(ai_raw)
        self.assertEqual(ai_data["provider_used"], "local")
        self.assertTrue(len(ai_data["extracted_tasks"]) >= 1)

        # Run AI summary with save_summary
        status, sum_raw, _ = self._req(
            "/api/ai/run",
            method="POST",
            body={"note_id": note_id, "action": "summarize", "save_summary": True},
        )
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(sum_raw)["summary_text"])

        # Verify summary saved & history recorded
        status, detail_raw, _ = self._req(f"/api/notes/{note_id}")
        self.assertEqual(status, 200)
        detail = json.loads(detail_raw)
        self.assertTrue(detail["note"]["summary"])
        self.assertEqual(len(detail["ai_history"]), 2)

        # Export markdown
        status, md_raw, headers = self._req(f"/api/notes/{note_id}/export?format=md")
        self.assertEqual(status, 200)
        self.assertIn("# API Entegrasyon Testi", md_raw.decode("utf-8"))
        self.assertIn("attachment", headers.get("Content-Disposition", ""))

    def test_ai_test_local_and_path_traversal_blocked(self) -> None:
        status, raw, _ = self._req("/api/ai/test", method="POST", body={"ai_provider": "local"})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(raw)["ok"])

        status, _, _ = self._req("/../app.py")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
