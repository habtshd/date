"""The connection unlock screen needs a receipt (screenshot or typed reference)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from app.api_client import ApiError, BackendApiClient
from app.handlers.matches import (
    cb_conn_pay_confirm_removed,
    cb_conn_payment_screen,
    conn_receipt_text,
)
from app.states import PaymentStates
from app.storage import SessionStore


async def _setup():
    store = SessionStore(":memory:")
    await store.init()
    sess = await store.get(501)
    sess.access_token = "tok"
    sess.user_id = "u1"
    sess.language = "en"
    await store.save(sess)
    state = FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=501, user_id=501))
    api = MagicMock(spec=BackendApiClient)
    api.pay_connection_request = AsyncMock(
        return_value={"unlockedContact": {"receiverTelegramUsername": "selam", "receiverPhone": "+251900000000"}}
    )
    return store, state, api


def _message(text: str):
    msg = MagicMock()
    msg.text = text
    msg.from_user = SimpleNamespace(id=501, username="u", first_name="U")
    msg.answer = AsyncMock(return_value=msg)
    return msg


async def _open_payment_screen(store, state, api):
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=501, username="u", first_name="U")
    cb.data = "conn:pay:cr-1"
    cb.message = _message("")
    cb.answer = AsyncMock()
    await cb_conn_payment_screen(cb, state, store, api)
    buttons = [b.callback_data for row in cb.message.answer.call_args.kwargs["reply_markup"].inline_keyboard for b in row]
    return buttons


@pytest.mark.asyncio
async def test_payment_screen_has_no_unlock_without_receipt_button():
    store, state, api = await _setup()
    buttons = await _open_payment_screen(store, state, api)
    assert buttons == ["conn:cancel_pay:cr-1"]
    assert await state.get_state() == PaymentStates.waiting_for_conn_receipt.state
    await store.close()


@pytest.mark.asyncio
async def test_old_unlock_button_asks_for_receipt():
    cb = MagicMock()
    cb.answer = AsyncMock()
    await cb_conn_pay_confirm_removed(cb)
    assert "receipt" in cb.answer.call_args[0][0]


@pytest.mark.asyncio
async def test_text_without_reference_is_refused():
    store, state, api = await _setup()
    await _open_payment_screen(store, state, api)
    msg = _message("done")
    await conn_receipt_text(msg, state, store, api)
    api.pay_connection_request.assert_not_called()
    assert "Receipt Required" in msg.answer.call_args[0][0]
    assert await state.get_state() == PaymentStates.waiting_for_conn_receipt.state
    await store.close()


@pytest.mark.asyncio
async def test_typed_reference_unlocks_connection():
    store, state, api = await _setup()
    await _open_payment_screen(store, state, api)
    msg = _message("FT25123ABCDE")
    await conn_receipt_text(msg, state, store, api)
    api.pay_connection_request.assert_awaited_once()
    assert api.pay_connection_request.call_args.kwargs["reference"] == "FT25123ABCDE"
    assert "unlocked" in msg.answer.call_args[0][0]
    assert await state.get_state() is None
    await store.close()


@pytest.mark.asyncio
async def test_used_receipt_keeps_user_on_receipt_step():
    store, state, api = await _setup()
    await _open_payment_screen(store, state, api)
    api.pay_connection_request.side_effect = ApiError(
        "This receipt has already been used for another payment.", status_code=409, code="RECEIPT_ALREADY_USED"
    )
    msg = _message("FT25123ABCDE")
    await conn_receipt_text(msg, state, store, api)
    assert "Receipt Not Accepted" in msg.answer.call_args[0][0]
    assert await state.get_state() == PaymentStates.waiting_for_conn_receipt.state
    await store.close()
