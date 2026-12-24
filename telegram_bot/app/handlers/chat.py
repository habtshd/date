"""My Connections: contact details of people you've unlocked.

There is no in-bot chat. After a verified payment both people get each other's
Telegram username and phone number and talk directly on Telegram. The old chat
buttons (chat:list, chat:open:*, chat:exit, nav:chats) all lead here.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..connections import (
    can_disconnect,
    connections_from_backend,
    forget_connection,
    hide_connection,
    remember_connection,
)
from ..constants import SUPPORT_CONTACTS
from ..formatters import pe
from ..keyboards import back_to_menu_row, ibtn, home_button_keyboard
from ..states import ChatStates
from ..storage import SessionStore, UserSession
from .helpers import handle_api_error, require_fayda_verified, rich_answer, send_bot_message_safe

router = Router(name="chat")
logger = logging.getLogger(__name__)

UNDO_WINDOW = timedelta(minutes=10)


def _connections_text(connections: list[dict], lang: str = "en") -> str:
    title = "ግንኙነቶቼ" if lang == "am" else "My Connections"
    lines = [f"{pe('🤝')} <b>{title}</b>", ""]
    for conn in connections[:20]:
        username = str(conn.get("telegram_username") or "").strip().lstrip("@")
        phone = str(conn.get("phone") or "").strip()
        name = escape(str(conn.get("name") or "Member"))
        if conn.get("telegram_id"):
            name = f'<a href="tg://user?id={int(conn["telegram_id"])}">{name}</a>'
        lines.append(f"<b>{name}</b>")
        telegram = "ቴሌግራም" if lang == "am" else "Telegram"
        phone_label = "ስልክ" if lang == "am" else "Phone"
        no_username = "የተጠቃሚ ስም የለውም" if lang == "am" else "no username set"
        no_phone = "አልተጋራም" if lang == "am" else "not shared"
        lines.append(f"• {telegram}: @{escape(username)}" if username else f"• {telegram}: {no_username}")
        lines.append(f"• {phone_label}: <code>{escape(phone)}</code>" if phone else f"• {phone_label}: {no_phone}")
        lines.append("")
    if lang == "am":
        lines.append("<blockquote>ውይይት ለመጀመር በቴሌግራም መልዕክት ይላኩ ወይም ይደውሉ።\n"
                     "የተገናኙ ሰዎች በፍለጋ አይታዩም። ግንኙነቱን ማቋረጥ የሚችለው የጀመረው ሰው ብቻ ነው።</blockquote>")
    else:
        lines.append("<blockquote>Message them directly on Telegram or call them to start your conversation.\n"
                     "Connected people don't appear in Explore. Only the person who started a connection can end it.</blockquote>")
    return "\n".join(lines)


def _connections_keyboard(connections: list[dict], lang: str = "en") -> InlineKeyboardMarkup:
    rows = []
    for conn in connections[:10]:
        username = str(conn.get("telegram_username") or "").strip().lstrip("@")
        name = str(conn.get("name") or username or "Member")
        if username:
            rows.append([ibtn(f"መልዕክት ላክ {name}" if lang == "am" else f"Message {name}", url=f"https://t.me/{username}", emoji="💬", style="success")])
        if not conn.get("request_id"):
            continue
        if can_disconnect(conn):
            rows.append([ibtn(f"ግንኙነት አቋርጥ {name}" if lang == "am" else f"Disconnect {name}", f"conn:disconnect:{conn['request_id']}", emoji="✂️", style="danger")])
        else:
            rows.append([ibtn(f"አማራጮች {name}" if lang == "am" else f"Options for {name}", f"conn:opts:{conn['request_id']}", emoji="🛡", style="primary")])
    rows.append(back_to_menu_row(lang))
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def show_chats_list(
    target: Message,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
) -> None:
    """Show the contact details of every connection (backend first, bot copy as fallback)."""
    try:
        rows = await api.get_unlocked_connections(session)
    except ApiError:
        if not session.connections:
            raise
        connections = list(session.connections)
    else:
        known = {c.get("user_id"): c for c in session.connections or []}
        connections = connections_from_backend(rows)
        for c in connections:
            old = known.get(c["user_id"]) or {}
            c["telegram_id"] = old.get("telegram_id")
            c["hidden"] = bool(old.get("hidden"))
            if c.get("i_paid") is None:
                c["i_paid"] = old.get("i_paid")
        fresh = await store.get(session.telegram_id)
        fresh.connections = connections
        await store.save(fresh)
        session.connections = connections
    shown = [c for c in connections if not c.get("hidden")]
    if connections and not shown:
        await rich_answer(
            target,
            f"{pe('🤝')} <b>ሁሉም ግንኙነቶችዎ ተደብቀዋል</b>" if session.language == "am"
            else f"{pe('🤝')} <b>All your connections are hidden.</b>",
            reply_markup=home_button_keyboard(session.language),
        )
        return
    connections = shown
    if not connections:
        empty_text = (
            f"{pe('🤝')} <b>ገና ግንኙነት የለዎትም</b>\n\n"
            "<blockquote>በፍለጋ ፍላጎትዎን ይላኩ። ተቀብለው ክፍያዎ ሲረጋገጥ "
            "የቴሌግራም ስማቸውንና ስልካቸውን እዚህ ያገኛሉ።</blockquote>"
            if session.language == "am" else
            f"{pe('🤝')} <b>No Connections Yet</b>\n\n"
            "<blockquote>Send an interest in Explore. When they accept and your payment is verified, "
            "you'll get their Telegram username and phone number here.</blockquote>"
        )
        await rich_answer(target, empty_text,
            reply_markup=home_button_keyboard(session.language),
        )
        return
    await rich_answer(target, _connections_text(connections, session.language), reply_markup=_connections_keyboard(connections, session.language))


async def _show_connections(
    event: Message | CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await require_fayda_verified(event, store, api, action_label="see your connections")
    if not session:
        return
    if session.active_conversation_id:
        session.active_conversation_id = None
        await store.save(session)
    target = event if isinstance(event, Message) else event.message
    try:
        if target:
            await show_chats_list(target, store, api, session)
    except ApiError as exc:
        await handle_api_error(event, exc, store, state)
        return
    if not isinstance(event, Message):
        await event.answer()


@router.callback_query(F.data.in_({"chat:list", "chat:exit"}) | F.data.startswith("chat:open:"))
async def cb_connections(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await _show_connections(callback, state, store, api)


@router.message(ChatStates.in_conversation, F.text, ~F.text.startswith("/"))
async def leave_old_chat_mode(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Users still in the old in-bot chat: messages are no longer relayed, show contacts instead."""
    await message.answer(
        "ℹ️ Messages aren't sent through the bot. Contact your connection directly on Telegram or by phone."
    )
    await _show_connections(message, state, store, api)


