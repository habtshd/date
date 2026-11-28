"""Application settings loaded from environment / .env file."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    bot_token: str = ""
    api_base_url: str = "http://localhost:3000/api/v1"
    ws_base_url: str = "ws://localhost:3000/api/v1/ws"
    session_db_path: str = "./data/sessions.sqlite3"
    ws_enabled: bool = True
    default_country_code: str = "+251"
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parent.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


def get_settings() -> Settings:
    """Return validated application settings."""
    return Settings()
