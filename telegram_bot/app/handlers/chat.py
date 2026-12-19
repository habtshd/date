"""My Connections: contact details of people you've unlocked.

There is no in-bot chat. After a verified payment both people get each other's
Telegram username and phone number and talk directly on Telegram. The old chat
buttons (chat:list, chat:open:*, chat:exit, nav:chats) all lead here.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..connections import connections_from_backend, forget_connection, remember_connection
from ..formatters import pe
from ..keyboards import back_to_menu_row, ibtn, main_menu_inline_keyboard
from ..states import ChatStates
from ..storage import SessionStore, UserSession
from .helpers import handle_api_error, require_fayda_verified, rich_answer, send_bot_message_safe

router = Router(name="chat")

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
                     "የተገናኙ ሰዎች በፍለጋ አይታዩም። ግንኙነቱን ለማቋረጥ <b>ግንኙነት አቋርጥ</b> ይጫኑ።</blockquote>")
    else:
        lines.append("<blockquote>Message them directly on Telegram or call them to start your conversation.\n"
                     "Connected people don't appear in Explore. Tap <b>Disconnect</b> to separate and find each other again.</blockquote>")
    return "\n".join(lines)


def _connections_keyboard(connections: list[dict], lang: str = "en") -> InlineKeyboardMarkup:
    rows = []
    for conn in connections[:10]:
        username = str(conn.get("telegram_username") or "").strip().lstrip("@")
        name = str(conn.get("name") or username or "Member")
        if username:
            rows.append([ibtn(f"መልዕክት ላክ {name}" if lang == "am" else f"Message {name}", url=f"https://t.me/{username}", emoji="💬", style="success")])
        if conn.get("request_id"):
            rows.append([ibtn(f"ግንኙነት አቋርጥ {name}" if lang == "am" else f"Disconnect {name}", f"conn:disconnect:{conn['request_id']}", emoji="✂️", style="danger")])
    rows.append(back_to_menu_row())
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
        known_tg = {c.get("user_id"): c.get("telegram_id") for c in session.connections or []}
        connections = connections_from_backend(rows)
        for c in connections:
            c["telegram_id"] = known_tg.get(c["user_id"])
        fresh = await store.get(session.telegram_id)
        fresh.connections = connections
        await store.save(fresh)
        session.connections = connections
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
            reply_markup=main_menu_inline_keyboard(session.is_verified),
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


@router.callback_query(F.data.startswith("conn:disconnect:"))
async def cb_disconnect_ask(callback: CallbackQuery, store: SessionStore) -> None:
    req_id = callback.data.split(":", 2)[2]
    session = await store.get(callback.from_user.id)
    conn = next((c for c in session.connections or [] if c.get("request_id") == req_id), {})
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
            "በስህተት ከሆነ በ10 ደቂቃ ውስጥ <b>Undo</b> ይጫኑ።</blockquote>",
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


async def delete_account_everywhere(bot, store: SessionStore, api: BackendApiClient, session: UserSession) -> None:
    """Delete the account and take this person out of everyone's Connections list.

    The backend ends their connections; the bot's own saved copies (which hold the
    phone and username) are removed here, and each connected person gets a short note.
    """
    affected: list[dict] = []
    if session.is_authenticated:
        try:
            res = await api.delete_account(session)
            affected = list(res.get("affected") or [])
        except Exception:
            affected = []
    # The bot's own copy also knows who they were connected to (even if the backend was down).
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
