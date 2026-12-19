"""Who is connected with whom: hidden from Explore, no repeat interest/payment, Disconnect."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from app.api_client import ApiError, BackendApiClient
from app.connections import connected_user_ids, forget_connection, remember_connection
from app.storage import SessionStore


async def _store_with_user(tg_id=501, user_id="u1"):
    store = SessionStore(":memory:")
    await store.init()
    sess = await store.get(tg_id)
    sess.access_token = "tok"
    sess.user_id = user_id
    sess.verification_status = "VERIFIED"
    await store.save(sess)
    return store


async def _connect(store, owner=501, other_user="u2", other_tg=777, req="cr-1"):
    await remember_connection(
        store, owner, request_id=req, user_id=other_user, name="Selam",
        telegram_username="selam", phone="+251900000000", telegram_id=other_tg,
    )


@pytest.mark.asyncio
async def test_remember_and_forget_connection():
    store = await _store_with_user()
    await _connect(store)
    await _connect(store)  # same person twice -> still one entry
    sess = await store.get(501)
    assert connected_user_ids(sess) == {"u2"} and len(sess.connections) == 1
    await forget_connection(store, 501, "cr-1")
    assert connected_user_ids(await store.get(501)) == set()
    await store.close()


@pytest.mark.asyncio
async def test_connected_people_hidden_from_explore():
    from app.handlers.flow import _fetch_explore_profiles

    store = await _store_with_user()
    await _connect(store)
    sess = await store.get(501)
    api = MagicMock(spec=BackendApiClient)
    api.get_discovery = AsyncMock(return_value=[
        {"userId": "u2", "firstName": "Selam", "age": 25},
        {"userId": "u3", "firstName": "Hana", "age": 26},
    ])
    profiles = await _fetch_explore_profiles(sess, api)
    ids = {str(p.get("userId") or p.get("user_id")) for p in profiles}
    assert "u2" not in ids and "u3" in ids
    await store.close()


@pytest.mark.asyncio
async def test_no_repeat_interest_to_connected_person():
    from app.handlers.flow import send_interest

    store = await _store_with_user()
    await _connect(store)
    sess = await store.get(501)
    api = MagicMock(spec=BackendApiClient)
    api.create_connection_request = AsyncMock()
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=501, username="u", first_name="U")
    cb.answer = AsyncMock()
    with patch("app.handlers.flow._ensure_backend_session", AsyncMock(return_value=sess)):
        await send_interest(cb, store, api, "u2")
    api.create_connection_request.assert_not_called()
    assert "already connected" in cb.answer.call_args[0][0]
    await store.close()


@pytest.mark.asyncio
async def test_disconnect_removes_both_sides_and_notifies():
    from app.handlers.chat import cb_disconnect_confirm

    store = await _store_with_user()
    other = await store.get(777)
    other.access_token = "tok2"
    await store.save(other)
    await _connect(store)  # 501 -> u2 (tg 777)
    await remember_connection(store, 777, request_id="cr-1", user_id="u1", name="Abel",
                              telegram_username="abel", phone="", telegram_id=501)
    sess = await store.get(501)
    api = MagicMock(spec=BackendApiClient)
    api.disconnect_connection = AsyncMock(return_value={"success": True, "otherTelegramId": 777})
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=501, username="u", first_name="U")
    cb.data = "conn:disconnect_yes:cr-1"
    cb.message = MagicMock()
    cb.message.answer = AsyncMock()
    cb.bot = MagicMock()
    cb.bot.send_message = AsyncMock()
    cb.answer = AsyncMock()
    state = FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=501, user_id=501))
    with patch("app.handlers.chat.require_fayda_verified", AsyncMock(return_value=sess)):
        await cb_disconnect_confirm(cb, state, store, api)

    api.disconnect_connection.assert_awaited_once_with(sess, "cr-1")
    assert (await store.get(501)).connections == []
    assert (await store.get(777)).connections == []
    assert cb.bot.send_message.call_args.kwargs["chat_id"] == 777
    assert "Disconnected" in cb.message.answer.call_args[0][0]
    await store.close()


async def _disconnect_then(store, api):
    from app.handlers.chat import cb_disconnect_confirm

    other = await store.get(777)
    other.access_token = "tok2"
    await store.save(other)
    await _connect(store)
    await remember_connection(store, 777, request_id="cr-1", user_id="u1", name="Abel",
                              telegram_username="abel", phone="", telegram_id=501)
    sess = await store.get(501)
    api.disconnect_connection = AsyncMock(return_value={"success": True, "otherTelegramId": 777})
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=501, username="u", first_name="U")
    cb.data = "conn:disconnect_yes:cr-1"
    cb.message = MagicMock()
    cb.message.answer = AsyncMock()
    cb.bot = MagicMock()
    cb.bot.send_message = AsyncMock()
    cb.answer = AsyncMock()
    state = FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=501, user_id=501))
    with patch("app.handlers.chat.require_fayda_verified", AsyncMock(return_value=sess)):
        await cb_disconnect_confirm(cb, state, store, api)
    return cb, state


@pytest.mark.asyncio
async def test_undo_restores_connection_for_both_sides():
    from app.handlers.chat import cb_undo_disconnect

    store = await _store_with_user()
    api = MagicMock(spec=BackendApiClient)
    cb, state = await _disconnect_then(store, api)
    buttons = [b.callback_data for row in cb.message.answer.call_args.kwargs["reply_markup"].inline_keyboard for b in row]
    assert "conn:undo:cr-1" in buttons

    api.reconnect_connection = AsyncMock(return_value={"success": True, "otherTelegramId": 777})
    api.get_unlocked_connections = AsyncMock(side_effect=ApiError("down", 500))
    cb.data = "conn:undo:cr-1"
    cb.bot.send_message.reset_mock()
    await cb_undo_disconnect(cb, state, store, api)

    api.reconnect_connection.assert_awaited_once()
    assert [c["request_id"] for c in (await store.get(501)).connections] == ["cr-1"]
    assert [c["request_id"] for c in (await store.get(777)).connections] == ["cr-1"]
    assert (await store.get(501)).undo_connections == {}
    assert cb.bot.send_message.call_args.kwargs["chat_id"] == 777
    await store.close()


@pytest.mark.asyncio
async def test_undo_refused_after_ten_minutes():
    from app.handlers.chat import cb_undo_disconnect

    store = await _store_with_user()
    api = MagicMock(spec=BackendApiClient)
    cb, state = await _disconnect_then(store, api)
    sess = await store.get(501)
    sess.undo_connections["cr-1"]["at"] = "2000-01-01T00:00:00+00:00"
    await store.save(sess)
    api.reconnect_connection = AsyncMock()
    cb.data = "conn:undo:cr-1"
    await cb_undo_disconnect(cb, state, store, api)
    api.reconnect_connection.assert_not_called()
    assert "10 minutes" in cb.answer.call_args[0][0]
    assert (await store.get(501)).connections == []
    await store.close()


@pytest.mark.asyncio
async def test_old_accept_button_after_payment_changes_nothing():
    from app.handlers.matches import cb_conn_accept

    store = await _store_with_user()
    sess = await store.get(501)
    api = MagicMock(spec=BackendApiClient)
    api.respond_connection_request = AsyncMock(
        side_effect=ApiError("answered", 409, "ALREADY_ANSWERED", {"currentStatus": "PAID"})
    )
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=501, username="u", first_name="U")
    cb.data = "conn:accept:cr-1"
    cb.message = MagicMock()
    cb.message.answer = AsyncMock()
    cb.answer = AsyncMock()
    with patch("app.handlers.matches.notify_interest_accepted", AsyncMock()) as notify:
        await cb_conn_accept(cb, store, api)
    notify.assert_not_called()  # the sender is NOT asked to pay again
    assert "already connected" in cb.answer.call_args[0][0]
    cb.message.answer.assert_not_called()
    await store.close()
