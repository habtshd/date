"""Who is connected with whom, kept in each user's bot session.

The backend is the source of truth; this copy lets the bot hide connected people
from Explore and show contacts even if the backend is briefly unreachable.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from .storage import SessionStore, UserSession


def connected_user_ids(session: UserSession) -> set[str]:
    return {str(c.get("user_id")) for c in session.connections or [] if c.get("user_id")}


def is_connected_with(session: UserSession, user_id: str) -> bool:
    return bool(user_id) and str(user_id) in connected_user_ids(session)


def _entry(
    *,
    request_id: str,
    user_id: str,
    name: str,
    telegram_username: Optional[str],
    phone: Optional[str],
    telegram_id: Optional[int],
    connected_at: Optional[str] = None,
    i_paid: Optional[bool] = None,
    hidden: bool = False,
    **_ignored: Any,
) -> dict[str, Any]:
    return {
        "request_id": str(request_id or ""),
        "user_id": str(user_id or ""),
        "name": str(name or "Member"),
        "telegram_username": str(telegram_username or "").lstrip("@"),
        "phone": str(phone or ""),
        "telegram_id": int(telegram_id) if telegram_id else None,
        "connected_at": connected_at or datetime.now(timezone.utc).isoformat(),
        # True = this person paid and owns the connection (only they can end it).
        # None = not known (older entries): the backend decides.
        "i_paid": i_paid,
        "hidden": bool(hidden),
    }


async def remember_connection(store: SessionStore, owner_tg_id: int, **fields: Any) -> None:
    """Save (or update) one connection in the owner's session."""
    session = await store.get(owner_tg_id)
    entry = _entry(**fields)
    session.connections = [
        c for c in (session.connections or [])
        if c.get("user_id") != entry["user_id"] and c.get("request_id") != entry["request_id"]
    ] + [entry]
    await store.save(session)


async def forget_connection(store: SessionStore, owner_tg_id: int, request_id: str) -> Optional[dict[str, Any]]:
    """Drop one connection from the owner's session; returns the removed entry (for Undo)."""
    session = await store.get(owner_tg_id)
    removed = next((c for c in (session.connections or []) if c.get("request_id") == request_id), None)
    if removed is not None:
        session.connections = [c for c in session.connections if c.get("request_id") != request_id]
        await store.save(session)
    return removed


def connections_from_backend(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert /connections/unlocked rows into stored entries."""
    out = []
    for r in rows:
        contact = r.get("otherContact") or {}
        out.append(
            _entry(
                request_id=str(r.get("id") or ""),
                user_id=str(r.get("otherUserId") or ""),
                name=str(r.get("otherUserName") or "Member"),
                telegram_username=contact.get("telegramUsername"),
                phone=contact.get("phoneNumber"),
                telegram_id=None,
                connected_at=r.get("paidAt"),
                i_paid=r.get("iPaid") if isinstance(r.get("iPaid"), bool) else None,
            )
        )
    return out


def can_disconnect(conn: dict[str, Any]) -> bool:
    """Show Disconnect unless we know this person didn't pay (the backend checks too)."""
    return conn.get("i_paid") is not False


async def hide_connection(store: SessionStore, owner_tg_id: int, request_id: str) -> bool:
    """Hide a connection from the owner's list. It still counts as connected."""
    session = await store.get(owner_tg_id)
    for conn in session.connections or []:
        if conn.get("request_id") == request_id:
            conn["hidden"] = True
            await store.save(session)
            return True
    return False