def _receiver_options_text(name: str, lang: str) -> str:
    who = escape(name)
    if lang == "am":
        return (
            f"🛡 <b>ከ{who} ጋር ያለው ግንኙነት</b>\n\n"
            "ይህ ግንኙነት የተጀመረው በሌላው ሰው ስለሆነ ማቋረጥ የሚችሉት እነሱ ብቻ ናቸው።\n\n"
            "<blockquote>• <b>ደብቅ</b> — ከዝርዝርዎ ያስወግዳል።\n"
            "• <b>ድጋፍ</b> — ቡድናችንን ያነጋግሩ።\n"
            "• <b>አግድና ሪፖርት አድርግ</b> — ደህንነት ካልተሰማዎት። ግንኙነቱን ወዲያው ያቋርጣል።</blockquote>"
        )
    return (
        f"🛡 <b>Your connection with {who}</b>\n\n"
        "This connection was started by the other person, so only they can end it.\n\n"
        "<blockquote>• <b>Hide</b> — remove it from your list.\n"
        "• <b>Contact Support</b> — talk to our team.\n"
        "• <b>Block &amp; Report</b> — if you feel unsafe or are being harassed. "
        "This ends the connection right away and stops all contact through the bot.</blockquote>"
    )


def _receiver_options_keyboard(req_id: str, lang: str) -> InlineKeyboardMarkup:
    am = lang == "am"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("ደብቅ" if am else "Hide", f"conn:hide:{req_id}", emoji="🙈", style="primary")],
            [ibtn("ድጋፍ" if am else "Contact Support", url=f"https://t.me/{SUPPORT_CONTACTS[0].lstrip('@')}", emoji="💬", style="primary")],
            [ibtn("አግድና ሪፖርት አድርግ" if am else "Block & Report", f"conn:block:{req_id}", emoji="🚫", style="danger")],
            [ibtn("ተመለስ" if am else "Back", "chat:list", emoji="⬅️")],
        ]
    )


