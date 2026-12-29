"""Application configuration loaded from environment variables."""
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT_DIR / ".env")


class Settings:
    """Centralized settings for VoiceCart AI."""

    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "").strip()
    OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()

    DEFAULT_LANGUAGE: str = os.getenv("DEFAULT_LANGUAGE", "en-IN").strip()
    DEFAULT_SPEECH_RATE: float = float(os.getenv("DEFAULT_SPEECH_RATE", "1.0"))

    DATABASE_PATH: str = os.getenv("DATABASE_PATH", str(ROOT_DIR / "backend" / "voicecart.db"))
    VOICECART_ENCRYPTION_KEY: str = os.getenv("VOICECART_ENCRYPTION_KEY", "").strip()
    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "").strip()
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "")
    ADMIN_SESSION_SECRET: str = os.getenv("ADMIN_SESSION_SECRET", "").strip()
    USER_SESSION_SECRET: str = os.getenv("USER_SESSION_SECRET", "").strip()
    VOICECART_ALLOWED_ORIGINS: str = os.getenv(
        "VOICECART_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174",
    ).strip()

    ENABLE_PLAYWRIGHT: bool = os.getenv("ENABLE_PLAYWRIGHT", "true").strip().lower() == "true"
    PLAYWRIGHT_HEADLESS: bool = os.getenv("PLAYWRIGHT_HEADLESS", "true").strip().lower() == "true"
    PLAYWRIGHT_TIMEOUT_MS: int = int(os.getenv("PLAYWRIGHT_TIMEOUT_MS", "15000"))


settings = Settings()
