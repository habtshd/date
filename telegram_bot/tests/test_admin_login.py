"""The bot's own admin PIN is only a fallback when the backend is unreachable."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.api_client import ApiError
from app.storage import SessionStore


def _settings(pin):
    return SimpleNamespace(admin_pin=pin, is_admin_user=lambda *a, **k: True)


def _message(text):
    msg = MagicMock()
    msg.text = text
    msg.from_user = SimpleNamespace(id=42, username="boss")
    msg.answer = AsyncMock()
    msg.delete = AsyncMock()
    return msg


async def _run(exc, local_pin, typed):
    from app.handlers.admin import process_admin_pin

    store = SessionStore(":memory:")
    await store.init()
    api = MagicMock()
    api.admin_login = AsyncMock(side_effect=exc)
    state = MagicMock()
    state.clear = AsyncMock()
    msg = _message(typed)
    await process_admin_pin(msg, state, store, api, _settings(local_pin))
    is_admin = (await store.get(42)).is_admin
    await store.close()
    return is_admin, msg


@pytest.mark.asyncio
async def test_wrong_pin_from_backend_never_falls_back_to_local_pin():
    ok, msg = await _run(ApiError("bad", 401, "INVALID_ADMIN_CREDENTIALS"), "s3cret-long-pin", "s3cret-long-pin")
    assert not ok and "Invalid" in msg.answer.call_args[0][0]


@pytest.mark.asyncio
async def test_default_pin_never_works_even_if_backend_down():
    ok, _ = await _run(ApiError("down", 503, "BACKEND_UNAVAILABLE"), "admin123", "admin123")
    assert not ok


@pytest.mark.asyncio
async def test_lockout_message_is_shown():
    ok, msg = await _run(ApiError("Too many wrong PINs. Try again in 15 minutes.", 429, "ADMIN_LOGIN_LOCKED"), "x", "y")
    assert not ok and "Too many" in msg.answer.call_args[0][0]