async def _show_receiver_options(callback: CallbackQuery, session: UserSession, conn: dict, req_id: str) -> None:
    lang = session.language or "en"
    if callback.message:
        await rich_answer(
            callback.message,
            _receiver_options_text(str(conn.get("name") or "this person"), lang),
            reply_markup=_receiver_options_keyboard(req_id, lang),
        )
    await callback.answer()


async def _mark_not_payer(store: SessionStore, tg_id: int, req_id: str) -> None:
    fresh = await store.get(tg_id)
    for c in fresh.connections or []:
        if c.get("request_id") == req_id:
            c["i_paid"] = False
    await store.save(fresh)


def block_notice_text(credit_pending: bool, lang: str = "en") -> str:
    """What the other person (the payer, when a receiver blocks) is told. Never says 'blocked'."""
    if credit_pending:
        if lang == "am":
            return (
                "✂️ <b>ይህ ግንኙነት በሌላው ሰው ተቋርጧል።</b>\n\n"
                "<blockquote>የደህንነት ጉዳይ ካልሆነ በ30 ደቂቃ ውስጥ ነፃ የግንኙነት ክሬዲት ያገኛሉ።</blockquote>"
            )
        return (
            "✂️ <b>This connection was ended by the other person.</b>\n\n"
            "<blockquote>If it's not a safety case, you'll get a free connection credit within 30 minutes.</blockquote>"
        )
    if lang == "am":
        return "✂️ <b>ግንኙነቱ ተቋርጧል።</b>\n\n<blockquote>ይህ ግንኙነት ከአሁን በኋላ ንቁ አይደለም።</blockquote>"
    return "✂️ <b>A connection was ended.</b>\n\n<blockquote>This connection is no longer active.</blockquote>"


@router.callback_query(F.data.startswith("conn:opts:"))
async def cb_receiver_options(callback: CallbackQuery, store: SessionStore) -> None:
    req_id = callback.data.split(":", 2)[2]
    session = await store.get(callback.from_user.id)
    conn = next((c for c in session.connections or [] if c.get("request_id") == req_id), {})
    await _show_receiver_options(callback, session, conn, req_id)


