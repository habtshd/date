"""Chats screen, connection payments, admin payment verification and contact delivery.

Flow:
1. A member sends interest; the other member accepts it.
2. The sender pays 150 ETB and sends the transaction reference (or a receipt
   screenshot) to the bot. The backend stores it as PAYMENT_PENDING; nothing
   is unlocked yet.
3. An admin gets the payment in Telegram and taps Approve or Reject.
4. On Approve the bot sends each member the other's Telegram username and
   phone number, and they continue chatting directly in Telegram.
"""

from __future__ import annotations

import logging
from html import escape
from typing import Any, Optional

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..config import Settings
from ..constants import tr_label
from ..formatters import pe
from ..keyboards import ibtn
from ..states import ConnectionPaymentStates
from ..storage import SessionStore, UserSession
from .helpers import ensure_user_ready, handle_api_error, rich_answer, send_bot_message_safe

logger = logging.getLogger(__name__)

router = Router(name="connections")

CONNECTION_FEE_ETB = 150


def _is_am(lang: str) -> bool:
    return lang == "am"


def _home_row(lang: str) -> list[InlineKeyboardButton]:
    return [ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary")]


def _as_tg_id(value: Any) -> int:
    raw = str(value or "").strip()
    if raw.isdigit():
        return int(raw)
    if raw.startswith("usr-tg-") and raw[7:].isdigit():
        return int(raw[7:])
    return 0


def _bot_of(event: Any) -> Any:
    bot = getattr(event, "bot", None)
    if bot is None and getattr(event, "message", None) is not None:
        bot = getattr(event.message, "bot", None)
    return bot


# =============================================================================
# Contact delivery (after the payment is verified)
# =============================================================================


async def _fresh_username(bot: Any, card: dict[str, Any]) -> str:
    """Prefer the member's current Telegram username (it can change after signup)."""
    tg_id = _as_tg_id(card.get("telegramId")) or _as_tg_id(card.get("userId"))
    if bot is not None and tg_id:
        try:
            chat = await bot.get_chat(tg_id)
            username = getattr(chat, "username", None)
            if username:
                return str(username)
        except Exception as exc:
            logger.debug("get_chat(%s) failed: %s", tg_id, exc)
    return str(card.get("telegramUsername") or "").lstrip("@")


def format_contact_message(card: dict[str, Any], username: str, lang: str) -> str:
    name = escape(str(card.get("name") or "Member"))
    phone = str(card.get("phoneNumber") or "")
    tg_id = _as_tg_id(card.get("telegramId")) or _as_tg_id(card.get("userId"))

    if username:
        tg_line = f"@{escape(username)}"
    elif tg_id:
        tg_line = f'<a href="tg://user?id={tg_id}">{name}</a>'
    else:
        tg_line = "—"
    phone_line = f"<code>{escape(phone)}</code>" if phone else "—"

    if _is_am(lang):
        return (
            f"{pe('🎉')} <b>ክፍያዎ ተረጋግጧል — ግንኙነቱ ተከፍቷል!</b>\n\n"
            f"የ<b>{name}</b> መገናኛ መረጃ፦\n"
            f"• <b>Telegram:</b> {tg_line}\n"
            f"• <b>ስልክ:</b> {phone_line}\n\n"
            "<blockquote>አሁን በቀጥታ በTelegram መወያየት ይችላሉ። መልካም ውይይት!</blockquote>"
        )
    return (
        f"{pe('🎉')} <b>Payment verified — you are connected!</b>\n\n"
        f"Contact details for <b>{name}</b>:\n"
        f"• <b>Telegram:</b> {tg_line}\n"
        f"• <b>Phone:</b> {phone_line}\n\n"
        "<blockquote>You can now chat directly in Telegram. Enjoy the conversation!</blockquote>"
    )


def contact_keyboard(card: dict[str, Any], username: str, lang: str) -> InlineKeyboardMarkup:
    name = str(card.get("name") or "Member")
    rows: list[list[InlineKeyboardButton]] = []
    if username:
        label = f"{name} — Telegram" if not _is_am(lang) else f"{name}ን በTelegram ያናግሩ"
        rows.append([ibtn(label, url=f"https://t.me/{username}", emoji="💬", style="success")])
    phone = str(card.get("phoneNumber") or "")
    if phone:
        rows.append([ibtn(phone, copy_text=phone, emoji="📞", style="primary")])
    rows.append(
        [
            ibtn(tr_label("Chats", lang), "flow:chats", emoji="💬"),
            ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _send_contact_to(
    bot: Any,
    store: SessionStore,
    to_tg_id: int,
    card: dict[str, Any],
) -> bool:
    if bot is None or not to_tg_id:
        return False
    lang = (await store.get(to_tg_id)).language or "en"
    username = await _fresh_username(bot, card)
    sent = await send_bot_message_safe(
        bot,
        to_tg_id,
        format_contact_message(card, username, lang),
        reply_markup=contact_keyboard(card, username, lang),
    )
    phone = str(card.get("phoneNumber") or "")
    if phone and hasattr(bot, "send_contact"):
        try:
            await bot.send_contact(
                chat_id=to_tg_id,
                phone_number=phone,
                first_name=str(card.get("name") or "Member")[:64],
            )
        except Exception as exc:
            logger.debug("send_contact to %s skipped: %s", to_tg_id, exc)
    return sent is not None


async def deliver_connection_contacts(bot: Any, store: SessionStore, result: dict[str, Any]) -> tuple[bool, bool]:
    """Send each member the other's contact. Returns (sent_to_sender, sent_to_receiver)."""
    req = result.get("request") if isinstance(result.get("request"), dict) else {}
    sender = result.get("senderContact") if isinstance(result.get("senderContact"), dict) else {}
    receiver = result.get("receiverContact") if isinstance(result.get("receiverContact"), dict) else {}
    sender_tg = _as_tg_id(sender.get("telegramId")) or _as_tg_id(req.get("senderTelegramId")) or _as_tg_id(req.get("senderId"))
    receiver_tg = (
        _as_tg_id(receiver.get("telegramId"))
        or _as_tg_id(req.get("receiverTelegramId"))
        or _as_tg_id(req.get("receiverId"))
    )
    to_sender = await _send_contact_to(bot, store, sender_tg, receiver) if receiver else False
    to_receiver = await _send_contact_to(bot, store, receiver_tg, sender) if sender else False
    return to_sender, to_receiver


# =============================================================================
# Chats screen (main menu button)
# =============================================================================


def _status_of(r: dict[str, Any]) -> str:
    return str(r.get("status") or "").upper()


async def render_chats(target: Message, session: UserSession, api: BackendApiClient) -> None:
    lang = session.language or "en"
    am = _is_am(lang)

    async def _safe(coro: Any) -> list[dict[str, Any]]:
        try:
            return list(await coro)
        except ApiError as exc:
            logger.debug("chats list fetch failed: %s", exc)
            return []

    incoming = await _safe(api.get_incoming_connection_requests(session))
    sent = await _safe(api.get_sent_connection_requests(session))
    unlocked = await _safe(api.get_unlocked_connections(session))

    to_pay = [r for r in sent if _status_of(r) == "ACCEPTED"]
    reviewing = [r for r in sent if _status_of(r) == "PAYMENT_PENDING"]
    waiting = [r for r in sent if _status_of(r) == "PENDING"]

    lines: list[str] = [f"{pe('💬')} <b>{'ውይይቶች' if am else 'Chats'}</b>\n"]
    rows: list[list[InlineKeyboardButton]] = []

    if incoming:
        lines.append(f"<b>📥 {'የፍላጎት ጥያቄዎች' if am else 'Interest requests'} ({len(incoming)})</b>")
        for r in incoming[:8]:
            name = str(r.get("senderName") or (r.get("senderProfile") or {}).get("firstName") or "Member")
            lines.append(f"• {escape(name)}")
            sender_tg = _as_tg_id(r.get("senderTelegramId"))
            suffix = f":{sender_tg}" if sender_tg else ""
            rows.append(
                [
                    ibtn(name, f"conn:view:{r.get('id')}{suffix}", emoji="👤", style="primary"),
                    ibtn(tr_label("Accept", lang), f"conn:accept:{r.get('id')}{suffix}", emoji="✅", style="success"),
                    ibtn(tr_label("Decline", lang), f"conn:decline:{r.get('id')}{suffix}", emoji="❌", style="danger"),
                ]
            )
        lines.append("")

    if to_pay:
        lines.append(f"<b>💳 {'ተቀብለዋል — ክፍያ ይጠበቃል' if am else 'Accepted — waiting for your payment'}</b>")
        for r in to_pay[:8]:
            name = str(r.get("targetName") or "Member")
            note = ""
            if r.get("paymentRejectedReason"):
                note = " — " + ("ክፍያው አልተረጋገጠም፣ እንደገና ይላኩ" if am else "payment not verified, please resend")
            lines.append(f"• {escape(name)}{note}")
            rows.append(
                [ibtn(f"{'ክፈል' if am else 'Pay'} {CONNECTION_FEE_ETB} ETB — {name}", f"conn:pay:{r.get('id')}", emoji="💳", style="success")]
            )
        lines.append("")

    if reviewing:
        lines.append(f"<b>⏳ {'ክፍያ በመረጋገጥ ላይ' if am else 'Payment being verified'}</b>")
        for r in reviewing[:8]:
            lines.append(f"• {escape(str(r.get('targetName') or 'Member'))} — <code>{escape(str(r.get('paymentReference') or ''))}</code>")
        lines.append("")

    if waiting:
        lines.append(
            f"<b>📤 {'የተላኩ፣ ምላሽ በመጠባበቅ ላይ' if am else 'Sent, waiting for a reply'}:</b> {len(waiting)}\n"
        )

    if unlocked:
        lines.append(f"<b>💖 {'የተገናኙ' if am else 'Connected'} ({len(unlocked)})</b>")
        for c in unlocked[:10]:
            name = str(c.get("otherUserName") or "Member")
            contact = c.get("otherContact") or {}
            username = str(contact.get("telegramUsername") or "").lstrip("@")
            phone = str(contact.get("phoneNumber") or "")
            parts = []
            if username:
                parts.append(f"@{escape(username)}")
            if phone:
                parts.append(f"<code>{escape(phone)}</code>")
            lines.append(f"• <b>{escape(name)}</b> — {' · '.join(parts) or '—'}")
            if username:
                rows.append([ibtn(f"{name} — Telegram", url=f"https://t.me/{username}", emoji="💬", style="success")])
        lines.append("")

    if not (incoming or to_pay or reviewing or waiting or unlocked):
        lines.append(
            "<blockquote>ገና ምንም የለም። በ<b>Explore</b> ወይም <b>Matches</b> ላይ ፍላጎት ይላኩ።</blockquote>"
            if am
            else "<blockquote>Nothing here yet. Send interest from <b>Explore</b> or <b>Matches</b>. "
            "Once it is accepted and your payment is verified, you get their Telegram contact.</blockquote>"
        )

    rows.append(
        [
            ibtn(tr_label("Refresh", lang), "flow:chats", emoji="🔄"),
            ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary"),
        ]
    )
    await rich_answer(target, "\n".join(lines).rstrip(), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.in_({"flow:chats", "nav:chats", "chat:list"}))
async def cb_chats(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    await render_chats(callback.message, session, api)
    await callback.answer()


@router.callback_query(F.data.startswith("chat:open:"))
async def cb_legacy_chat_open(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Old 'Open Chat' buttons in earlier messages now lead to the Chats screen."""
    await cb_chats(callback, state, store, api)


@router.message(Command("chats"))
async def cmd_chats(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await ensure_user_ready(message, store, api)
    if not session:
        return
    await render_chats(message, session, api)


# =============================================================================
# Payment submission (sender)
# =============================================================================


@router.callback_query(F.data.startswith("conn:pay:"))
async def cb_conn_payment_screen(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Show where to pay and ask for the transaction reference / receipt."""
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    req_id = (callback.data or "").split(":", 2)[2]
    lang = session.language or "en"
    am = _is_am(lang)

    accounts_data = await api.get_payment_accounts(session)
    amount = float(accounts_data.get("amount") or CONNECTION_FEE_ETB)
    accounts = accounts_data.get("accounts") or []

    acc_lines: list[str] = []
    rows: list[list[InlineKeyboardButton]] = []
    for acc in accounts[:4]:
        bank = str(acc.get("bank") or "Account")
        num = str(acc.get("accountNumber") or "")
        holder = str(acc.get("accountName") or "")
        if not num:
            continue
        acc_lines.append(f"• <b>{escape(bank)}</b>\n  <code>{escape(num)}</code> — {escape(holder)}")
        rows.append([ibtn(f"{bank.split('(')[0].strip()}: {num}", copy_text=num, emoji="🏦", style="primary")])
    rows.append([ibtn(tr_label("Cancel", lang), f"conn:cancel_pay:{req_id}", emoji="❌", style="danger")])

    await state.set_state(ConnectionPaymentStates.waiting_for_reference)
    await state.update_data(conn_pay_request_id=req_id)

    if am:
        text = (
            f"{pe('💳')} <b>የግንኙነት ክፍያ — {amount:.0f} ETB</b>\n\n"
            + "\n".join(acc_lines)
            + "\n\n<b>ከከፈሉ በኋላ</b> የግብይት መለያ ቁጥሩን (Transaction ID) እዚህ ይጻፉ ወይም የደረሰኙን ፎቶ (screenshot) ይላኩ።\n\n"
            "<blockquote>ክፍያው በአስተዳዳሪ ከተረጋገጠ በኋላ የሌላውን አባል Telegram እና ስልክ ቁጥር እንልክልዎታለን።</blockquote>"
        )
    else:
        text = (
            f"{pe('💳')} <b>Connection Payment — {amount:.0f} ETB</b>\n\n"
            + "\n".join(acc_lines)
            + "\n\n<b>After paying</b>, reply here with the <b>transaction ID</b> from your SMS/receipt, "
            "or send a <b>screenshot</b> of the receipt.\n\n"
            "<blockquote>An admin checks every payment. Once it is verified we send you their Telegram "
            "username and phone number.</blockquote>"
        )
    await rich_answer(callback.message, text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await callback.answer()


async def _notify_admins_of_payment(
    bot: Any,
    settings: Settings,
    session: UserSession,
    req_id: str,
    result: dict[str, Any],
    reference: str,
    receipt_file_id: Optional[str],
    payer_display: str,
) -> int:
    admin_ids = sorted(settings.admin_id_set)
    if bot is None or not admin_ids:
        logger.warning(
            "Connection payment %s submitted but no ADMIN_TELEGRAM_IDS are configured to verify it.", req_id
        )
        return 0
    req = result.get("request") if isinstance(result.get("request"), dict) else {}
    payer = escape(str(req.get("senderName") or payer_display or "Member"))
    target = escape(str(req.get("targetName") or "Member"))
    amount = float(req.get("amountEtb") or CONNECTION_FEE_ETB)
    text = (
        f"{pe('💰')} <b>Connection payment to verify</b>\n\n"
        f"• <b>Payer:</b> {payer} (tg <code>{session.telegram_id}</code>"
        + (f", {escape(session.phone_number)}" if session.phone_number else "")
        + ")\n"
        f"• <b>For:</b> {target}\n"
        f"• <b>Amount:</b> {amount:.0f} ETB\n"
        f"• <b>Reference:</b> <code>{escape(reference)}</code>\n"
        f"• <b>Request:</b> <code>{escape(req_id)}</code>\n\n"
        "Check the bank / Telebirr statement, then approve or reject."
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Approve", f"connpay:ok:{req_id}", emoji="✅", style="success"),
                ibtn("Reject", f"connpay:no:{req_id}", emoji="❌", style="danger"),
            ]
        ]
    )
    delivered = 0
    for admin_id in admin_ids:
        try:
            if receipt_file_id:
                await bot.send_photo(chat_id=admin_id, photo=receipt_file_id, caption=text, reply_markup=kb)
            else:
                await bot.send_message(chat_id=admin_id, text=text, reply_markup=kb)
            delivered += 1
        except Exception as exc:
            logger.warning("Could not notify admin %s about payment %s: %s", admin_id, req_id, exc)
    return delivered


async def _submit_payment(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
    reference: str,
    receipt_file_id: Optional[str] = None,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session:
        return
    lang = session.language or "en"
    am = _is_am(lang)
    data = await state.get_data()
    req_id = str(data.get("conn_pay_request_id") or "")
    if not req_id:
        await state.clear()
        await rich_answer(message, "⚠️ Payment session expired. Open <b>Chats</b> and tap Pay again.")
        return

    reference = reference.strip()[:120]
    if len(reference) < 4:
        await rich_answer(
            message,
            "⚠️ ትክክለኛ የግብይት መለያ ቁጥር ይጻፉ ወይም የደረሰኝ ፎቶ ይላኩ።"
            if am
            else "⚠️ Please send a valid transaction ID, or a screenshot of the receipt.",
        )
        return

    try:
        result = await api.pay_connection_request(
            session, req_id, provider="MANUAL", reference=reference, receipt_file_id=receipt_file_id
        )
    except ApiError as exc:
        if exc.code in ("REFERENCE_ALREADY_USED", "REFERENCE_REQUIRED"):
            await rich_answer(message, f"⚠️ {escape(exc.message)}")
            return
        await state.clear()
        await handle_api_error(message, exc, store, state)
        return

    await state.clear()
    if not result.get("alreadySubmitted"):
        payer_display = getattr(message.from_user, "first_name", "") if message.from_user else ""
        await _notify_admins_of_payment(
            _bot_of(message), settings, session, req_id, result, reference, receipt_file_id, str(payer_display or "")
        )

    text = (
        f"{pe('⏳')} <b>ክፍያዎ ደርሶናል — በመረጋገጥ ላይ ነው</b>\n\n"
        f"• <b>መለያ ቁጥር:</b> <code>{escape(reference)}</code>\n\n"
        "<blockquote>ክፍያው እንደተረጋገጠ የሌላውን አባል Telegram እና ስልክ ቁጥር እዚህ እንልክልዎታለን።</blockquote>"
        if am
        else f"{pe('⏳')} <b>Payment received — now being verified</b>\n\n"
        f"• <b>Reference:</b> <code>{escape(reference)}</code>\n\n"
        "<blockquote>As soon as an admin confirms it, we send you their Telegram username and phone "
        "number here.</blockquote>"
    )
    await rich_answer(
        message,
        text,
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[ibtn(tr_label("Chats", lang), "flow:chats", emoji="💬")], _home_row(lang)]
        ),
    )


@router.message(ConnectionPaymentStates.waiting_for_reference, F.photo)
async def msg_payment_receipt_photo(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    photo = message.photo[-1]
    reference = (message.caption or "").strip() or f"RECEIPT-{photo.file_unique_id}"
    await _submit_payment(message, state, store, api, settings, reference, receipt_file_id=photo.file_id)


@router.message(ConnectionPaymentStates.waiting_for_reference, F.text, ~F.text.startswith("/"))
async def msg_payment_reference(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    await _submit_payment(message, state, store, api, settings, message.text or "")


# =============================================================================
# Admin verification
# =============================================================================


async def _admin_verify(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
    req_id: str,
    action: str,
) -> None:
    user = callback.from_user
    if not user or not settings.is_admin_user(user.id, user.username):
        await callback.answer("Admins only.", show_alert=True)
        return
    admin_session = await store.get(user.id)
    try:
        result = await api.verify_connection_payment(admin_session, req_id, action)
    except ApiError as exc:
        if exc.status_code == 401:
            await callback.answer(
                "Log in to the admin portal first (/admin and your PIN), or set BOT_API_SECRET on the bot and backend.",
                show_alert=True,
            )
        else:
            await callback.answer(exc.message[:180], show_alert=True)
        return

    bot = _bot_of(callback)
    req = result.get("request") if isinstance(result.get("request"), dict) else {}
    if action == "APPROVE":
        to_sender, to_receiver = await deliver_connection_contacts(bot, store, result)
        status_line = (
            f"✅ <b>Verified</b> by {escape(user.first_name or 'admin')} — contacts sent "
            f"(payer: {'yes' if to_sender else 'NO'}, other member: {'yes' if to_receiver else 'NO'})"
        )
        toast = "Approved ✅"
    else:
        sender_card = result.get("senderContact") if isinstance(result.get("senderContact"), dict) else {}
        sender_tg = _as_tg_id(sender_card.get("telegramId")) or _as_tg_id(req.get("senderTelegramId"))
        if bot is not None and sender_tg:
            lang = (await store.get(sender_tg)).language or "en"
            ref = escape(str(req.get("paymentReference") or ""))
            text = (
                f"⚠️ <b>ክፍያዎ አልተረጋገጠም</b>\n\nመለያ ቁጥር <code>{ref}</code> ማግኘት አልቻልንም። እባክዎ ያረጋግጡና እንደገና ይላኩ።"
                if _is_am(lang)
                else f"⚠️ <b>Payment not verified</b>\n\nWe could not find a payment with reference "
                f"<code>{ref}</code>. Please check it and send it again."
            )
            await send_bot_message_safe(
                bot,
                sender_tg,
                text,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [ibtn(tr_label("Continue to Payment", lang), f"conn:pay:{req_id}", emoji="💳", style="success")],
                        _home_row(lang),
                    ]
                ),
            )
        status_line = f"❌ <b>Rejected</b> by {escape(user.first_name or 'admin')} — payer asked to resend"
        toast = "Rejected"

    msg = callback.message
    if msg is not None:
        try:
            if getattr(msg, "photo", None):
                await msg.edit_caption(caption=f"{msg.html_text or ''}\n\n{status_line}", reply_markup=None)
            else:
                await msg.edit_text(f"{msg.html_text or ''}\n\n{status_line}", reply_markup=None)
        except Exception as exc:
            logger.debug("admin payment message edit skipped: %s", exc)
            try:
                await msg.answer(status_line)
            except Exception:
                pass
    await callback.answer(toast)


@router.callback_query(F.data.startswith("connpay:ok:"))
async def cb_admin_approve_payment(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    await _admin_verify(callback, store, api, settings, (callback.data or "").split(":", 2)[2], "APPROVE")


@router.callback_query(F.data.startswith("connpay:no:"))
async def cb_admin_reject_payment(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    await _admin_verify(callback, store, api, settings, (callback.data or "").split(":", 2)[2], "REJECT")


@router.callback_query(F.data == "admin:conn_payments")
async def cb_admin_conn_payments(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    user = callback.from_user
    if not user or not settings.is_admin_user(user.id, user.username):
        await callback.answer("Admins only.", show_alert=True)
        return
    session = await store.get(user.id)
    try:
        pending = await api.admin_get_connection_payments(session)
    except ApiError as exc:
        await callback.answer(exc.message[:180], show_alert=True)
        return
    rows: list[list[InlineKeyboardButton]] = []
    lines = [f"{pe('💰')} <b>Payments to verify ({len(pending)})</b>\n"]
    for p in pending[:15]:
        rid = str(p.get("id") or "")
        payer = str((p.get("senderContact") or {}).get("name") or p.get("senderName") or "Member")
        target = str((p.get("receiverContact") or {}).get("name") or p.get("targetName") or "Member")
        lines.append(
            f"• <b>{escape(payer)}</b> → {escape(target)} — <code>{escape(str(p.get('paymentReference') or ''))}</code>"
        )
        rows.append(
            [
                ibtn(f"✅ {payer}", f"connpay:ok:{rid}", style="success"),
                ibtn("Reject", f"connpay:no:{rid}", emoji="❌", style="danger"),
            ]
        )
    if not pending:
        lines.append("<blockquote>No payments waiting.</blockquote>")
    rows.append([ibtn("Refresh", "admin:conn_payments", emoji="🔄"), ibtn("Dashboard", "admin:metrics", emoji="🛡")])
    if callback.message:
        await rich_answer(callback.message, "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await callback.answer()
