"""Application configuration and default settings for NotZeka."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = BASE_DIR / "data"
DEFAULT_DB_PATH = DATA_DIR / "notzeka.db"

DEFAULT_HOST = os.environ.get("NOTZEKA_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("NOTZEKA_PORT", "8765"))

DEFAULT_SETTINGS: dict[str, str] = {
    "ai_provider": "local",
    "fallback_to_local": "true",
    "gemini_api_key": "",
    "gemini_model": "gemini-2.5-flash",
    "openai_api_key": "",
    "openai_model": "gpt-4o-mini",
    "openai_base_url": "https://api.openai.com/v1",
    "ollama_url": "http://localhost:11434",
    "ollama_model": "llama3.2",
    "ai_tone": "profesyonel",
    "ai_language": "tr",
    "theme": "dark",
}

SENSITIVE_SETTING_KEYS = frozenset({"gemini_api_key", "openai_api_key"})
