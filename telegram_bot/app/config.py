"""Minimal application settings for the Agar dating bot."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    bot_token: str = ""
    api_base_url: str = "http://127.0.0.1:3001/api/v1"
    session_db_path: str = "./data/sessions.sqlite3"
    congrats_delete_seconds: float = 3.0
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parent.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


def get_settings() -> Settings:
    """Return validated application settings."""
    return Settings()
