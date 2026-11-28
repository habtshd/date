"""Payment handlers: Chapa, Telebirr, CBE Birr, and Manual Bank Transfer."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..config import Settings
from ..formatters import normalize_ethiopian_phone
from ..keyboards import main_menu_keyboard
from ..states import PaymentStates
from ..storage import SessionStore
from .helpers import ensure_user_ready, handle_api_error

router = Router(name="payments")


def _unlock_success_keyboard(conversation_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💬 Open Unlocked Chat", callback_data=f"chat:open:{conversation_id}")]
        ]
    )


@router.callback_query(F.data.startswith("pay:method:"))
async def cb_select_payment_method(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return

    _, _, conversation_id, provider = callback.data.split(":", 3)
    await state.update_data(pay_conversation_id=conversation_id, pay_provider=provider)

    if provider == "MANUAL":
        accounts_data = await api.get_payment_accounts(session)
        amount = float(accounts_data.get("amount") or 150.0)
        accounts = accounts_data.get("accounts") or []
        lines = [
            f"🏦 <b>Manual Bank / Mobile Transfer ({amount:.0f} ETB)</b>\n",
            "Transfer to any official account below, then reply with your <b>Transaction Reference</b>:\n",
        ]
        for acc in accounts:
            bank = escape(str(acc.get("bank") or "Bank"))
            num = escape(str(acc.get("accountNumber") or ""))
            name = escape(str(acc.get("accountName") or ""))
            branch = escape(str(acc.get("branch") or ""))
            lines.append(f"• <b>{bank}</b>\n  Acc: <code>{num}</code>\n  Name: {name} ({branch})\n")
        lines.append("Reply with your <b>transaction reference</b> (e.g. <code>FT24091...</code>), or type <code>confirm</code>:")

        await state.set_state(PaymentStates.waiting_for_manual_ref)
        if callback.message:
            await callback.message.answer("\n".join(lines))
        await callback.answer()
        return

    default_phone = session.phone_number or "+251911223344"
    await state.set_state(PaymentStates.waiting_for_phone)
    if callback.message:
        await callback.message.answer(
            f"💳 <b>Pay 150 ETB via {escape(provider)}</b>\n\n"
            f"Enter your Ethiopian payment phone number or reply <code>ok</code> to use <code>{escape(default_phone)}</code>:"
        )
    await callback.answer()


@router.message(PaymentStates.waiting_for_phone, F.text)
async def process_payment_phone(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session:
        return

    raw = (message.text or "").strip()
    if raw.lower() in ("ok", "yes", "use", "same"):
        phone = session.phone_number or "+251911223344"
    else:
        phone = normalize_ethiopian_phone(raw, settings.default_country_code) or ""
        if not phone:
            await message.answer("⚠️ Invalid phone number. Try <code>+251911223344</code> or type <code>ok</code>.")
            return

    data = await state.get_data()
    conv_id = str(data.get("pay_conversation_id") or "")
    provider = str(data.get("pay_provider") or "CHAPA")
    await _complete_payment(message, state, store, api, session, conv_id, provider, phone=phone)


@router.message(PaymentStates.waiting_for_manual_ref, F.text)
async def process_manual_ref(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session:
        return
    raw = (message.text or "").strip()
    txn_ref = None if raw.lower() in ("confirm", "ok", "done") else raw
    data = await state.get_data()
    conv_id = str(data.get("pay_conversation_id") or "")
    await _complete_payment(
        message,
        state,
        store,
        api,
        session,
        conv_id,
        "MANUAL",
        phone=session.phone_number,
        txn_ref=txn_ref,
    )


async def _complete_payment(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session,
    conv_id: str,
    provider: str,
    phone: str | None = None,
    txn_ref: str | None = None,
) -> None:
    try:
        result = await api.create_payment(
            session,
            conversation_id=conv_id,
            provider=provider,
            phone_number=phone,
            transaction_ref=txn_ref,
        )
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return

    await state.clear()
    status = str(result.get("status") or "PENDING").upper()
    ref = escape(str(result.get("transactionRef") or result.get("paymentId") or ""))
    checkout_url = result.get("checkoutUrl")

    if status == "SUCCESS" or result.get("success") and not checkout_url or "mock" in str(checkout_url or ""):
        await message.answer(
            f"✅ <b>Payment Confirmed — Chat Unlocked!</b>\n\n"
            f"Amount: <b>150 ETB</b>\n"
            f"Provider: <b>{escape(provider)}</b>\n"
            f"Reference: <code>{ref}</code>",
            reply_markup=_unlock_success_keyboard(conv_id),
        )
        return

    await message.answer(
        f"💳 <b>Checkout Initialized</b>\n\n"
        f"Complete your 150 ETB payment here:\n{checkout_url}\n\n"
        f"Once paid, tap below to open your unlocked chat.",
        reply_markup=_unlock_success_keyboard(conv_id),
    )
    await message.answer("Menu restored.", reply_markup=main_menu_keyboard(session.is_verified))
