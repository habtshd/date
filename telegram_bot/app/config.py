"""Application settings loaded from environment / .env file."""

from pathlib import Path
from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    bot_token: str = ""
    api_base_url: str = "http://localhost:3000/api/v1"
    ws_base_url: str = "ws://localhost:3000/api/v1/ws"
    session_db_path: str = "./data/sessions.sqlite3"
    # The standalone backend has no live-update socket, so this is off unless a backend offers one.
    ws_enabled: bool = False
    default_country_code: str = "+251"
    admin_pin: str = ""
    admin_telegram_ids: str = ""
    admin_usernames: str = ""
    game_webapp_url: str = ""
    log_level: str = "INFO"

    @model_validator(mode="after")
    def _default_game_url(self) -> "Settings":
        """The Agar game is served by the backend at /game, so without GAME_WEBAPP_URL use that."""
        if not self.game_webapp_url.strip():
            parts = urlsplit(self.api_base_url.strip())
            if parts.scheme == "https" and parts.netloc:
                self.game_webapp_url = f"https://{parts.netloc}/game"
        return self

    @property
    def admin_id_set(self) -> set[int]:
        ids: set[int] = set()
        for part in self.admin_telegram_ids.split(","):
            raw = part.strip()
            if raw.isdigit():
                ids.add(int(raw))
        return ids

    @property
    def admin_username_set(self) -> set[str]:
        names: set[str] = set()
        for part in self.admin_usernames.split(","):
            raw = part.strip().lstrip("@").lower()
            if raw:
                names.add(raw)
        return names

    def is_admin_user(
        self,
        telegram_user_id: int | None = None,
        username: str | None = None,
    ) -> bool:
        if telegram_user_id is not None and telegram_user_id in self.admin_id_set:
            return True
        if username and username.strip().lstrip("@").lower() in self.admin_username_set:
            return True
        return False

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parent.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


def get_settings() -> Settings:
    """Return validated application settings."""
    return Settings()
