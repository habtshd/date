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


@pytest.mark.asyncio
async def test_deleting_account_removes_them_from_the_other_persons_connections():
    from app.handlers.chat import delete_account_everywhere

    store = await _store_with_user()
    await _connect(store)  # 501 <-> 777 (cr-1)
    await remember_connection(store, 777, request_id="cr-1", user_id="u1", name="Abel",
                              telegram_username="abel", phone="+251900000001", telegram_id=501)
    sess = await store.get(501)
    api = MagicMock(spec=BackendApiClient)
    api.delete_account = AsyncMock(return_value={"success": True, "affected": [
        {"requestId": "cr-1", "otherTelegramId": "777", "wasConnected": True}]})
    bot = MagicMock()
    bot.send_message = AsyncMock()
    await delete_account_everywhere(bot, store, api, sess)

    assert (await store.get(777)).connections == []  # phone/username gone from their list
    assert bot.send_message.await_count == 1  # one note, not one per source
    assert bot.send_message.call_args.kwargs["chat_id"] == 777
    await store.close()


@pytest.mark.asyncio
async def test_payment_screen_refuses_when_already_connected():
    from app.handlers import matches

    store = await _store_with_user()
    await _connect(store, other_user="u2", req="cr-old")
    sess = await store.get(501)
    api = MagicMock(spec=BackendApiClient)
    api.get_sent_connection_requests = AsyncMock(
        return_value=[{"id": "cr-new", "status": "ACCEPTED", "receiverId": "u2"}]
    )
    state = MagicMock()
    state.set_state = AsyncMock()
    state.update_data = AsyncMock()
    cb = MagicMock()
    cb.data = "conn:pay:cr-new"
    cb.message = MagicMock()
    cb.message.answer = AsyncMock()
    cb.answer = AsyncMock()
    with patch.object(matches, "ensure_user_ready", AsyncMock(return_value=sess)):
        await matches.cb_conn_payment_screen(cb, state, store, api)
    state.set_state.assert_not_awaited()  # no payment screen
    assert "already connected" in cb.answer.call_args.args[0]
    await store.close()


@pytest.mark.asyncio
async def test_live_update_listener_gives_up_when_backend_has_no_socket():
    from app import ws_listener

    store = await _store_with_user()
    mgr = ws_listener.WebSocketManager("ws://nowhere/ws", store, enabled=True)
    mgr.attach_bot(MagicMock())
    attempts = []

    def failing_connect(*args, **kwargs):
        attempts.append(1)
        raise OSError("no socket here")

    with patch.object(ws_listener.websockets, "connect", failing_connect), patch.object(
        ws_listener.asyncio, "sleep", AsyncMock()
    ):
        await mgr._listen_loop(501)  # returns instead of retrying forever
    assert len(attempts) == ws_listener.WebSocketManager.MAX_FAILED_CONNECTS
    await store.close()


def test_connections_amharic_labels():
    from app.handlers.chat import _connections_text, _connections_keyboard

    entries = [{"name": "Selam", "request_id": "cr-1", "telegram_username": "selam"}]
    assert "ግንኙነቶቼ" in _connections_text(entries, "am")
    buttons = [b.text for row in _connections_keyboard(entries, "am").inline_keyboard for b in row]
    assert any("ግንኙነት አቋርጥ" in b for b in buttons)
    assert "My Connections" in _connections_text(entries, "en")


def _cb(data, tg=501):
    cb = MagicMock()
    cb.data = data
    cb.from_user = SimpleNamespace(id=tg, username="u", first_name="U")
    cb.message = MagicMock()
    cb.message.answer = AsyncMock(return_value=cb.message)
    cb.answer = AsyncMock()
    cb.bot = MagicMock()
    cb.bot.send_message = AsyncMock()
    return cb


def _buttons(markup):
    return [(b.text, b.callback_data) for row in markup.inline_keyboard for b in row]


def _state(tg=501):
    return FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=tg, user_id=tg))


@pytest.mark.asyncio
async def test_only_payer_sees_disconnect():
    from app.handlers.chat import _connections_keyboard

    payer = [{"request_id": "cr-1", "user_id": "u2", "name": "Selam", "i_paid": True}]
    receiver = [{"request_id": "cr-1", "user_id": "u1", "name": "Abel", "i_paid": False}]
    assert ("Disconnect Selam", "conn:disconnect:cr-1") in _buttons(_connections_keyboard(payer))
    rec = _buttons(_connections_keyboard(receiver))
    assert not any(cd and cd.startswith("conn:disconnect") for _, cd in rec)
    assert ("Options for Abel", "conn:opts:cr-1") in rec


