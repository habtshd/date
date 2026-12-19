"""Payment handlers: Chapa, Telebirr, CBE Birr, and Manual Bank Transfer.

Manual transfers can be confirmed with a receipt screenshot from any Ethiopian bank or
wallet (CBE, Bank of Abyssinia, Telebirr, Awash, Dashen, ...): the bot reads the QR code
on the receipt to get the transaction reference.
"""

from __future__ import annotations

import asyncio
import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..config import Settings
from ..constants import EFFECT_CONFETTI
from ..formatters import normalize_ethiopian_phone, pe
from ..keyboards import back_to_menu_row, ibtn, manual_accounts_keyboard
from ..receipt_qr import ReceiptQrError, clean_typed_reference, decode_receipt_qr_from_image
from ..states import PaymentStates
from ..storage import SessionStore
from .helpers import ensure_user_ready, handle_api_error, rich_answer

logger = logging.getLogger(__name__)

router = Router(name="payments")


def _unlock_success_keyboard(conversation_id: str, ref: str) -> InlineKeyboardMarkup:
    rows = [
        [ibtn("Open Unlocked Chat", f"chat:open:{conversation_id}", emoji="💬", style="success")],
    ]
    if ref:
        rows.append([ibtn(f"Copy Receipt ({ref})", copy_text=ref, emoji="💰", style="primary")])
    rows.append(back_to_menu_row())
    return InlineKeyboardMarkup(inline_keyboard=rows)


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
        acc_lines: list[str] = []
        for acc in accounts:
            bank = escape(str(acc.get("bank") or "Bank"))
            num = escape(str(acc.get("accountNumber") or ""))
            name = escape(str(acc.get("accountName") or ""))
            branch = escape(str(acc.get("branch") or ""))
            acc_lines.append(f"• <b>{bank}</b>\n  Acc: <code>{num}</code> — {name} ({branch})")

        await state.set_state(PaymentStates.waiting_for_manual_ref)
        if callback.message:
            await rich_answer(
                callback.message,
                f"{pe('🏦')} <b>Manual Bank / Mobile Transfer ({amount:.0f} ETB)</b>\n\n"
                f"<blockquote expandable>" + "\n".join(acc_lines) + "</blockquote>\n\n"
                "Pay from <b>any Ethiopian bank or wallet app</b> — CBE, Bank of Abyssinia, "
                "Telebirr, Awash, Dashen and others.\n\n"
                f"{pe('🧾')} Then send a <b>screenshot of your receipt</b> (the bot reads its QR code), "
                "or type your <b>Transaction Reference</b>.\n"
                "ከማንኛውም ባንክ ወይም ቴሌብር ከከፈሉ በኋላ የደረሰኙን ፎቶ (QR ያለበትን) ይላኩ።",
                reply_markup=manual_accounts_keyboard(accounts),
            )
        await callback.answer()
        return

    default_phone = session.phone_number or "+251911223344"
    await state.set_state(PaymentStates.waiting_for_phone)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('💰')} <b>Pay 150 ETB via {escape(provider)}</b>\n\n"
            f"<blockquote>Send your Ethiopian payment phone number, or tap below to pay with "
            f"<code>{escape(default_phone)}</code>:</blockquote>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn(f"Use {default_phone}", "pay:use_saved_phone", emoji="✅", style="success")],
                    [ibtn("Cancel", "nav:chats", emoji="❌", style="danger")],
                ]
            ),
        )
    await callback.answer()


@router.callback_query(PaymentStates.waiting_for_phone, F.data == "pay:use_saved_phone")
async def cb_use_saved_phone(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    data = await state.get_data()
    conv_id = str(data.get("pay_conversation_id") or "")
    provider = str(data.get("pay_provider") or "CHAPA")
    phone = session.phone_number or "+251911223344"
    await _complete_payment(callback.message, state, store, api, session, conv_id, provider, phone=phone)
    await callback.answer("Processing...")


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
            await message.answer("⚠️ Invalid phone number. Try <code>+251911223344</code>.")
            return

    data = await state.get_data()
    conv_id = str(data.get("pay_conversation_id") or "")
    provider = str(data.get("pay_provider") or "CHAPA")
    await _complete_payment(message, state, store, api, session, conv_id, provider, phone=phone)


@router.callback_query(F.data == "pay:manual_quick")
async def cb_manual_quick_removed(callback: CallbackQuery) -> None:
    """Old 'Confirm Payment Now' buttons still in chats: a receipt is now required."""
    await callback.answer(
        "Please send a screenshot of your payment receipt, or type the transaction reference.",
        show_alert=True,
    )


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
    txn_ref = clean_typed_reference(message.text or "")
    if not txn_ref:
        await rich_answer(
            message,
            f"{pe('🧾')} <b>Receipt Required</b>\n\n"
            "<blockquote>Send a <b>screenshot of your payment receipt</b> (the bot reads its QR code), "
            "or type the <b>transaction reference</b> from it, e.g. <code>FT25123ABCDE</code>.\n"
            "እባክዎ የክፍያ ደረሰኝዎን ፎቶ ወይም የግብይት ቁጥሩን ይላኩ።</blockquote>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("Cancel", "nav:chats", emoji="❌", style="danger")]]
            ),
        )
        return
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


