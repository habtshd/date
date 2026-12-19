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
from ..formatters import pe
from ..keyboards import back_to_menu_row, ibtn, main_menu_inline_keyboard
from ..states import ChatStates
from ..storage import SessionStore, UserSession
from .helpers import handle_api_error, require_fayda_verified, rich_answer

router = Router(name="chat")


def _connections_text(connections: list[dict]) -> str:
    lines = [f"{pe('🤝')} <b>My Connections</b>", ""]
    for conn in connections[:20]:
        contact = conn.get("otherContact") or {}
        username = str(contact.get("telegramUsername") or "").strip().lstrip("@")
        phone = str(contact.get("phoneNumber") or "").strip()
        lines.append(f"<b>{escape(str(conn.get('otherUserName') or 'Member'))}</b>")
        lines.append(f"• Telegram: @{escape(username)}" if username else "• Telegram: no username set")
        lines.append(f"• Phone: <code>{escape(phone)}</code>" if phone else "• Phone: not shared")
        lines.append("")
    lines.append(
        "<blockquote>Message them directly on Telegram or call them to start your conversation.</blockquote>"
    )
    return "\n".join(lines)


def _connections_keyboard(connections: list[dict]) -> InlineKeyboardMarkup:
    rows = []
    for conn in connections[:10]:
        username = str((conn.get("otherContact") or {}).get("telegramUsername") or "").strip().lstrip("@")
        if username:
            name = str(conn.get("otherUserName") or username)
            rows.append([ibtn(f"Message {name}", url=f"https://t.me/{username}", emoji="💬", style="success")])
    rows.append(back_to_menu_row())
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def show_chats_list(
    target: Message,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
) -> None:
    """Show the contact details of every unlocked connection."""
    connections = await api.get_unlocked_connections(session)
    if not connections:
        await rich_answer(
            target,
            f"{pe('🤝')} <b>No Connections Yet</b>\n\n"
            "<blockquote>Send an interest in Discover. When they accept and your payment is verified, "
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
