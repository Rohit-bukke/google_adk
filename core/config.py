"""Centralized, immutable application configuration loaded from environment variables.

Single source of truth for runtime settings across core, api, and adk_app.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Tuple


def _parse_cors_origins(raw: str) -> Tuple[str, ...]:
    origins = tuple(item.strip() for item in raw.split(",") if item.strip())
    return origins or ("*",)


@dataclass(frozen=True)
class Settings:
    """Strongly-typed runtime settings for the Carbon Coach microservice."""

    # App metadata
    app_name: str = "Carbon Coach API"
    app_version: str = "1.2.0"
    environment: str = "development"
    log_level: str = "INFO"

    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    cors_allow_origins: Tuple[str, ...] = ("*",)

    # Agent / Gemini
    google_api_key: str = ""
    agent_mode: str = "multi"
    gemini_flash_model: str = "gemini-2.5-flash"
    gemini_pro_model: str = "gemini-2.5-pro"

    # Security
    admin_token: str = ""

    # Storage
    sqlite_db_path: str = "carbon_coach.db"
    sqlite_busy_timeout_ms: int = 5000
    sqlite_connect_timeout_s: float = 30.0
    chroma_db_path: str = "./chroma_data"
    chroma_collection_name: str = "carbon_knowledge"

    # Rate limits
    chat_rate_limit_max: int = 30
    chat_rate_limit_window_s: int = 60
    ingest_rate_limit_max: int = 5
    ingest_rate_limit_window_s: int = 60

    @property
    def gemini_key_configured(self) -> bool:
        return bool(self.google_api_key and self.google_api_key != "your_gemini_api_key_here")

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            environment=os.environ.get("ENVIRONMENT", "development").strip().lower(),
            log_level=os.environ.get("LOG_LEVEL", "INFO").strip().upper(),
            host=os.environ.get("HOST", "0.0.0.0").strip(),
            port=int(os.environ.get("PORT", "8000")),
            cors_allow_origins=_parse_cors_origins(os.environ.get("CORS_ALLOW_ORIGINS", "*")),
            google_api_key=os.environ.get("GOOGLE_API_KEY", "").strip(),
            agent_mode=os.environ.get("AGENT_MODE", "multi").strip().lower(),
            gemini_flash_model=os.environ.get("GEMINI_FLASH_MODEL", "gemini-2.5-flash").strip(),
            gemini_pro_model=os.environ.get("GEMINI_PRO_MODEL", "gemini-2.5-pro").strip(),
            admin_token=os.environ.get("ADMIN_TOKEN", ""),
            sqlite_db_path=os.environ.get("SQLITE_DB_PATH", "carbon_coach.db"),
            sqlite_busy_timeout_ms=int(os.environ.get("SQLITE_BUSY_TIMEOUT_MS", "5000")),
            sqlite_connect_timeout_s=float(os.environ.get("SQLITE_CONNECT_TIMEOUT_S", "30.0")),
            chroma_db_path=os.environ.get("CHROMA_DB_PATH", "./chroma_data"),
            chroma_collection_name=os.environ.get("CHROMA_COLLECTION_NAME", "carbon_knowledge"),
            chat_rate_limit_max=int(os.environ.get("CHAT_RATE_LIMIT_MAX", "30")),
            chat_rate_limit_window_s=int(os.environ.get("CHAT_RATE_LIMIT_WINDOW_S", "60")),
            ingest_rate_limit_max=int(os.environ.get("INGEST_RATE_LIMIT_MAX", "5")),
            ingest_rate_limit_window_s=int(os.environ.get("INGEST_RATE_LIMIT_WINDOW_S", "60")),
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Returns cached Settings loaded from environment variables."""
    return Settings.from_env()
