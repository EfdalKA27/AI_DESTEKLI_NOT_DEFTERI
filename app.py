"""Entry point for running the NotZeka AI Note-Taking web application."""

from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser
from pathlib import Path

from ai_engine import HybridAIEngine
from config import DEFAULT_DB_PATH, DEFAULT_HOST, DEFAULT_PORT, STATIC_DIR
from db import NoteDatabase
from server import NotZekaServer


def _configure_utf8_console() -> None:
    """Ensure UTF-8 output on Windows consoles without crashing if detached."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass


def _create_server(
    host: str,
    port: int,
    db: NoteDatabase,
    verbose: bool,
    allow_port_fallback: bool,
) -> NotZekaServer:
    ai = HybridAIEngine()
    last_err: OSError | None = None
    attempts = 10 if allow_port_fallback else 1
    for offset in range(attempts):
        candidate_port = port + offset
        try:
            return NotZekaServer(
                (host, candidate_port),
                db=db,
                ai=ai,
                static_dir=STATIC_DIR,
                verbose=verbose,
            )
        except OSError as err:
            last_err = err
    assert last_err is not None
    raise last_err


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_console()

    parser = argparse.ArgumentParser(description="NotZeka - Yapay Zeka Destekli Not Alma Uygulaması")
    parser.add_argument("--host", default=DEFAULT_HOST, help="Dinlenecek IP adresi (varsayılan: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help=f"Sunucu portu (varsayılan: {DEFAULT_PORT})")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite veritabanı yolu")
    parser.add_argument("--no-browser", action="store_true", help="Tarayıcıyı otomatik açma")
    parser.add_argument("--verbose", action="store_true", help="HTTP istek günlüklerini göster")
    args = parser.parse_args(argv)

    port = args.port if args.port is not None else DEFAULT_PORT
    db = NoteDatabase(args.db)

    # Allow optional environment variables to pre-seed keys if user hasn't set them yet
    env_updates: dict[str, str] = {}
    current_settings = db.get_settings(include_secrets=True)
    if os.environ.get("GEMINI_API_KEY") and not current_settings.get("gemini_api_key"):
        env_updates["gemini_api_key"] = os.environ["GEMINI_API_KEY"]
    if os.environ.get("OPENAI_API_KEY") and not current_settings.get("openai_api_key"):
        env_updates["openai_api_key"] = os.environ["OPENAI_API_KEY"]
    if env_updates:
        db.update_settings(env_updates)

    server = _create_server(
        host=args.host,
        port=port,
        db=db,
        verbose=args.verbose,
        allow_port_fallback=(args.port is None),
    )
    actual_host, actual_port = server.server_address[:2]
    url = f"http://{actual_host}:{actual_port}"

    print("=" * 56)
    print("  NotZeka AI Not Alma Uygulaması Başlatıldı")
    print(f"  Adres      : {url}")
    print(f"  Veritabanı : {db.db_path}")
    print("  Durdurmak için Ctrl+C tuşlarına basın.")
    print("=" * 56)

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nNotZeka kapatılıyor...")
    finally:
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
