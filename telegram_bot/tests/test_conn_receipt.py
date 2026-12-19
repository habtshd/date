"""The connection unlock screen needs a receipt (screenshot or typed reference)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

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
from app.receipt_verify import ReceiptDetails, VerificationResult
from app.states import PaymentStates
from app.storage import SessionStore


_VERIFIED = VerificationResult(
    True,
    "Payment verified.",
    ReceiptDetails(source="Bank of Abyssinia", reference="FT25123ABCDE", receiver_account="257237327", amount=150.0),
    {"id": "boa", "bank": "Bank of Abyssinia (BOA)", "accountNumber": "257237327"},
)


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
    api.get_sent_connection_requests = AsyncMock(return_value=[{"id": "cr-1", "status": "ACCEPTED"}])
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
    buttons = [
        b.callback_data
        for row in cb.message.answer.call_args.kwargs["reply_markup"].inline_keyboard
        for b in row
        if b.callback_data
    ]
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
    with patch("app.handlers.matches.verify_receipt", AsyncMock(return_value=_VERIFIED)):
        await conn_receipt_text(msg, state, store, api)
    api.pay_connection_request.assert_awaited_once()
    assert api.pay_connection_request.call_args.kwargs["reference"] == "FT25123ABCDE"
    text = msg.answer.call_args[0][0]
    assert "here is their contact" in text and "@selam" in text and "+251900000000" in text
    buttons = [b for row in msg.answer.call_args.kwargs["reply_markup"].inline_keyboard for b in row]
    assert not any((b.callback_data or "").startswith("chat:open") for b in buttons)
    assert any(b.url == "https://t.me/selam" for b in buttons)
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
    with patch("app.handlers.matches.verify_receipt", AsyncMock(return_value=_VERIFIED)):
        await conn_receipt_text(msg, state, store, api)
    assert "Receipt Not Accepted" in msg.answer.call_args[0][0]
    assert await state.get_state() == PaymentStates.waiting_for_conn_receipt.state
    await store.close()


async def _tap_continue_to_payment(store, state, api):
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=501, username="u", first_name="U")
    cb.data = "conn:pay:cr-1"
    cb.message = _message("")
    cb.answer = AsyncMock()
    await cb_conn_payment_screen(cb, state, store, api)
    return cb


@pytest.mark.asyncio
async def test_no_payment_before_interest_is_accepted():
    store, state, api = await _setup()
    api.get_sent_connection_requests.return_value = [{"id": "cr-1", "status": "PENDING"}]
    cb = await _tap_continue_to_payment(store, state, api)
    cb.message.answer.assert_not_called()
    assert "after they accept" in cb.answer.call_args[0][0]
    assert await state.get_state() is None
    await store.close()


@pytest.mark.asyncio
async def test_only_the_interest_sender_pays():
    store, state, api = await _setup()
    api.get_sent_connection_requests.return_value = []  # e.g. the recipient tapping
    cb = await _tap_continue_to_payment(store, state, api)
    cb.message.answer.assert_not_called()
    assert "sent the interest" in cb.answer.call_args[0][0]
    assert await state.get_state() is None
    await store.close()


@pytest.mark.asyncio
async def test_like_button_sends_free_interest_not_a_payment():
    from unittest.mock import patch

    from app.handlers.discovery import cb_like_profile

    store, state, api = await _setup()
    sess = await store.get(501)
    sess.verification_status = "VERIFIED"
    await store.save(sess)
    api.like_user = AsyncMock()

    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=501, username="u", first_name="U")
    cb.data = "disc:like:u2"
    cb.message = _message("")
    cb.answer = AsyncMock()
    with patch("app.handlers.discovery.require_fayda_verified", AsyncMock(return_value=sess)), patch(
        "app.handlers.flow.send_interest", AsyncMock()
    ) as send_interest, patch("app.handlers.discovery.show_current_profile", AsyncMock()):
        await cb_like_profile(cb, store, api)

    send_interest.assert_awaited_once_with(cb, store, api, "u2")
    api.like_user.assert_not_called()
    for call in cb.message.answer.call_args_list:
        assert "150 ETB" not in str(call) and "Match" not in str(call)
    await store.close()


@pytest.mark.asyncio
async def test_unverified_receipt_shows_support_and_does_not_unlock():
    store, state, api = await _setup()
    await _open_payment_screen(store, state, api)
    failed = VerificationResult(False, "The amount paid is 100.00 ETB, but the fee is exactly 150 ETB.")
    msg = _message("FT25123ABCDE")
    with patch("app.handlers.matches.verify_receipt", AsyncMock(return_value=failed)):
        await conn_receipt_text(msg, state, store, api)
    api.pay_connection_request.assert_not_called()
    text = msg.answer.call_args[0][0]
    assert "Payment Not Verified" in text and "100.00 ETB" in text and "@habtemariamD" in text
    assert await state.get_state() == PaymentStates.waiting_for_conn_receipt.state
    await store.close()


@pytest.mark.asyncio
async def test_other_person_gets_payer_contact():
    store, state, api = await _setup()
    sess = await store.get(501)
    sess.phone_number = "+251911000111"
    await store.save(sess)
    api.pay_connection_request.return_value = {
        "request": {"id": "cr-1", "senderId": "u1", "receiverId": "u2", "receiverTelegramId": 777,
                    "senderName": "Abel", "targetName": "Selam"},
        "unlockedContact": {
            "senderTelegramUsername": "abel_et", "senderPhone": "+251911000111",
            "receiverTelegramUsername": "selam", "receiverPhone": "+251900000000",
        },
    }
    await _open_payment_screen(store, state, api)
    msg = _message("FT25123ABCDE")
    msg.bot = MagicMock()
    msg.bot.send_message = AsyncMock()
    with patch("app.handlers.matches.verify_receipt", AsyncMock(return_value=_VERIFIED)):
        await conn_receipt_text(msg, state, store, api)

    payer_text = msg.answer.call_args[0][0]
    assert "Selam" in payer_text and "@selam" in payer_text
    payer = await store.get(501)
    receiver = await store.get(777)
    assert [c["user_id"] for c in payer.connections] == ["u2"]
    assert [c["user_id"] for c in receiver.connections] == ["u1"]
    sent = msg.bot.send_message.call_args.kwargs
    assert sent["chat_id"] == 777
    assert "Abel" in sent["text"] and "@abel_et" in sent["text"] and "+251911000111" in sent["text"]
    # The person who accepted is told the sender paid, chat is open, and to check their DMs.
    assert "Abel paid" in sent["text"] and "Check your Telegram DMs" in sent["text"]
    assert "private chat" in sent["text"]
    # The payer is told the same and that the other person was told to check their DMs.
    assert "Payment verified" in payer_text and "check their DMs" in payer_text
    await store.close()


@pytest.mark.asyncio
async def test_paid_notice_uses_receivers_language():
    store, state, api = await _setup()
    receiver = await store.get(777)
    receiver.language = "am"
    await store.save(receiver)
    api.pay_connection_request.return_value = {
        "request": {"id": "cr-1", "senderId": "u1", "receiverId": "u2", "receiverTelegramId": 777,
                    "senderName": "Abel", "targetName": "Selam"},
        "unlockedContact": {"senderTelegramUsername": "abel_et", "receiverTelegramUsername": "selam"},
    }
    await _open_payment_screen(store, state, api)
    msg = _message("FT25123ABCDE")
    msg.bot = MagicMock()
    msg.bot.send_message = AsyncMock()
    with patch("app.handlers.matches.verify_receipt", AsyncMock(return_value=_VERIFIED)):
        await conn_receipt_text(msg, state, store, api)
    sent = msg.bot.send_message.call_args.kwargs["text"]
    assert "Abel ክፍያ ፈጽሟል" in sent and "DM ዎን ይመልከቱ" in sent
    await store.close()


@pytest.mark.asyncio
async def test_old_chat_buttons_show_contacts_instead():
    from app.handlers.chat import cb_connections

    store, state, api = await _setup()
    sess = await store.get(501)
    sess.verification_status = "VERIFIED"
    await store.save(sess)
    api.get_unlocked_connections = AsyncMock(return_value=[
        {"otherUserName": "Selam", "otherContact": {"telegramUsername": "selam", "phoneNumber": "+251900000000"}}
    ])
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=501, username="u", first_name="U")
    cb.data = "chat:open:conv-cr-1"
    cb.message = _message("")
    cb.answer = AsyncMock()
    with patch("app.handlers.chat.require_fayda_verified", AsyncMock(return_value=sess)):
        await cb_connections(cb, state, store, api)
    text = cb.message.answer.call_args[0][0]
    assert "My Connections" in text and "@selam" in text and "+251900000000" in text
    await store.close()
