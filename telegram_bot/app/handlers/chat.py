"""My Connections: contact details of people you've unlocked.

There is no in-bot chat. After a verified payment both people get each other's
Telegram username and phone number and talk directly on Telegram. The old chat
buttons (chat:list, chat:open:*, chat:exit, nav:chats) all lead here.
"""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..connections import connections_from_backend, forget_connection
from ..formatters import pe
from ..keyboards import back_to_menu_row, ibtn, main_menu_inline_keyboard
from ..states import ChatStates
from ..storage import SessionStore, UserSession
from .helpers import handle_api_error, require_fayda_verified, rich_answer, send_bot_message_safe

router = Router(name="chat")


def _connections_text(connections: list[dict]) -> str:
    lines = [f"{pe('🤝')} <b>My Connections</b>", ""]
    for conn in connections[:20]:
        username = str(conn.get("telegram_username") or "").strip().lstrip("@")
        phone = str(conn.get("phone") or "").strip()
        name = escape(str(conn.get("name") or "Member"))
        if conn.get("telegram_id"):
            name = f'<a href="tg://user?id={int(conn["telegram_id"])}">{name}</a>'
        lines.append(f"<b>{name}</b>")
        lines.append(f"• Telegram: @{escape(username)}" if username else "• Telegram: no username set")
        lines.append(f"• Phone: <code>{escape(phone)}</code>" if phone else "• Phone: not shared")
        lines.append("")
    lines.append(
        "<blockquote>Message them directly on Telegram or call them to start your conversation.\n"
        "Connected people don't appear in Explore. Tap <b>Disconnect</b> to separate and find each other again.</blockquote>"
    )
    return "\n".join(lines)


def _connections_keyboard(connections: list[dict]) -> InlineKeyboardMarkup:
    rows = []
    for conn in connections[:10]:
        username = str(conn.get("telegram_username") or "").strip().lstrip("@")
        name = str(conn.get("name") or username or "Member")
        if username:
            rows.append([ibtn(f"Message {name}", url=f"https://t.me/{username}", emoji="💬", style="success")])
        if conn.get("request_id"):
            rows.append([ibtn(f"Disconnect {name}", f"conn:disconnect:{conn['request_id']}", emoji="✂️", style="danger")])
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
        await rich_answer(
            target,
            f"{pe('🤝')} <b>No Connections Yet</b>\n\n"
            "<blockquote>Send an interest in Explore. When they accept and your payment is verified, "
            "you'll get their Telegram username and phone number here.</blockquote>",
            reply_markup=main_menu_inline_keyboard(session.is_verified),
        )
        return
    await rich_answer(target, _connections_text(connections), reply_markup=_connections_keyboard(connections))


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
        await rich_answer(
            callback.message,
            f"✂️ <b>Disconnect from {name}?</b>\n\n"
            "<blockquote>You'll both show up in Explore again. To reconnect, a new interest "
            "and a new 150 ETB payment are needed.\n"
            "ግንኙነቱን ማቋረጥ ይፈልጋሉ?</blockquote>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Yes, Disconnect", f"conn:disconnect_yes:{req_id}", emoji="✂️", style="danger")],
                    [ibtn("Keep Connection", "chat:list", emoji="🤝", style="primary")],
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
    await forget_connection(store, session.telegram_id, req_id)

    # Tell the other person and drop the connection from their copy too.
    other_tg = conn.get("telegram_id") or res.get("otherTelegramId")
    if other_tg and str(other_tg).isdigit() and int(other_tg) != session.telegram_id:
        await forget_connection(store, int(other_tg), req_id)
        try:
            await send_bot_message_safe(
                callback.bot,
                int(other_tg),
                "✂️ <b>A connection was ended.</b>\n\n"
                "<blockquote>You can find each other again in Explore.</blockquote>",
            )
        except Exception:
            pass

    if callback.message:
        await rich_answer(
            callback.message,
            f"✅ <b>Disconnected from {escape(str(conn.get('name') or 'this person'))}.</b>\n\n"
            "<blockquote>You'll both show up in Explore again.</blockquote>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
    await callback.answer("Disconnected")
