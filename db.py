"""SQLite persistence layer for NotZeka."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from config import DEFAULT_DB_PATH, DEFAULT_SETTINGS, SENSITIVE_SETTING_KEYS


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def count_words(text: str) -> int:
    """Count words in note content using Unicode word boundaries."""
    if not text:
        return 0
    return len(re.findall(r"\b\w+\b", text, flags=re.UNICODE))


def _normalize_tags(raw_tags: Any) -> list[str]:
    """Normalize tags into a deduplicated, lowercase list without leading '#'."""
    if isinstance(raw_tags, str):
        try:
            raw_tags = json.loads(raw_tags)
        except json.JSONDecodeError:
            raw_tags = [t.strip() for t in raw_tags.split(",")]
    if not isinstance(raw_tags, list):
        return []

    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw_tags:
        tag = str(item).strip().lstrip("#").lower()
        tag = re.sub(r"\s+", "-", tag)
        if tag and tag not in seen:
            seen.add(tag)
            cleaned.append(tag[:40])
    return cleaned


def _normalize_action_items(raw_items: Any) -> list[dict[str, Any]]:
    """Normalize checklist action items into [{id, text, done}]."""
    if isinstance(raw_items, str):
        try:
            raw_items = json.loads(raw_items)
        except json.JSONDecodeError:
            return []
    if not isinstance(raw_items, list):
        return []

    items: list[dict[str, Any]] = []
    for entry in raw_items:
        if isinstance(entry, str):
            text = entry.strip()
            if text:
                items.append({"id": uuid.uuid4().hex[:10], "text": text, "done": False})
        elif isinstance(entry, dict):
            text = str(entry.get("text", "")).strip()
            if text:
                items.append(
                    {
                        "id": str(entry.get("id") or uuid.uuid4().hex[:10]),
                        "text": text,
                        "done": bool(entry.get("done", False)),
                    }
                )
    return items


def _mask_secret(value: str) -> str:
    """Mask an API key for safe display in settings responses."""
    if not value:
        return ""
    if len(value) <= 8:
        return "•" * len(value)
    return f"{value[:4]}••••{value[-4:]}"


class NoteDatabase:
    """Thread-safe SQLite repository for notes, folders, AI history, and settings."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._seed_initial_data()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS folders (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    color TEXT NOT NULL DEFAULT '#6366f1',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notes (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    folder_id TEXT REFERENCES folders(id) ON DELETE SET NULL,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    action_items_json TEXT NOT NULL DEFAULT '[]',
                    is_pinned INTEGER NOT NULL DEFAULT 0,
                    is_archived INTEGER NOT NULL DEFAULT 0,
                    is_trashed INTEGER NOT NULL DEFAULT 0,
                    word_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ai_history (
                    id TEXT PRIMARY KEY,
                    note_id TEXT REFERENCES notes(id) ON DELETE CASCADE,
                    action TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    prompt TEXT NOT NULL DEFAULT '',
                    result TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_notes_updated ON notes(updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_notes_folder ON notes(folder_id);
                CREATE INDEX IF NOT EXISTS idx_ai_history_note ON ai_history(note_id, created_at DESC);
                """
            )
            for key, value in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (key, value),
                )

    def _seed_initial_data(self) -> None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = 'seeded'"
            ).fetchone()
            if row and row["value"] == "true":
                return

            existing = conn.execute("SELECT COUNT(*) AS cnt FROM notes").fetchone()["cnt"]
            if existing == 0:
                now = utc_now_iso()
                f_work = "folder-work"
                f_personal = "folder-personal"
                conn.execute(
                    "INSERT OR IGNORE INTO folders (id, name, color, created_at) VALUES (?, ?, ?, ?)",
                    (f_work, "İş & Projeler", "#7c6cff", now),
                )
                conn.execute(
                    "INSERT OR IGNORE INTO folders (id, name, color, created_at) VALUES (?, ?, ?, ?)",
                    (f_personal, "Kişisel & Fikirler", "#10b981", now),
                )

                sample_notes = [
                    {
                        "id": "note-welcome",
                        "title": "NotZeka'ya Hoş Geldiniz",
                        "content": (
                            "# Akıllı Not Alma Çalışma Alanınız\n\n"
                            "NotZeka, hızlı **Markdown** not almayı yerleşik **Hibrit Yapay Zeka** araçlarıyla birleştirir.\n\n"
                            "## Neler Yapabilirsiniz?\n"
                            "- Sağdaki **AI Asistanı** panelinden tek tıkla notlarınızı *özetleyebilir*, *yazımı iyileştirebilir*, *maddeleştirebilir* veya *görev çıkarabilirsiniz*.\n"
                            "- Ayarlar bölümünden **Google Gemini**, **OpenAI** veya yerel **Ollama** bağlantısı ekleyebilir; API anahtarı olmadan da **Yerel Çevrimdışı AI** modunu kullanabilirsiniz.\n"
                            "- Editörde bir metin parçası seçip yalnızca seçili alanı AI ile dönüştürebilirsiniz.\n\n"
                            "## Hızlı Kısayollar\n"
                            "- `Ctrl + N`: Yeni not oluştur\n"
                            "- `Ctrl + K`: Notlarda ara\n"
                            "- `Ctrl + J`: AI Asistanı aç/kapat\n"
                            "- `Ctrl + S`: Anında kaydet\n"
                        ),
                        "summary": "NotZeka'nın Markdown editörü, hibrit AI özellikleri (Gemini, OpenAI, Ollama ve çevrimdışı mod) ile klavye kısayollarına hızlı başlangıç rehberi.",
                        "folder_id": f_personal,
                        "tags": ["rehber", "notzeka", "yapay-zeka"],
                        "action_items": [
                            {"id": "task-1", "text": "Sağdaki AI Asistanından 'Özetle' veya 'Görev Çıkar' araçlarını dene", "done": False},
                            {"id": "task-2", "text": "İstersen Ayarlar'dan Gemini, OpenAI veya Ollama API bilgilerini ekle", "done": False},
                        ],
                        "is_pinned": 1,
                    },
                    {
                        "id": "note-meeting",
                        "title": "Haftalık Ürün Toplantısı Notları",
                        "content": (
                            "Bugünkü ürün ekibi toplantısında Q2 mobil sürüm önceliklerini konuştuk. "
                            "Kullanıcı geri bildirimlerine göre arama hızının artırılması en kritik konu olarak öne çıktı. "
                            "Tasarım ekibi yeni koyu tema kartlarını Cuma gününe kadar tamamlamalı. "
                            "Ahmet backend indeksleme performansını test edecek ve raporu Pazartesi paylaşacak. "
                            "Önemli karar: Beta kullanıcılarına ilk davetiye gelecek hafta Salı gönderilecek. "
                            "Ayrıca destek ekibi için sık sorulan sorular dokümanı güncellenmeli."
                        ),
                        "summary": "",
                        "folder_id": f_work,
                        "tags": ["toplantı", "ürün", "q2"],
                        "action_items": [],
                        "is_pinned": 0,
                    },
                    {
                        "id": "note-ideas",
                        "title": "Hafta Sonu Öğrenme Planı",
                        "content": (
                            "- Python ile temiz REST API tasarımı\n"
                            "- SQLite indeksleme ve tam metin arama\n"
                            "- Prompt mühendisliği: yapılandırılmış çıktı alma\n"
                            "- Günlük 30 dakika teknik okuma rutini"
                        ),
                        "summary": "",
                        "folder_id": f_personal,
                        "tags": ["öğrenme", "plan", "gelişim"],
                        "action_items": [],
                        "is_pinned": 0,
                    },
                ]

                for note in sample_notes:
                    conn.execute(
                        """
                        INSERT INTO notes (
                            id, title, content, summary, folder_id,
                            tags_json, action_items_json, is_pinned,
                            is_archived, is_trashed, word_count,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)
                        """,
                        (
                            note["id"],
                            note["title"],
                            note["content"],
                            note["summary"],
                            note["folder_id"],
                            json.dumps(note["tags"], ensure_ascii=False),
                            json.dumps(note["action_items"], ensure_ascii=False),
                            note["is_pinned"],
                            count_words(note["content"]),
                            now,
                            now,
                        ),
                    )

            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('seeded', 'true')"
            )

    @staticmethod
    def _row_to_note(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "content": row["content"],
            "summary": row["summary"],
            "folder_id": row["folder_id"],
            "tags": json.loads(row["tags_json"] or "[]"),
            "action_items": json.loads(row["action_items_json"] or "[]"),
            "is_pinned": bool(row["is_pinned"]),
            "is_archived": bool(row["is_archived"]),
            "is_trashed": bool(row["is_trashed"]),
            "word_count": row["word_count"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_notes(
        self,
        query: str = "",
        folder_id: str | None = None,
        tag: str | None = None,
        view: str = "all",
    ) -> list[dict[str, Any]]:
        """List notes filtered by search query, folder, tag, and view state."""
        clauses: list[str] = []
        params: list[Any] = []

        if view == "trash":
            clauses.append("is_trashed = 1")
        elif view == "archived":
            clauses.append("is_archived = 1 AND is_trashed = 0")
        elif view == "pinned":
            clauses.append("is_pinned = 1 AND is_trashed = 0 AND is_archived = 0")
        else:
            clauses.append("is_archived = 0 AND is_trashed = 0")

        if folder_id:
            clauses.append("folder_id = ?")
            params.append(folder_id)

        if query.strip():
            like = f"%{query.strip()}%"
            clauses.append(
                "(title LIKE ? OR content LIKE ? OR summary LIKE ? OR tags_json LIKE ?)"
            )
            params.extend([like, like, like, like])

        where_sql = " AND ".join(clauses) if clauses else "1=1"
        sql = f"""
            SELECT * FROM notes
            WHERE {where_sql}
            ORDER BY is_pinned DESC, updated_at DESC
        """
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        notes = [self._row_to_note(r) for r in rows]
        if tag:
            normalized = tag.strip().lstrip("#").lower()
            notes = [n for n in notes if normalized in n["tags"]]
        return notes

    def get_note(self, note_id: str) -> dict[str, Any] | None:
        """Fetch a single note by ID."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return self._row_to_note(row) if row else None

    def create_note(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create and persist a new note."""
        now = utc_now_iso()
        note_id = f"note-{uuid.uuid4().hex[:12]}"
        title = str(data.get("title", "")).strip()
        content = str(data.get("content", ""))
        summary = str(data.get("summary", "")).strip()
        folder_id = data.get("folder_id") or None
        tags = _normalize_tags(data.get("tags", []))
        action_items = _normalize_action_items(data.get("action_items", []))
        is_pinned = 1 if data.get("is_pinned") else 0

        with self._connect() as conn:
            if folder_id:
                folder_exists = conn.execute(
                    "SELECT 1 FROM folders WHERE id = ?", (folder_id,)
                ).fetchone()
                if not folder_exists:
                    folder_id = None

            conn.execute(
                """
                INSERT INTO notes (
                    id, title, content, summary, folder_id,
                    tags_json, action_items_json, is_pinned,
                    is_archived, is_trashed, word_count,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)
                """,
                (
                    note_id,
                    title,
                    content,
                    summary,
                    folder_id,
                    json.dumps(tags, ensure_ascii=False),
                    json.dumps(action_items, ensure_ascii=False),
                    is_pinned,
                    count_words(content),
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return self._row_to_note(row)

    def update_note(self, note_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        """Update allowed fields of an existing note."""
        with self._connect() as conn:
            existing = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
            if not existing:
                return None

            updates: dict[str, Any] = {}
            if "title" in data:
                updates["title"] = str(data["title"])
            if "content" in data:
                content = str(data["content"])
                updates["content"] = content
                updates["word_count"] = count_words(content)
            if "summary" in data:
                updates["summary"] = str(data["summary"])
            if "folder_id" in data:
                fid = data["folder_id"] or None
                if fid:
                    exists = conn.execute("SELECT 1 FROM folders WHERE id = ?", (fid,)).fetchone()
                    fid = fid if exists else None
                updates["folder_id"] = fid
            if "tags" in data:
                updates["tags_json"] = json.dumps(
                    _normalize_tags(data["tags"]), ensure_ascii=False
                )
            if "action_items" in data:
                updates["action_items_json"] = json.dumps(
                    _normalize_action_items(data["action_items"]), ensure_ascii=False
                )
            for bool_field in ("is_pinned", "is_archived", "is_trashed"):
                if bool_field in data:
                    updates[bool_field] = 1 if data[bool_field] else 0

            if updates.get("is_trashed") == 1:
                updates["is_pinned"] = 0

            updates["updated_at"] = utc_now_iso()
            set_clause = ", ".join(f"{col} = ?" for col in updates)
            params = list(updates.values()) + [note_id]
            conn.execute(f"UPDATE notes SET {set_clause} WHERE id = ?", params)
            row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return self._row_to_note(row)

    def delete_note(self, note_id: str, permanent: bool = False) -> bool:
        """Soft-delete (trash) or permanently delete a note."""
        with self._connect() as conn:
            existing = conn.execute("SELECT id FROM notes WHERE id = ?", (note_id,)).fetchone()
            if not existing:
                return False
            if permanent:
                conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            else:
                conn.execute(
                    "UPDATE notes SET is_trashed = 1, is_pinned = 0, updated_at = ? WHERE id = ?",
                    (utc_now_iso(), note_id),
                )
        return True

    def get_counts(self) -> dict[str, int]:
        """Return note counts per sidebar view."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN is_archived = 0 AND is_trashed = 0 THEN 1 ELSE 0 END) AS all_count,
                    SUM(CASE WHEN is_pinned = 1 AND is_archived = 0 AND is_trashed = 0 THEN 1 ELSE 0 END) AS pinned_count,
                    SUM(CASE WHEN is_archived = 1 AND is_trashed = 0 THEN 1 ELSE 0 END) AS archived_count,
                    SUM(CASE WHEN is_trashed = 1 THEN 1 ELSE 0 END) AS trash_count
                FROM notes
                """
            ).fetchone()
        return {
            "all": row["all_count"] or 0,
            "pinned": row["pinned_count"] or 0,
            "archived": row["archived_count"] or 0,
            "trash": row["trash_count"] or 0,
        }

    def list_folders(self) -> list[dict[str, Any]]:
        """List all folders with active note counts."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT f.*, COUNT(n.id) AS note_count
                FROM folders f
                LEFT JOIN notes n
                    ON n.folder_id = f.id AND n.is_trashed = 0 AND n.is_archived = 0
                GROUP BY f.id
                ORDER BY f.name COLLATE NOCASE ASC
                """
            ).fetchall()
        return [
            {
                "id": r["id"],
                "name": r["name"],
                "color": r["color"],
                "note_count": r["note_count"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def create_folder(self, name: str, color: str = "#7c6cff") -> dict[str, Any]:
        """Create a new folder."""
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Klasör adı boş olamaz.")
        folder_id = f"folder-{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        clean_color = color if re.match(r"^#[0-9a-fA-F]{6}$", color or "") else "#7c6cff"
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO folders (id, name, color, created_at) VALUES (?, ?, ?, ?)",
                (folder_id, clean_name[:60], clean_color, now),
            )
        return {
            "id": folder_id,
            "name": clean_name[:60],
            "color": clean_color,
            "note_count": 0,
            "created_at": now,
        }

    def update_folder(
        self, folder_id: str, name: str | None = None, color: str | None = None
    ) -> dict[str, Any] | None:
        """Rename or recolor an existing folder."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone()
            if not row:
                return None
            new_name = name.strip()[:60] if name is not None else row["name"]
            if not new_name:
                raise ValueError("Klasör adı boş olamaz.")
            new_color = (
                color
                if color and re.match(r"^#[0-9a-fA-F]{6}$", color)
                else row["color"]
            )
            conn.execute(
                "UPDATE folders SET name = ?, color = ? WHERE id = ?",
                (new_name, new_color, folder_id),
            )
        return next((f for f in self.list_folders() if f["id"] == folder_id), None)

    def delete_folder(self, folder_id: str) -> bool:
        """Delete a folder (notes inside become uncategorized)."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
        return cur.rowcount > 0

    def list_tags(self) -> list[dict[str, Any]]:
        """Aggregate tag usage counts across non-trashed notes."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT tags_json FROM notes WHERE is_trashed = 0"
            ).fetchall()
        counts: dict[str, int] = {}
        for row in rows:
            for tag in json.loads(row["tags_json"] or "[]"):
                counts[tag] = counts.get(tag, 0) + 1
        return [
            {"name": tag, "count": count}
            for tag, count in sorted(counts.items(), key=lambda x: (-x[1], x[0]))
        ]

    def add_ai_history(
        self, note_id: str | None, action: str, provider: str, prompt: str, result: str
    ) -> dict[str, Any]:
        """Record an AI assistant output for a note."""
        entry_id = f"ai-{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self._connect() as conn:
            valid_note_id = None
            if note_id:
                exists = conn.execute(
                    "SELECT 1 FROM notes WHERE id = ?", (note_id,)
                ).fetchone()
                if exists:
                    valid_note_id = note_id
            conn.execute(
                """
                INSERT INTO ai_history (id, note_id, action, provider, prompt, result, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (entry_id, valid_note_id, action, provider, prompt, result, now),
            )
        return {
            "id": entry_id,
            "note_id": valid_note_id,
            "action": action,
            "provider": provider,
            "prompt": prompt,
            "result": result,
            "created_at": now,
        }

    def list_ai_history(self, note_id: str, limit: int = 20) -> list[dict[str, Any]]:
        """Return recent AI interactions for a given note."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM ai_history
                WHERE note_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (note_id, limit),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "note_id": r["note_id"],
                "action": r["action"],
                "provider": r["provider"],
                "prompt": r["prompt"],
                "result": r["result"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def get_settings(self, include_secrets: bool = False) -> dict[str, Any]:
        """Retrieve application settings, masking API keys by default."""
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        raw = dict(DEFAULT_SETTINGS)
        for r in rows:
            if r["key"] in DEFAULT_SETTINGS:
                raw[r["key"]] = r["value"]

        if include_secrets:
            return raw

        safe: dict[str, Any] = dict(raw)
        for key in SENSITIVE_SETTING_KEYS:
            secret = raw.get(key, "")
            safe[f"has_{key}"] = bool(secret)
            safe[f"{key}_masked"] = _mask_secret(secret)
            safe[key] = ""
        return safe

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Persist updated settings, preserving secrets unless explicitly changed or cleared."""
        with self._connect() as conn:
            for key in DEFAULT_SETTINGS:
                if key in SENSITIVE_SETTING_KEYS:
                    if updates.get(f"clear_{key}"):
                        conn.execute(
                            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, '')",
                            (key,),
                        )
                    elif key in updates and str(updates[key]).strip():
                        conn.execute(
                            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                            (key, str(updates[key]).strip()),
                        )
                elif key in updates:
                    val = updates[key]
                    if isinstance(val, bool):
                        str_val = "true" if val else "false"
                    else:
                        str_val = str(val).strip()
                    conn.execute(
                        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                        (key, str_val),
                    )
        return self.get_settings(include_secrets=False)

    def export_all(self) -> dict[str, Any]:
        """Export all non-trashed notes and folders for backup."""
        with self._connect() as conn:
            note_rows = conn.execute(
                "SELECT * FROM notes WHERE is_trashed = 0 ORDER BY updated_at DESC"
            ).fetchall()
        return {
            "exported_at": utc_now_iso(),
            "app": "NotZeka",
            "folders": self.list_folders(),
            "notes": [self._row_to_note(r) for r in note_rows],
        }
