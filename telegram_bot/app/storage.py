"""SQLite-backed per-Telegram-user session persistence."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

import aiosqlite


@dataclass
class UserSession:
    telegram_id: int
    access_token: str = ""
    refresh_token: str = ""
    user_id: str = ""
    phone_number: str = ""
    verification_status: str = "UNVERIFIED"
    has_profile: bool = False
    fayda_gender: str = ""  # "", "MALE", "FEMALE"
    portal: str = ""  # "", "MEN", "WOMEN", "ADMIN"
    admin_token: str = ""
    is_admin: bool = False
    active_conversation_id: Optional[str] = None
    discovery_profiles: list[dict[str, Any]] = field(default_factory=list)
    discovery_index: int = 0
    discovery_photo_index: int = 0
    posts_cache: list[dict[str, Any]] = field(default_factory=list)
    posts_index: int = 0
    posts_category: str = "All"
    # Brand-new demonstration flow state
    language: str = "en"
    user_state: str = "new"  # new | verified | profile_complete
    terms_accepted: bool = False
    photo_file_id: str = ""
    photo_url: str = ""
    photo_visibility: str = "PUBLIC"  # PUBLIC | PRIVATE
    photo_allowed_tg_ids: list[int] = field(default_factory=list)
    photo_allowed_user_ids: list[str] = field(default_factory=list)
    profile_draft: dict[str, Any] = field(default_factory=dict)
    preferences_draft: dict[str, Any] = field(default_factory=dict)
    matches_cache: list[dict[str, Any]] = field(default_factory=list)
    matches_index: int = 0
    # People this user is connected with (paid + verified): name, Telegram, phone, ids.
    connections: list[dict[str, Any]] = field(default_factory=list)
    # request_id -> what a recent disconnect removed, so Undo can put it back.
    undo_connections: dict[str, dict[str, Any]] = field(default_factory=dict)
    explore_page_url: str = ""  # this user's Explore Instant View page (edited in place)
    connection_credits: int = 0  # free connection credits (from the backend's /users/me)
    coins: int = 0  # wallet coin balance (cached from the backend)

    @property
    def is_authenticated(self) -> bool:
        return bool(self.access_token)

    @property
    def is_verified(self) -> bool:
        return self.verification_status.upper() == "VERIFIED" or self.user_state == "verified"

    @property
    def is_profile_complete(self) -> bool:
        return self.user_state == "profile_complete"


class SessionStore:
    """Persists Telegram user sessions to SQLite."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._db: Optional[aiosqlite.Connection] = None

    async def init(self) -> None:
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.db_path)
        if self.db_path != ":memory:":
            await self._db.execute("PRAGMA journal_mode=WAL;")
            await self._db.execute("PRAGMA synchronous=NORMAL;")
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
        valid_fields = {f for f in UserSession.__dataclass_fields__}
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

    async def list_authenticated(self) -> list[UserSession]:
        sessions = await self.list_all()
        return [s for s in sessions if s.is_authenticated]

    async def list_all(self) -> list[UserSession]:
        cursor = await self._conn().execute("SELECT payload FROM user_sessions")
        rows = await cursor.fetchall()
        await cursor.close()
        sessions: list[UserSession] = []
        valid_fields = {f for f in UserSession.__dataclass_fields__}
        for (raw,) in rows:
            data = json.loads(raw)
            sessions.append(UserSession(**{k: v for k, v in data.items() if k in valid_fields}))
        return sessions
