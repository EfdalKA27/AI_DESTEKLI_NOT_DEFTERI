"""HTTP server and REST API routing for NotZeka."""

from __future__ import annotations

import json
import mimetypes
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from ai_engine import AIProviderError, HybridAIEngine
from config import SENSITIVE_SETTING_KEYS, STATIC_DIR
from db import NoteDatabase

EXTRA_MIME_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
}


def _slugify_filename(name: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", name or "not", flags=re.UNICODE).strip()
    slug = re.sub(r"[-\s]+", "-", slug)
    return slug[:60] or "not"


class NotZekaHandler(BaseHTTPRequestHandler):
    """REST API and static SPA handler bound to database and AI engine instances."""

    server_version = "NotZekaHTTP/1.0"

    @property
    def db(self) -> NoteDatabase:
        return self.server.db  # type: ignore[attr-defined]

    @property
    def ai(self) -> HybridAIEngine:
        return self.server.ai  # type: ignore[attr-defined]

    @property
    def static_dir(self) -> Path:
        return self.server.static_dir  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Keep console output clean unless debugging is enabled
        if getattr(self.server, "verbose", False):
            super().log_message(format, *args)

    def _send_json(self, status: int, payload: Any) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(
        self,
        status: int,
        data: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as err:
            raise ValueError("Geçersiz Content-Length başlığı.") from err
        if length <= 0:
            return {}
        if length > 5 * 1024 * 1024:
            raise ValueError("İstek gövdesi 5 MB sınırını aşıyor.")
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as err:
            raise ValueError("Geçersiz JSON formatı.") from err
        if not isinstance(parsed, dict):
            raise ValueError("JSON gövdesi bir nesne olmalıdır.")
        return parsed

    def _serve_static(self, req_path: str) -> None:
        clean_rel = unquote(req_path.lstrip("/")) or "index.html"
        root = self.static_dir.resolve()
        candidate = (root / clean_rel).resolve()

        if not candidate.is_relative_to(root) or not candidate.is_file():
            # Fallback to index.html for root/SPA routes (excluding missing assets with extensions)
            if "." not in Path(clean_rel).name:
                candidate = root / "index.html"
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Dosya bulunamadı."})
                return

        if not candidate.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Statik dosya bulunamadı."})
            return

        ext = candidate.suffix.lower()
        mime = EXTRA_MIME_TYPES.get(ext) or mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
        data = candidate.read_bytes()
        self._send_bytes(HTTPStatus.OK, data, mime)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        try:
            if not path.startswith("/api/"):
                self._serve_static(path)
                return

            if path == "/api/health":
                settings = self.db.get_settings(include_secrets=False)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "app": "NotZeka",
                        "ai_provider": settings["ai_provider"],
                    },
                )
                return

            if path == "/api/bootstrap":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "notes": self.db.list_notes(view="all"),
                        "folders": self.db.list_folders(),
                        "tags": self.db.list_tags(),
                        "counts": self.db.get_counts(),
                        "settings": self.db.get_settings(include_secrets=False),
                    },
                )
                return

            if path == "/api/notes":
                q = qs.get("q", [""])[0]
                folder_id = qs.get("folder_id", [None])[0] or None
                tag = qs.get("tag", [None])[0] or None
                view = qs.get("view", ["all"])[0]
                notes = self.db.list_notes(query=q, folder_id=folder_id, tag=tag, view=view)
                self._send_json(
                    HTTPStatus.OK,
                    {"notes": notes, "counts": self.db.get_counts()},
                )
                return

            if m := re.fullmatch(r"/api/notes/([^/]+)/export", path):
                note_id = unquote(m.group(1))
                note = self.db.get_note(note_id)
                if not note:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not bulunamadı."})
                    return
                fmt = qs.get("format", ["md"])[0].lower()
                slug = _slugify_filename(note["title"])
                if fmt == "json":
                    data = json.dumps(note, ensure_ascii=False, indent=2).encode("utf-8")
                    self._send_bytes(
                        HTTPStatus.OK,
                        data,
                        "application/json; charset=utf-8",
                        {"Content-Disposition": f'attachment; filename="{slug}.json"'},
                    )
                elif fmt == "txt":
                    lines = [note["title"] or "Başlıksız Not", "=" * 40, "", note["content"]]
                    if note["summary"]:
                        lines.extend(["", "Özet:", note["summary"]])
                    data = "\n".join(lines).encode("utf-8")
                    self._send_bytes(
                        HTTPStatus.OK,
                        data,
                        "text/plain; charset=utf-8",
                        {"Content-Disposition": f'attachment; filename="{slug}.txt"'},
                    )
                else:
                    md_parts = [f"# {note['title'] or 'Başlıksız Not'}"]
                    if note["tags"]:
                        md_parts.append("Etiketler: " + " ".join(f"#{t}" for t in note["tags"]))
                    if note["summary"]:
                        md_parts.append(f"> **Özet:** {note['summary']}")
                    md_parts.append(note["content"])
                    if note["action_items"]:
                        md_parts.append("## Görevler")
                        for item in note["action_items"]:
                            mark = "x" if item.get("done") else " "
                            md_parts.append(f"- [{mark}] {item.get('text', '')}")
                    data = "\n\n".join(md_parts).encode("utf-8")
                    self._send_bytes(
                        HTTPStatus.OK,
                        data,
                        "text/markdown; charset=utf-8",
                        {"Content-Disposition": f'attachment; filename="{slug}.md"'},
                    )
                return

            if m := re.fullmatch(r"/api/notes/([^/]+)", path):
                note_id = unquote(m.group(1))
                note = self.db.get_note(note_id)
                if not note:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not bulunamadı."})
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "note": note,
                        "ai_history": self.db.list_ai_history(note_id),
                    },
                )
                return

            if path == "/api/export":
                payload = json.dumps(self.db.export_all(), ensure_ascii=False, indent=2).encode("utf-8")
                self._send_bytes(
                    HTTPStatus.OK,
                    payload,
                    "application/json; charset=utf-8",
                    {"Content-Disposition": 'attachment; filename="notzeka-yedek.json"'},
                )
                return

            if path == "/api/folders":
                self._send_json(HTTPStatus.OK, {"folders": self.db.list_folders()})
                return

            if path == "/api/tags":
                self._send_json(HTTPStatus.OK, {"tags": self.db.list_tags()})
                return

            if path == "/api/settings":
                self._send_json(
                    HTTPStatus.OK,
                    {"settings": self.db.get_settings(include_secrets=False)},
                )
                return

            if m := re.fullmatch(r"/api/ai/history/([^/]+)", path):
                note_id = unquote(m.group(1))
                self._send_json(
                    HTTPStatus.OK,
                    {"history": self.db.list_ai_history(note_id)},
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "API uç noktası bulunamadı."})
        except Exception as err:  # pragma: no cover - defensive fallback
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(err)})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            body = self._read_json_body()

            if path == "/api/notes":
                note = self.db.create_note(body)
                self._send_json(
                    HTTPStatus.CREATED,
                    {
                        "note": note,
                        "counts": self.db.get_counts(),
                        "tags": self.db.list_tags(),
                        "folders": self.db.list_folders(),
                    },
                )
                return

            if path == "/api/folders":
                folder = self.db.create_folder(
                    name=str(body.get("name", "")),
                    color=str(body.get("color", "#7c6cff")),
                )
                self._send_json(
                    HTTPStatus.CREATED,
                    {"folder": folder, "folders": self.db.list_folders()},
                )
                return

            if path == "/api/ai/run":
                self._handle_ai_run(body)
                return

            if path == "/api/ai/test":
                saved = self.db.get_settings(include_secrets=True)
                merged = dict(saved)
                for key, val in body.items():
                    if key in SENSITIVE_SETTING_KEYS:
                        if str(val).strip():
                            merged[key] = str(val).strip()
                    elif key in merged and val is not None:
                        merged[key] = "true" if val is True else ("false" if val is False else str(val).strip())
                res = self.ai.test_connection(merged, provider_override=body.get("ai_provider"))
                self._send_json(HTTPStatus.OK, res)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "API uç noktası bulunamadı."})
        except ValueError as err:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(err)})
        except AIProviderError as err:
            self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(err)})
        except Exception as err:  # pragma: no cover
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(err)})

    def _handle_ai_run(self, body: dict[str, Any]) -> None:
        action = str(body.get("action", "")).strip().lower()
        if not action:
            raise ValueError("AI işlemi (action) belirtilmelidir.")

        note_id = body.get("note_id")
        note = self.db.get_note(note_id) if note_id else None
        title = str(body.get("title") if "title" in body else (note["title"] if note else ""))
        content = str(body.get("content") if "content" in body else (note["content"] if note else ""))
        selected_text = str(body.get("selected_text", ""))
        custom_prompt = str(body.get("custom_prompt", ""))
        target_lang = str(body.get("target_lang", "en"))
        scope = str(body.get("scope", "note"))

        all_notes = None
        if scope == "all_notes" and action in {"ask", "custom"}:
            all_notes = self.db.list_notes(view="all")

        settings = self.db.get_settings(include_secrets=True)
        ai_res = self.ai.run_action(
            settings=settings,
            action=action,
            title=title,
            content=content,
            selected_text=selected_text,
            custom_prompt=custom_prompt,
            target_lang=target_lang,
            all_notes=all_notes,
        )

        if note_id and body.get("save_summary") and ai_res.get("summary_text"):
            self.db.update_note(note_id, {"summary": ai_res["summary_text"]})

        history_entry = self.db.add_ai_history(
            note_id=note_id,
            action=action,
            provider=ai_res.get("provider_used", "local"),
            prompt=custom_prompt or action,
            result=ai_res.get("result", ""),
        )
        ai_res["history_entry"] = history_entry
        self._send_json(HTTPStatus.OK, ai_res)

    def do_PUT(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            body = self._read_json_body()

            if m := re.fullmatch(r"/api/notes/([^/]+)", path):
                note_id = unquote(m.group(1))
                updated = self.db.update_note(note_id, body)
                if not updated:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not bulunamadı."})
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "note": updated,
                        "counts": self.db.get_counts(),
                        "tags": self.db.list_tags(),
                        "folders": self.db.list_folders(),
                    },
                )
                return

            if m := re.fullmatch(r"/api/folders/([^/]+)", path):
                folder_id = unquote(m.group(1))
                updated = self.db.update_folder(
                    folder_id,
                    name=body.get("name"),
                    color=body.get("color"),
                )
                if not updated:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Klasör bulunamadı."})
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"folder": updated, "folders": self.db.list_folders()},
                )
                return

            if path == "/api/settings":
                updated_settings = self.db.update_settings(body)
                self._send_json(HTTPStatus.OK, {"settings": updated_settings})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "API uç noktası bulunamadı."})
        except ValueError as err:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(err)})
        except Exception as err:  # pragma: no cover
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(err)})

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if m := re.fullmatch(r"/api/notes/([^/]+)", path):
                note_id = unquote(m.group(1))
                permanent = qs.get("permanent", ["false"])[0].lower() == "true"
                ok = self.db.delete_note(note_id, permanent=permanent)
                if not ok:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not bulunamadı."})
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "deleted": True,
                        "permanent": permanent,
                        "counts": self.db.get_counts(),
                        "tags": self.db.list_tags(),
                        "folders": self.db.list_folders(),
                    },
                )
                return

            if m := re.fullmatch(r"/api/folders/([^/]+)", path):
                folder_id = unquote(m.group(1))
                ok = self.db.delete_folder(folder_id)
                if not ok:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Klasör bulunamadı."})
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"deleted": True, "folders": self.db.list_folders()},
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "API uç noktası bulunamadı."})
        except Exception as err:  # pragma: no cover
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(err)})


class NotZekaServer(ThreadingHTTPServer):
    """Multi-threaded HTTP server holding DB, AI engine, and static directory."""

    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        db: NoteDatabase,
        ai: HybridAIEngine | None = None,
        static_dir: Path = STATIC_DIR,
        verbose: bool = False,
    ) -> None:
        self.db = db
        self.ai = ai or HybridAIEngine()
        self.static_dir = static_dir
        self.verbose = verbose
        super().__init__(server_address, NotZekaHandler)