async def _handle_receipt_image(
    message: Message,
    state: FSMContext,
    bot: Bot,
    store: SessionStore,
    api: BackendApiClient,
    file_id: str,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session:
        return

    file = await bot.get_file(file_id)
    buf = await bot.download_file(file.file_path)
    image_bytes = buf.read()
    try:
        receipt = await asyncio.to_thread(decode_receipt_qr_from_image, image_bytes)
    except ReceiptQrError as exc:
        logger.warning("Receipt QR scan failed: %s", exc)
        await rich_answer(
            message,
            f"❌ <b>Could Not Read Your Receipt</b>\n\n<blockquote>{escape(str(exc))}</blockquote>\n\n"
            "Send a clearer screenshot (or send it as a File), or type the transaction reference.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("Cancel", "nav:chats", emoji="❌", style="danger")]]
            ),
        )
        return
    finally:
        del image_bytes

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
        txn_ref=receipt.reference,
        receipt_bank=receipt.bank,
        receipt_url=receipt.url,
    )


@router.message(PaymentStates.waiting_for_manual_ref, F.photo)
async def process_manual_receipt_photo(
    message: Message,
    state: FSMContext,
    bot: Bot,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if not message.photo:
        return
    await _handle_receipt_image(message, state, bot, store, api, message.photo[-1].file_id)


@router.message(PaymentStates.waiting_for_manual_ref, F.document)
async def process_manual_receipt_document(
    message: Message,
    state: FSMContext,
    bot: Bot,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if not message.document:
        return
    if not (message.document.mime_type or "").lower().startswith("image/"):
        await message.answer("⚠️ Please send the receipt as a photo or image (JPG/PNG).")
        return
    await _handle_receipt_image(message, state, bot, store, api, message.document.file_id)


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
    receipt_bank: str | None = None,
    receipt_url: str | None = None,
) -> None:
    try:
        result = await api.create_payment(
            session,
            conversation_id=conv_id,
            provider=provider,
            phone_number=phone,
            transaction_ref=txn_ref,
            receipt_bank=receipt_bank,
            receipt_url=receipt_url,
        )
    except ApiError as exc:
        if exc.code == "RECEIPT_ALREADY_USED":
            # Stay on the receipt step so the user can send the right receipt.
            await rich_answer(
                message,
                f"{pe('⚠️')} <b>Receipt Already Used</b>\n\n"
                "<blockquote>This receipt was already used for another payment. "
                "Please send the receipt for <b>this</b> 150 ETB payment.\n"
                "ይህ ደረሰኝ ቀደም ብሎ ጥቅም ላይ ውሏል። እባክዎ የዚህን ክፍያ ደረሰኝ ይላኩ።</blockquote>",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[[ibtn("Cancel", "nav:chats", emoji="❌", style="danger")]]
                ),
            )
            return
        await handle_api_error(message, exc, store, state)
        return

    await state.clear()
    status = str(result.get("status") or "PENDING").upper()
    raw_ref = str(result.get("transactionRef") or result.get("paymentId") or "")
    ref = escape(raw_ref)
    checkout_url = result.get("checkoutUrl")

    if status == "SUCCESS" or (result.get("success") and (not checkout_url or "mock" in str(checkout_url))):
        await rich_answer(
            message,
            f"{pe('🎉')} <b>Payment Confirmed — Chat Unlocked!</b>\n\n"
            "<blockquote>"
            "Amount: <b>150 ETB</b>\n"
            f"Provider: <b>{escape(provider)}</b>\n"
            + (f"Paid via: <b>{escape(receipt_bank)}</b>\n" if receipt_bank else "")
            + f"Reference: <code>{ref}</code>"
            "</blockquote>",
            reply_markup=_unlock_success_keyboard(conv_id, raw_ref),
            message_effect_id=EFFECT_CONFETTI,
        )
        return

    await rich_answer(
        message,
        f"{pe('💰')} <b>Checkout Initialized</b>\n\n"
        f"<blockquote>Complete your 150 ETB payment using the link below, then tap Open Unlocked Chat.</blockquote>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Pay on Chapa", url=str(checkout_url), emoji="💰", style="success")],
                [ibtn("Open Unlocked Chat", f"chat:open:{conv_id}", emoji="💬", style="primary")],
            ]
        ),
    )