@pytest.mark.asyncio
async def test_receiver_disconnect_is_refused_with_safe_options():
    from app.handlers import chat

    store = await _store_with_user(tg_id=777, user_id="u2")
    await remember_connection(store, 777, request_id="cr-1", user_id="u1", name="Abel",
                              telegram_username="abel", phone="", telegram_id=501)  # i_paid unknown
    api = MagicMock(spec=BackendApiClient)
    api.disconnect_connection = AsyncMock(side_effect=ApiError(
        "This connection was started by the other person, so only they can end it.", 403, code="PAYER_ONLY"))
    cb = _cb("conn:disconnect_yes:cr-1", tg=777)
    sess = await store.get(777)
    with patch.object(chat, "require_fayda_verified", AsyncMock(return_value=sess)):
        await chat.cb_disconnect_confirm(cb, _state(777), store, api)
    text = cb.message.answer.call_args.args[0]
    assert "only they can end it" in text
    assert "150" not in text and "paid" not in text.lower()  # nothing about payment
    btns = _buttons(cb.message.answer.call_args.kwargs["reply_markup"])
    assert ("Hide", "conn:hide:cr-1") in btns and ("Block & Report", "conn:block:cr-1") in btns
    assert any(t == "Contact Support" for t, _ in btns)
    after = await store.get(777)
    assert after.connections[0]["i_paid"] is False  # still connected, now known
    # Asking again goes straight to the options, no "Are you sure?"
    cb2 = _cb("conn:disconnect:cr-1", tg=777)
    await chat.cb_disconnect_ask(cb2, store)
    assert "only they can end it" in cb2.message.answer.call_args.args[0]
    await store.close()


@pytest.mark.asyncio
async def test_hide_keeps_connection_but_removes_it_from_list():
    from app.connections import hide_connection

    store = await _store_with_user(tg_id=777, user_id="u2")
    await remember_connection(store, 777, request_id="cr-1", user_id="u1", name="Abel",
                              telegram_username="abel", phone="", telegram_id=501, i_paid=False)
    await hide_connection(store, 777, "cr-1")
    sess = await store.get(777)
    assert connected_user_ids(sess) == {"u1"}  # still hidden from Explore
    assert sess.connections[0]["hidden"] is True
    await store.close()


@pytest.mark.asyncio
async def test_block_and_report_ends_connection_for_both_and_starts_report():
    from app.handlers import chat
    from app.states import SafetyStates

    store = await _store_with_user(tg_id=777, user_id="u2")
    await remember_connection(store, 777, request_id="cr-1", user_id="u1", name="Abel",
                              telegram_username="abel", phone="", telegram_id=501, i_paid=False)
    await remember_connection(store, 501, request_id="cr-1", user_id="u2", name="Selam",
                              telegram_username="selam", phone="", telegram_id=777, i_paid=True)
    api = MagicMock(spec=BackendApiClient)
    api.block_user = AsyncMock(return_value={"success": True, "endedConnectionId": "cr-1"})
    cb = _cb("conn:block:cr-1", tg=777)
    state = _state(777)
    sess = await store.get(777)
    with patch.object(chat, "require_fayda_verified", AsyncMock(return_value=sess)):
        await chat.cb_block_connection(cb, state, store, api)
    api.block_user.assert_awaited_once()
    assert api.block_user.call_args.args[1] == "u1"
    assert (await store.get(777)).connections == []
    assert (await store.get(501)).connections == []
    assert await state.get_state() == SafetyStates.choosing_reason.state
    assert "Blocked" in cb.message.answer.call_args.args[0]
    notice = cb.bot.send_message.call_args.kwargs["text"]
    assert "blocked" not in notice.lower() and "report" not in notice.lower()
    await store.close()


