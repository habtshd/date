"""SQLite-backed per-Telegram-user session & profile persistence."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

import aiosqlite

from .constants import STATE_NEW, STATE_PROFILE_COMPLETE, STATE_VERIFIED


def default_profile() -> dict[str, Any]:
    return {
        "name": "",
        "age": None,
        "gender": "",
        "religion": "",
        "work_status": "",  # "Student", "No work", "Has work"
        "work": "",         # "Student", "No work", or custom job name
        "salary": None,     # numeric ETB
        "location": "",
        "skin": "",
        "height": None,     # float meters
        "body": "",         # "Skinny", "Average", "Fat"
        "goal": "",
        "bio": "",
        # Private sensitive attribute — NEVER displayed on profiles
        "sensitive_status": "",  # "", "Virgin", "Not virgin"
    }


def default_preferences() -> dict[str, Any]:
    return {
        "age": "",                  # pick one: "Above my age", "Under my age", "Any", ""
        "physical": [],             # pick many
        "work_and_money": [],       # pick many
        "location": [],             # pick many
        "relationship_goal": [],    # pick many
        "religion": [],             # pick many
        "sensitive_enabled": False, # off by default
        "sensitive": [],            # private: ["Virgin"], ["Not virgin"]
    }


@dataclass
class UserSession:
    telegram_id: int
    user_id: str = ""
    language: str = "en"
    state: str = STATE_NEW  # "new" | "verified" | "profile_complete"
    is_verified: bool = False
    verification_photo_file_id: str = ""
    verification_photo_url: str = ""
    terms_accepted: bool = False
    profile: dict[str, Any] = field(default_factory=default_profile)
    preferences: dict[str, Any] = field(default_factory=default_preferences)
    # Ephemeral browse cursors
    explore_profiles: list[dict[str, Any]] = field(default_factory=list)
    explore_index: int = 0
    matches_profiles: list[dict[str, Any]] = field(default_factory=list)
    matches_index: int = 0

    def __post_init__(self) -> None:
        if not self.user_id:
            self.user_id = f"tg-{self.telegram_id}"
        merged_profile = default_profile()
        if isinstance(self.profile, dict):
            merged_profile.update(self.profile)
        self.profile = merged_profile

        merged_prefs = default_preferences()
        if isinstance(self.preferences, dict):
            merged_prefs.update(self.preferences)
        self.preferences = merged_prefs

    def mark_verified(self, *, file_id: str = "", photo_url: str = "") -> None:
        self.is_verified = True
        if file_id:
            self.verification_photo_file_id = file_id
        if photo_url:
            self.verification_photo_url = photo_url
        if self.state == STATE_NEW:
            self.state = STATE_VERIFIED

    def mark_profile_complete(self) -> None:
        self.state = STATE_PROFILE_COMPLETE

    def to_candidate_dict(self) -> dict[str, Any]:
        """Build internal candidate record (includes private sensitive_status for matching only)."""
        return {
            "user_id": self.user_id,
            "telegram_id": self.telegram_id,
            "is_verified": self.is_verified,
            "state": self.state,
            "photo_file_id": self.verification_photo_file_id,
            "photo_url": self.verification_photo_url,
            **self.profile,
        }


class SessionStore:
    """Persists Telegram user sessions to SQLite."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._db: Optional[aiosqlite.Connection] = None

    async def init(self) -> None:
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.db_path)
        await self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS user_sessions (
                telegram_id INTEGER PRIMARY KEY,
                payload TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    def _conn(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("SessionStore has not been initialized.")
        return self._db

    async def get(self, telegram_id: int) -> UserSession:
        cursor = await self._conn().execute(
            "SELECT payload FROM user_sessions WHERE telegram_id = ?",
            (telegram_id,),
        )
        row = await cursor.fetchone()
        await cursor.close()
        if not row:
            return UserSession(telegram_id=telegram_id)
        data = json.loads(row[0])
        valid_fields = set(UserSession.__dataclass_fields__)
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return UserSession(**filtered)

    async def save(self, session: UserSession) -> None:
        payload = json.dumps(asdict(session), ensure_ascii=False)
        await self._conn().execute(
            """
            INSERT INTO user_sessions (telegram_id, payload, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(telegram_id) DO UPDATE SET
                payload = excluded.payload,
                updated_at = CURRENT_TIMESTAMP
            """,
            (session.telegram_id, payload),
        )
        await self._conn().commit()

    async def delete(self, telegram_id: int) -> None:
        await self._conn().execute(
            "DELETE FROM user_sessions WHERE telegram_id = ?",
            (telegram_id,),
        )
        await self._conn().commit()

    async def list_all(self) -> list[UserSession]:
        cursor = await self._conn().execute("SELECT payload FROM user_sessions")
        rows = await cursor.fetchall()
        await cursor.close()
        valid_fields = set(UserSession.__dataclass_fields__)
        sessions: list[UserSession] = []
        for (raw,) in rows:
            data = json.loads(raw)
            filtered = {k: v for k, v in data.items() if k in valid_fields}
            sessions.append(UserSession(**filtered))
        return sessions
