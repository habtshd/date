"""Connection payment must be verified by an admin before contacts are shared."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from app.api_client import BackendApiClient
from app.config import Settings
from app.api_client import ApiError
from app.handlers.connections import (
    cb_admin_approve_payment,
    cb_admin_reject_payment,
    cb_conn_payment_method,
    cb_conn_payment_screen,
    msg_payment_reference,
    msg_telebirr_receipt,
    msg_telebirr_text_instead_of_qr,
)
from app.receipt_qr import parse_receipt_qr, read_receipt_qr
from app.keyboards import flow_main_menu_keyboard
from app.states import ConnectionPaymentStates
from app.storage import SessionStore


def _cbs(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row if b.callback_data]


def test_main_menu_has_chats_button() -> None:
    assert "flow:chats" in _cbs(flow_main_menu_keyboard(is_verified=True))


async def _logged_in(store: SessionStore, tg_id: int, user_id: str):
    sess = await store.get(tg_id)
    sess.access_token = f"tok-{tg_id}"
    sess.user_id = user_id
    sess.phone_number = "+251911000111"
    await store.save(sess)
    return sess


@pytest.mark.asyncio
async def test_payment_reference_is_submitted_for_review_not_unlocked() -> None:
    store = SessionStore(":memory:")
    await store.init()
    await _logged_in(store, 111, "usr-111")
    state = FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=111, user_id=111))

    api = MagicMock(spec=BackendApiClient)
    api.get_payment_accounts = AsyncMock(
        return_value={"amount": 150, "accounts": [{"bank": "Telebirr", "accountNumber": "0911223344", "accountName": "X"}]}
    )
    api.pay_connection_request = AsyncMock(
        return_value={
            "success": True,
            "status": "PAYMENT_PENDING",
            "request": {"id": "cr-1", "senderName": "Alice", "targetName": "Bob", "amountEtb": 150},
        }
    )

    # 1. Pay button opens the instructions and waits for a reference
    msg = MagicMock()
    msg.answer = AsyncMock(return_value=msg)
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=111, username="alice", first_name="Alice")
    cb.data = "conn:pay:cr-1"
    cb.message = msg
    cb.answer = AsyncMock()
    await cb_conn_payment_screen(cb, state, store, api)
    assert {"conn:paym:TELEBIRR:cr-1", "conn:paym:BANK:cr-1"} <= set(_cbs(msg.answer.await_args.kwargs["reply_markup"]))
    cb.data = "conn:paym:BANK:cr-1"
    await cb_conn_payment_method(cb, state, store, api)
    assert await state.get_state() == ConnectionPaymentStates.waiting_for_reference.state
    api.pay_connection_request.assert_not_called()

    # 2. User sends the transaction ID -> submitted, admins notified, nothing unlocked
    bot = MagicMock()
    bot.send_message = AsyncMock()
    bot.send_photo = AsyncMock()
    ref_msg = MagicMock()
    ref_msg.from_user = cb.from_user
    ref_msg.text = "FT24ABC123"
    ref_msg.bot = bot
    ref_msg.answer = AsyncMock(return_value=ref_msg)
    settings = Settings(admin_telegram_ids="999")
    await msg_payment_reference(ref_msg, state, store, api, settings)

    api.pay_connection_request.assert_awaited_once()
    assert api.pay_connection_request.await_args.kwargs["reference"] == "FT24ABC123"
    assert await state.get_state() is None
    admin_call = bot.send_message.await_args.kwargs
    assert admin_call["chat_id"] == 999
    assert "FT24ABC123" in admin_call["text"]
    assert {"connpay:ok:cr-1", "connpay:no:cr-1"} <= set(_cbs(admin_call["reply_markup"]))
    reply = ref_msg.answer.await_args.args[0]
    assert "verified" in reply.lower()
    assert "@" not in reply  # no contact before verification
    await store.close()


@pytest.mark.asyncio
async def test_admin_approve_sends_contacts_to_both_members() -> None:
    store = SessionStore(":memory:")
    await store.init()
    await _logged_in(store, 999, "admin")

    api = MagicMock(spec=BackendApiClient)
    api.verify_connection_payment = AsyncMock(
        return_value={
            "status": "PAID",
            "request": {"id": "cr-1", "senderTelegramId": "111", "receiverTelegramId": "222"},
            "senderContact": {"name": "Alice", "telegramId": "111", "telegramUsername": "alice", "phoneNumber": "+251911000111"},
            "receiverContact": {"name": "Bob", "telegramId": "222", "telegramUsername": "bob", "phoneNumber": "+251911000222"},
        }
    )
    bot = MagicMock()
    bot.send_message = AsyncMock()
    bot.send_contact = AsyncMock()
    bot.get_chat = AsyncMock(side_effect=lambda tg: SimpleNamespace(username={111: "alice", 222: "bob_new"}[tg]))

    admin_msg = MagicMock()
    admin_msg.photo = None
    admin_msg.html_text = "payment"
    admin_msg.edit_text = AsyncMock()
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=999, username="boss", first_name="Boss")
    cb.data = "connpay:ok:cr-1"
    cb.message = admin_msg
    cb.bot = bot
    cb.answer = AsyncMock()

    # Non-admin is refused
    await cb_admin_approve_payment(cb, store, api, Settings(admin_telegram_ids=""))
    api.verify_connection_payment.assert_not_called()

    await cb_admin_approve_payment(cb, store, api, Settings(admin_telegram_ids="999"))
    api.verify_connection_payment.assert_awaited_once()
    assert api.verify_connection_payment.await_args.args[2] == "APPROVE"

    sent = {c.kwargs["chat_id"]: c.kwargs["text"] for c in bot.send_message.await_args_list}
    assert "@bob_new" in sent[111] and "+251911000222" in sent[111]  # payer gets Bob's current username
    assert "@alice" in sent[222] and "+251911000111" in sent[222]
    contacts = {c.kwargs["chat_id"]: c.kwargs["phone_number"] for c in bot.send_contact.await_args_list}
    assert contacts == {111: "+251911000222", 222: "+251911000111"}
    await store.close()


@pytest.mark.asyncio
async def test_admin_reject_asks_payer_to_resend() -> None:
    store = SessionStore(":memory:")
    await store.init()
    api = MagicMock(spec=BackendApiClient)
    api.verify_connection_payment = AsyncMock(
        return_value={
            "status": "ACCEPTED",
            "rejected": True,
            "request": {"id": "cr-1", "senderTelegramId": "111", "paymentReference": "BAD1"},
            "senderContact": {"telegramId": "111"},
        }
    )
    bot = MagicMock()
    bot.send_message = AsyncMock()
    admin_msg = MagicMock()
    admin_msg.photo = None
    admin_msg.html_text = "payment"
    admin_msg.edit_text = AsyncMock()
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=999, username="boss", first_name="Boss")
    cb.data = "connpay:no:cr-1"
    cb.message = admin_msg
    cb.bot = bot
    cb.answer = AsyncMock()

    await cb_admin_reject_payment(cb, store, api, Settings(admin_telegram_ids="999"))
    call = bot.send_message.await_args.kwargs
    assert call["chat_id"] == 111
    assert "BAD1" in call["text"]
    assert "conn:pay:cr-1" in _cbs(call["reply_markup"])
    await store.close()


# ---------------------------------------------------------------------------
# Telebirr receipts must carry a QR code
# ---------------------------------------------------------------------------


def _qr_png(text: str, with_qr: bool = True) -> bytes:
    import io

    import qrcode
    from PIL import Image, ImageDraw

    canvas = Image.new("RGB", (720, 1280), "white")
    ImageDraw.Draw(canvas).text((40, 60), "telebirr  Transaction successful  150.00 ETB", fill="black")
    if with_qr:
        canvas.paste(qrcode.make(text).convert("RGB").resize((400, 400)), (160, 600))
    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()


def test_parse_receipt_qr_variants() -> None:
    assert parse_receipt_qr("https://transactioninfo.ethiotelecom.et/receipt/CHL3K8F2TQ").transaction_id == "CHL3K8F2TQ"
    assert parse_receipt_qr("https://transactioninfo.ethiotelecom.et/receipt/chl3k8f2tq").provider == "TELEBIRR"
    assert parse_receipt_qr("CHL3K8F2TQ").provider == "TELEBIRR"
    cbe = parse_receipt_qr("https://apps.cbe.com.et:100/?id=FT24123ABCDE12345678")
    assert cbe.provider == "CBE" and cbe.transaction_id == "FT24123ABCDE12345678"
    assert parse_receipt_qr("hello world").provider == "UNKNOWN"


def test_read_receipt_qr_from_screenshot() -> None:
    found, _ = read_receipt_qr(_qr_png("https://transactioninfo.ethiotelecom.et/receipt/CHL3K8F2TQ"))
    assert found is not None and found.provider == "TELEBIRR" and found.transaction_id == "CHL3K8F2TQ"
    missing, texts = read_receipt_qr(_qr_png("", with_qr=False))
    assert missing is None and texts == []


async def _telebirr_setup(png: bytes):
    store = SessionStore(":memory:")
    await store.init()
    await _logged_in(store, 111, "usr-111")
    state = FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=111, user_id=111))
    await state.set_state(ConnectionPaymentStates.waiting_for_telebirr_receipt)
    await state.update_data(conn_pay_request_id="cr-1", conn_pay_method="TELEBIRR")

    async def _download(_path, destination):
        destination.write(png)

    bot = MagicMock()
    bot.get_file = AsyncMock(return_value=SimpleNamespace(file_path="photos/x.png"))
    bot.download_file = AsyncMock(side_effect=_download)
    bot.send_message = AsyncMock()
    bot.send_contact = AsyncMock()
    bot.get_chat = AsyncMock(side_effect=Exception("no chat"))
    msg = MagicMock()
    msg.from_user = SimpleNamespace(id=111, username="alice", first_name="Alice")
    msg.photo = [SimpleNamespace(file_id="file-1", file_unique_id="uniq-1")]
    msg.document = None
    msg.caption = None
    msg.bot = bot
    msg.answer = AsyncMock(return_value=msg)
    return store, state, bot, msg


@pytest.mark.asyncio
async def test_telebirr_screenshot_without_qr_is_refused() -> None:
    store, state, bot, msg = await _telebirr_setup(_qr_png("", with_qr=False))
    api = MagicMock(spec=BackendApiClient)
    api.pay_connection_request = AsyncMock()
    await msg_telebirr_receipt(msg, state, store, api, Settings())
    api.pay_connection_request.assert_not_called()
    assert "QR" in msg.answer.await_args.args[0]
    assert await state.get_state() == ConnectionPaymentStates.waiting_for_telebirr_receipt.state

    # Typing an ID instead of sending the QR screenshot is refused too
    msg.text = "CHL3K8F2TQ"
    await msg_telebirr_text_instead_of_qr(msg, store)
    api.pay_connection_request.assert_not_called()
    await store.close()


@pytest.mark.asyncio
async def test_telebirr_qr_verified_shares_contacts() -> None:
    store, state, bot, msg = await _telebirr_setup(_qr_png("https://transactioninfo.ethiotelecom.et/receipt/CHL3K8F2TQ"))
    api = MagicMock(spec=BackendApiClient)
    api.pay_connection_request = AsyncMock(
        return_value={
            "status": "PAID",
            "autoVerified": True,
            "receipt": {"amount": 150},
            "request": {"id": "cr-1", "senderTelegramId": "111", "receiverTelegramId": "222"},
            "senderContact": {"name": "Alice", "telegramId": "111", "telegramUsername": "alice", "phoneNumber": "+251911000111"},
            "receiverContact": {"name": "Bob", "telegramId": "222", "telegramUsername": "bob", "phoneNumber": "+251911000222"},
        }
    )
    await msg_telebirr_receipt(msg, state, store, api, Settings(admin_telegram_ids="999"))
    kwargs = api.pay_connection_request.await_args.kwargs
    assert kwargs["provider"] == "TELEBIRR" and kwargs["reference"] == "CHL3K8F2TQ"
    sent_to = {c.kwargs["chat_id"] for c in bot.send_message.await_args_list}
    assert sent_to == {111, 222}  # both members get the contact, admins are not bothered
    assert await state.get_state() is None
    await store.close()


@pytest.mark.asyncio
async def test_telebirr_amount_too_low_asks_again() -> None:
    store, state, bot, msg = await _telebirr_setup(_qr_png("https://transactioninfo.ethiotelecom.et/receipt/CHL3K8F2TQ"))
    api = MagicMock(spec=BackendApiClient)
    api.pay_connection_request = AsyncMock(
        side_effect=ApiError(
            "The receipt shows 50 ETB, but the fee is 150 ETB.", status_code=400, code="RECEIPT_AMOUNT_TOO_LOW"
        )
    )
    await msg_telebirr_receipt(msg, state, store, api, Settings(admin_telegram_ids="999"))
    assert "50 ETB" in msg.answer.await_args.args[0]
    bot.send_message.assert_not_called()
    assert await state.get_state() == ConnectionPaymentStates.waiting_for_telebirr_receipt.state
    await store.close()