async def _route(data: str, tg: int = 777):
    """Send a callback through the real Dispatcher + routers; report which handler ran."""
    from aiogram import Bot, Dispatcher
    from aiogram.types import CallbackQuery, Update, User

    from app.handlers import chat, matches, register_routers

    from app import handlers as handlers_pkg

    # Routers are module-level and can only have one parent: borrow them for this test.
    all_routers = [v for v in vars(handlers_pkg).values() if v.__class__.__name__ == "Router"]
    old_parents = {r: r._parent_router for r in all_routers}
    for r in all_routers:
        r._parent_router = None
    dp = Dispatcher()
    register_routers(dp)
    hit = []

    async def chat_guard(*a, **k):
        hit.append("chat.cb_block_connection")
        return None

    async def matches_guard(*a, **k):
        hit.append("matches.cb_conn_block")
        return None

    update = Update(
        update_id=1,
        callback_query=CallbackQuery(
            id="1", from_user=User(id=tg, is_bot=False, first_name="T"), chat_instance="ci", data=data
        ),
    )
    bot = Bot(token="42:TEST")
    with patch.object(chat, "require_fayda_verified", chat_guard), patch.object(
        matches, "ensure_user_ready", matches_guard
    ):
        try:
            await dp.feed_update(bot, update, store=MagicMock(), api=MagicMock(), settings=MagicMock())
        finally:
            for r, parent in old_parents.items():
                r._parent_router = parent
    await bot.session.close()
    return hit


@pytest.mark.asyncio
async def test_block_callbacks_reach_the_right_handler_through_routers():
    assert await _route("conn:block:cr-123") == ["chat.cb_block_connection"]
    assert await _route("conn:blockuser:u-55") == ["matches.cb_conn_block"]


@pytest.mark.asyncio
async def test_interest_card_block_button_uses_blockuser():
    from app.keyboards import connection_request_recipient_keyboard

    kb = connection_request_recipient_keyboard("cr-1", "u-55")
    cbs = [b.callback_data for row in kb.inline_keyboard for b in row]
    assert "conn:blockuser:u-55" in cbs and not any(c.startswith("conn:block:") for c in cbs)


@pytest.mark.asyncio
async def test_payer_is_told_about_credit_when_receiver_blocks():
    from app.handlers import chat

    store = await _store_with_user(tg_id=777, user_id="u2")
    await remember_connection(store, 777, request_id="cr-1", user_id="u1", name="Abel",
                              telegram_username="abel", phone="", telegram_id=501, i_paid=False)
    api = MagicMock(spec=BackendApiClient)
    api.block_user = AsyncMock(return_value={"success": True, "endedConnectionId": "cr-1",
                                             "payerId": "u1", "creditPending": True})
    cb = _cb("conn:block:cr-1", tg=777)
    sess = await store.get(777)
    with patch.object(chat, "require_fayda_verified", AsyncMock(return_value=sess)):
        await chat.cb_block_connection(cb, _state(777), store, api)
    sent = cb.bot.send_message.call_args.kwargs
    assert sent["chat_id"] == 501
    assert "ended by the other person" in sent["text"] and "free connection credit" in sent["text"]
    assert "blocked" not in sent["text"].lower()
    await store.close()


def test_block_notice_without_credit_and_in_amharic():
    from app.handlers.chat import block_notice_text

    assert "no longer active" in block_notice_text(False)
    assert "ነፃ የግንኙነት ክሬዲት" in block_notice_text(True, "am")


def test_credit_button_only_when_credits():
    from app.keyboards import connection_payment_keyboard

    none = [b.callback_data for row in connection_payment_keyboard("cr-1").inline_keyboard for b in row]
    assert "conn:paycredit:cr-1" not in none
    kb = connection_payment_keyboard("cr-1", credits=2)
    first = kb.inline_keyboard[0][0]
    assert first.callback_data == "conn:paycredit:cr-1" and "2 left" in first.text


@pytest.mark.asyncio
async def test_pay_with_credit_unlocks_without_receipt():
    from app.handlers import matches

    store = await _store_with_user()
    sess = await store.get(501)
    sess.connection_credits = 1
    await store.save(sess)
    api = MagicMock(spec=BackendApiClient)
    api.get_sent_connection_requests = AsyncMock(
        return_value=[{"id": "cr-9", "status": "ACCEPTED", "receiverId": "u2"}]
    )
    api.pay_connection_request = AsyncMock(return_value={
        "request": {"id": "cr-9", "senderId": "u1", "receiverId": "u2", "targetName": "Selam", "senderName": "Abel"},
        "unlockedContact": {"receiverTelegramUsername": "selam"},
    })
    cb = _cb("conn:paycredit:cr-9")
    cb.message.bot = cb.bot
    with patch.object(matches, "ensure_user_ready", AsyncMock(return_value=sess)):
        await matches.cb_conn_pay_with_credit(cb, _state(), store, api)
    kwargs = api.pay_connection_request.call_args.kwargs
    assert kwargs["use_credit"] is True
    text = cb.message.answer.call_args.args[0]
    assert "free connection credit" in text and "@selam" in text
    await store.close()
