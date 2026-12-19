"""Conversations, locked paywall, and live chat handlers."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from ..api_client import ApiError, BackendApiClient
from ..formatters import format_chat_history, pe
from ..keyboards import (
    active_chat_keyboard,
    conversations_list_keyboard,
    locked_conversation_keyboard,
    main_menu_inline_keyboard,
)
from ..states import ChatStates
from ..storage import SessionStore, UserSession
from .helpers import handle_api_error, require_fayda_verified, rich_answer

router = Router(name="chat")


async def show_chats_list(
    target: Message,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
) -> None:
    conversations = await api.get_conversations(session)
    if not conversations:
        await rich_answer(
            target,
            f"{pe('💬')} <b>No Conversations Yet</b>\n\n"
            "<blockquote>Match with someone in Discover to start a private conversation!</blockquote>",
            reply_markup=main_menu_inline_keyboard(session.is_verified),
        )
        return

    await rich_answer(
        target,
        f"{pe('💬')} <b>Your Conversations</b>\n\n"
        "<blockquote>Select a match below to open or unlock chat:</blockquote>",
        reply_markup=conversations_list_keyboard(conversations),
    )


async def _open_conversation_view(
    target: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
    conversation_id: str,
) -> None:
    convo = await api.get_conversation(session, conversation_id)
    is_unlocked = bool(convo.get("isUnlocked")) or str(convo.get("status") or "").upper() == "ACTIVE"
    other_name = escape(str(convo.get("otherUserName") or "Match"))
    fee = float(convo.get("chatFeeEtb") or 150.0)

    if not is_unlocked:
        await state.clear()
        session.active_conversation_id = None
        await store.save(session)
        await rich_answer(
            target,
            f"🔒 <b>Conversation with {other_name} is Locked</b>\n\n"
            "<blockquote>Payment is only asked after the other person <b>accepts your interest</b>. "
            f"You'll then get a message to pay <b>{fee:.0f} ETB</b> and unlock their contact.\n"
            "ክፍያ የሚጠየቀው ሌላኛው ሰው ፍላጎትዎን ከተቀበለ በኋላ ብቻ ነው።</blockquote>",
            reply_markup=locked_conversation_keyboard(conversation_id, amount_etb=fee),
        )
        return

    messages = await api.get_messages(session, conversation_id)
    session.active_conversation_id = conversation_id
    await store.save(session)
    await state.set_state(ChatStates.in_conversation)
    await state.update_data(active_conversation_id=conversation_id)

    other_user_id = str(convo.get("otherUserId") or "")
    await rich_answer(
        target,
        format_chat_history(convo, messages, session.user_id),
        reply_markup=active_chat_keyboard(conversation_id, other_user_id),
    )


async def cmd_chats(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await require_fayda_verified(
        message, store, api, action_label="start chatting with matches"
    )
    if not session:
        return
    try:
        await show_chats_list(message, store, api, session)
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)


@router.callback_query(F.data == "chat:list")
async def cb_chat_list(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await require_fayda_verified(
        callback, store, api, action_label="start chatting with matches"
    )
    if not session:
        return
    try:
        if callback.message:
            await show_chats_list(callback.message, store, api, session)
    except ApiError as exc:
        await handle_api_error(callback, exc, store, state)
        return
    await callback.answer()


@router.callback_query(F.data.startswith("chat:open:"))
async def cb_open_chat(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await require_fayda_verified(
        callback, store, api, action_label="open and unlock chats"
    )
    if not session:
        return
    conversation_id = callback.data.split(":", 2)[2]
    if not conversation_id:
        await callback.answer("Conversation ID missing", show_alert=True)
        return
    try:
        if callback.message:
            await _open_conversation_view(
                callback.message, state, store, api, session, conversation_id
            )
    except ApiError as exc:
        await handle_api_error(callback, exc, store, state)
        return
    await callback.answer()


@router.callback_query(F.data == "chat:exit")
async def cb_exit_chat(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    await state.clear()
    if callback.from_user:
        session = await store.get(callback.from_user.id)
        session.active_conversation_id = None
        await store.save(session)
        if callback.message:
            await rich_answer(
                callback.message,
                f"{pe('👋')} <b>Exited chat mode</b>",
                reply_markup=main_menu_inline_keyboard(session.is_verified),
            )
    await callback.answer()


@router.message(
    ChatStates.in_conversation,
    F.text,
    ~F.text.startswith("/"),
)
async def handle_outgoing_chat_message(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await require_fayda_verified(
        message, store, api, action_label="send chat messages"
    )
    if not session:
        return
    text = (message.text or "").strip()
    if not text:
        return

    data = await state.get_data()
    conv_id = str(data.get("active_conversation_id") or session.active_conversation_id or "")
    if not conv_id:
        await state.clear()
        await rich_answer(
            message,
            "No active chat selected.",
            reply_markup=main_menu_inline_keyboard(session.is_verified),
        )
        return

    try:
        await api.send_message(session, conv_id, text)
    except ApiError as exc:
        if exc.is_payment_required:
            await state.clear()
            await rich_answer(
                message,
                f"{pe('🔒')} <b>This Chat Is Locked</b>\n"
                "<blockquote>It opens after the other person accepts your interest and you unlock their contact.</blockquote>",
                reply_markup=locked_conversation_keyboard(conv_id),
            )
            return
        await handle_api_error(message, exc, store, state)
        return

    await rich_answer(message, f"{pe('✅')} <i>Sent</i>")