@router.callback_query(F.data.startswith("conn:hide:"))
async def cb_hide_connection(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    req_id = callback.data.split(":", 2)[2]
    session = await store.get(callback.from_user.id)
    await hide_connection(store, session.telegram_id, req_id)
    await callback.answer("ተደብቋል" if session.language == "am" else "Hidden from your list")
    await _show_connections(callback, state, store, api)


@router.callback_query(F.data.startswith("conn:block:"))
async def cb_block_connection(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Safety first: block ends the connection whoever paid, then start a report."""
    from ..keyboards import report_reasons_keyboard
    from ..states import SafetyStates

    req_id = callback.data.split(":", 2)[2]
    session = await require_fayda_verified(callback, store, api, action_label="block this person")
    if not session:
        return
    conn = next((c for c in session.connections or [] if c.get("request_id") == req_id), {})
    other_id = str(conn.get("user_id") or "")
    if not other_id:
        # Older interest cards sent conn:block:<user id>; block that person instead.
        from .matches import cb_conn_block

        await cb_conn_block(callback, store, api)
        return
    try:
        res = await api.block_user(session, other_id)
    except ApiError as exc:
        await handle_api_error(callback, exc, store, state)
        return
    await forget_connection(store, session.telegram_id, req_id)
    other_tg = conn.get("telegram_id") or res.get("otherTelegramId")
    if other_tg and str(other_tg).isdigit() and int(other_tg) != session.telegram_id:
        await forget_connection(store, int(other_tg), req_id)
        other_lang = (await store.get(int(other_tg))).language or "en"
        try:
            await send_bot_message_safe(
                callback.bot,
                int(other_tg),
                block_notice_text(bool(res.get("creditPending")), other_lang),
            )
        except Exception:
            pass

    await state.update_data(report_user_id=other_id, report_conversation_id=None)
    await state.set_state(SafetyStates.choosing_reason)
    am = session.language == "am"
    if callback.message:
        await rich_answer(
            callback.message,
            (
                "🚫 <b>ታግደዋል — ግንኙነቱ ተቋርጧል።</b>\n\n"
                "<blockquote>በቦቱ በኩል ሊያገኙዎት አይችሉም። በቴሌግራምም ያግዷቸው፣ "
                "ስልክዎም ካላቸው ቁጥራቸውን ያግዱ።</blockquote>\n\nለቡድናችን ምክንያቱን ይምረጡ፦"
                if am else
                "🚫 <b>Blocked — the connection is ended.</b>\n\n"
                "<blockquote>They can no longer reach you through the bot. Also block them in Telegram "
                "(and their number on your phone) since they had your contact.</blockquote>\n\n"
                "Choose a reason so our team can review it:"
            ),
            reply_markup=report_reasons_keyboard(other_id, "", lang=session.language),
        )
    await callback.answer("ታግደዋል" if am else "Blocked")


@router.callback_query(F.data.startswith("conn:disconnect:"))
async def cb_disconnect_ask(callback: CallbackQuery, store: SessionStore) -> None:
    req_id = callback.data.split(":", 2)[2]
    session = await store.get(callback.from_user.id)
    conn = next((c for c in session.connections or [] if c.get("request_id") == req_id), {})
    if not can_disconnect(conn):
        await _show_receiver_options(callback, session, conn, req_id)
        return
    name = escape(str(conn.get("name") or "this person"))
    if callback.message:
        prompt = (
            f"✂️ <b>ከ{name} ጋር ያለውን ግንኙነት ያቋርጡ?</b>\n\n"
            "<blockquote>ሁለታችሁም በፍለጋ እንደገና ትታያላችሁ። "
            "እንደገና ለመገናኘት አዲስ ፍላጎትና 150 ብር ክፍያ ያስፈልጋል።</blockquote>"
            if session.language == "am" else
            f"✂️ <b>Disconnect from {name}?</b>\n\n"
            "<blockquote>You'll both show up in Explore again. To reconnect, a new interest "
            "and a new 150 ETB payment are needed.</blockquote>"
        )
        await rich_answer(
            callback.message, prompt,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("አዎ፣ አቋርጥ" if session.language == "am" else "Yes, Disconnect", f"conn:disconnect_yes:{req_id}", emoji="✂️", style="danger")],
                    [ibtn("ግንኙነቱን አቆይ" if session.language == "am" else "Keep Connection", "chat:list", emoji="🤝", style="primary")],
                ]
            ),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("conn:disconnect_yes:"))
async def cb_disconnect_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    req_id = callback.data.split(":", 2)[2]
    session = await require_fayda_verified(callback, store, api, action_label="manage your connections")
    if not session:
        return
    conn = next((c for c in session.connections or [] if c.get("request_id") == req_id), {})
    try:
        res = await api.disconnect_connection(session, req_id)
    except ApiError as exc:
        if exc.code == "PAYER_ONLY":
            await _mark_not_payer(store, session.telegram_id, req_id)
            await _show_receiver_options(callback, session, conn, req_id)
            return
        if exc.code != "NOT_CONNECTED":
            await handle_api_error(callback, exc, store, state)
            return
        res = {}
    mine = await forget_connection(store, session.telegram_id, req_id)

    # Tell the other person and drop the connection from their copy too.
    other_tg = conn.get("telegram_id") or res.get("otherTelegramId")
    theirs = None
    if other_tg and str(other_tg).isdigit() and int(other_tg) != session.telegram_id:
        theirs = await forget_connection(store, int(other_tg), req_id)
        try:
            await send_bot_message_safe(
                callback.bot,
                int(other_tg),
                "✂️ <b>A connection was ended.</b>\n\n"
                "<blockquote>You can find each other again in Explore.</blockquote>",
            )
        except Exception:
            pass

    # Keep what was removed so an accidental disconnect can be undone.
    session = await store.get(session.telegram_id)
    session.undo_connections = {
        k: v for k, v in (session.undo_connections or {}).items() if _undo_still_open(v)
    }
    session.undo_connections[req_id] = {
        "at": datetime.now(timezone.utc).isoformat(),
        "mine": mine or conn or None,
        "theirs": theirs,
        "other_tg": int(other_tg) if other_tg and str(other_tg).isdigit() else None,
    }
    await store.save(session)

    if callback.message:
        await rich_answer(
            callback.message,
            f"✅ <b>Disconnected from {escape(str(conn.get('name') or 'this person'))}.</b>\n\n"
            "<blockquote>You'll both show up in Explore again.\n"
            "Tapped by mistake? Tap <b>Undo</b> within 10 minutes — no new payment needed.\n"
            "በስህተት ከሆነ በ10 ደቂቃ ውስጥ <b>መልስ</b> ይጫኑ።</blockquote>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Undo", f"conn:undo:{req_id}", emoji="↩️", style="success")],
                    back_to_menu_row(),
                ]
            ),
        )
    await callback.answer("Disconnected")


def _undo_still_open(info: dict) -> bool:
    try:
        at = datetime.fromisoformat(str(info.get("at")))
    except (TypeError, ValueError):
        return False
    return datetime.now(timezone.utc) - at <= UNDO_WINDOW


@router.callback_query(F.data.startswith("conn:undo:"))
async def cb_undo_disconnect(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    req_id = callback.data.split(":", 2)[2]
    session = await store.get(callback.from_user.id)
    info = (session.undo_connections or {}).get(req_id)
    if not info or not _undo_still_open(info):
        await callback.answer(
            "Undo is only possible for 10 minutes. Send a new interest to reconnect.", show_alert=True
        )
        return
    try:
        res = await api.reconnect_connection(session, req_id)
    except ApiError as exc:
        if exc.code in {"UNDO_EXPIRED", "UNDO_NOT_ALLOWED", "NOT_FOUND"}:
            session.undo_connections.pop(req_id, None)
            await store.save(session)
            await callback.answer(exc.message or "This disconnect can't be undone.", show_alert=True)
            return
        await handle_api_error(callback, exc, store, state)
        return

    session.undo_connections.pop(req_id, None)
    await store.save(session)
    mine = info.get("mine")
    if mine and not res.get("alreadyConnected"):
        await remember_connection(store, session.telegram_id, **mine)
    other_tg = info.get("other_tg") or res.get("otherTelegramId")
    if other_tg and str(other_tg).isdigit() and int(other_tg) != session.telegram_id:
        if info.get("theirs") and not res.get("alreadyConnected"):
            await remember_connection(store, int(other_tg), **info["theirs"])
        try:
            await send_bot_message_safe(
                callback.bot,
                int(other_tg),
                "🤝 <b>Your connection was restored.</b>\n\n"
                "<blockquote>It was ended by mistake. You can see each other again in Connections.</blockquote>",
            )
        except Exception:
            pass

    await callback.answer("Connection restored")
    if callback.message:
        try:
            await show_chats_list(callback.message, store, api, await store.get(session.telegram_id))
        except ApiError as exc:
            await handle_api_error(callback, exc, store, state)


def delete_failed_text(lang: str = "en") -> str:
    return (
        "⚠️ አካውንትዎን አሁን መሰረዝ አልተቻለም፤ ምንም አልተሰረዘም። እባክዎ ከጥቂት ደቂቃዎች በኋላ ይሞክሩ።"
        if lang == "am"
        else "⚠️ We couldn't delete your account right now, so nothing was deleted. Please try again in a few minutes."
    )


async def delete_account_everywhere(bot, store: SessionStore, api: BackendApiClient, session: UserSession) -> bool:
    """Delete the account and take this person out of everyone's Connections list.

    The backend ends their connections; the bot's own saved copies (which hold the
    phone and username) are removed here, and each connected person gets a short note.
    Returns False, with nothing deleted, when the backend couldn't do it.
    """
    affected: list[dict] = []
    if session.is_authenticated:
        try:
            res = await api.delete_account(session)
            affected = list(res.get("affected") or [])
        except Exception as exc:
            if not (isinstance(exc, ApiError) and exc.is_unauthorized):  # 401: already gone there
                logger.warning("account deletion failed for %s: %s", session.telegram_id, exc)
                return False
    # The bot's own copy also knows who they were connected to.
    for conn in session.connections or []:
        affected.append(
            {"requestId": conn.get("request_id"), "otherTelegramId": conn.get("telegram_id"), "wasConnected": True}
        )
    notified: set[int] = set()
    for item in affected:
        other = item.get("otherTelegramId")
        if not other or not str(other).isdigit() or int(other) == session.telegram_id:
            continue
        other_tg = int(other)
        await forget_connection(store, other_tg, str(item.get("requestId") or ""))
        if item.get("wasConnected") and other_tg not in notified and bot is not None:
            notified.add(other_tg)
            try:
                await send_bot_message_safe(
                    bot,
                    other_tg,
                    "✂️ <b>A connection ended.</b>\n\n"
                    "<blockquote>A member you were connected with deleted their account. "
                    "Their contact details were removed from your Connections.</blockquote>",
                )
            except Exception:
                pass
    await store.delete(session.telegram_id)
    return True
