"""Common navigation commands and in-text inline hub routing."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from ..api_client import BackendApiClient
from ..constants import EFFECT_HEART
from ..formatters import format_hub_message, pe
from ..keyboards import auth_welcome_keyboard, main_menu_inline_keyboard
from ..storage import SessionStore
from .helpers import ensure_user_ready, rich_answer

router = Router(name="common")


async def send_main_hub(
    target: Message,
    store: SessionStore,
    user_id: int,
    *,
    remove_reply_kb: bool = False,
    with_effect: bool = False,
) -> None:
    session = await store.get(user_id)
    if not session.is_authenticated:
        await rich_answer(
            target,
            f"{pe('🔒')} <b>Sign In Required</b>",
            reply_markup=auth_welcome_keyboard(),
        )
        return
    if remove_reply_kb:
        msg = await target.answer("✨", reply_markup=ReplyKeyboardRemove())
        try:
            await msg.delete()
        except Exception:
            pass
    await rich_answer(
        target,
        format_hub_message(session.phone_number, session.is_verified),
        reply_markup=main_menu_inline_keyboard(session.is_verified),
        message_effect_id=EFFECT_HEART if with_effect else None,
    )


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext, store: SessionStore) -> None:
    await state.clear()
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    session.active_conversation_id = None
    await store.save(session)
    if session.is_authenticated:
        await send_main_hub(message, store, message.from_user.id, remove_reply_kb=True)
    else:
        await rich_answer(
            message,
            "Cancelled. Tap below to begin:",
            reply_markup=auth_welcome_keyboard(),
        )


@router.callback_query(F.data == "nav:cancel")
async def cb_cancel(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    await state.clear()
    if callback.from_user and callback.message:
        session = await store.get(callback.from_user.id)
        if session.is_authenticated:
            await send_main_hub(callback.message, store, callback.from_user.id)
        else:
            await rich_answer(
                callback.message,
                "Cancelled. Tap below to start:",
                reply_markup=auth_welcome_keyboard(),
            )
    await callback.answer("Cancelled")


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext, store: SessionStore) -> None:
    await state.clear()
    if message.from_user is None:
        return
    await send_main_hub(message, store, message.from_user.id, remove_reply_kb=True, with_effect=True)


@router.callback_query(F.data == "nav:menu")
async def cb_menu(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    await state.clear()
    if callback.from_user and callback.message:
        await send_main_hub(callback.message, store, callback.from_user.id)
    await callback.answer()


@router.callback_query(F.data == "nav:discover")
async def cb_nav_discover(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from .discovery import load_and_show_feed

    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    await api.get_me(session)
    await load_and_show_feed(callback.message, session, store, api, edit_in_place=False)
    await callback.answer()


@router.callback_query(F.data == "nav:posts")
async def cb_nav_posts(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from .posts import show_post

    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    session.posts_cache = await api.get_posts(session)
    session.posts_index = 0
    session.posts_category = "All"
    await store.save(session)
    await show_post(callback.message, session, edit_in_place=False)
    await callback.answer()


@router.callback_query(F.data == "nav:matches")
async def cb_nav_matches(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from ..formatters import format_match_list
    from ..keyboards import matches_list_keyboard

    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    matches = await api.get_matches(session)
    await rich_answer(
        callback.message,
        format_match_list(matches),
        reply_markup=matches_list_keyboard(matches),
    )
    await callback.answer()


@router.callback_query(F.data == "nav:chats")
async def cb_nav_chats(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from .chat import show_chats_list

    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    await show_chats_list(callback.message, store, api, session)
    await callback.answer()


@router.callback_query(F.data == "nav:profile")
async def cb_nav_profile(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from .onboarding import render_my_profile

    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    await render_my_profile(callback.message, state, store, api, session)
    await callback.answer()


@router.callback_query(F.data == "nav:notifications")
async def cb_nav_notifications(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from ..formatters import format_notifications
    from ..keyboards import notifications_keyboard

    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    items = await api.get_notifications(session)
    has_unread = any(not item.get("readAt") for item in items)
    await rich_answer(
        callback.message,
        format_notifications(items),
        reply_markup=notifications_keyboard(has_unread),
    )
    await callback.answer()


@router.callback_query(F.data == "nav:settings")
async def cb_nav_settings(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from .settings import render_settings

    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    await render_settings(callback.message, store, api, session)
    await callback.answer()


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await rich_answer(
        message,
        f"{pe('🇪🇹')} <b>Sovereign Date — Commands</b>\n\n"
        "• /start — Welcome &amp; Sign In\n"
        "• /menu — Open Member Desk hub\n"
        "• /discover — Swipe verified photo cards\n"
        "• /posts — Community posts &amp; date ideas\n"
        "• /matches — Mutual matches\n"
        "• /chats — Private chats &amp; 150 ETB unlock\n"
        "• /profile — View &amp; edit profile\n"
        "• /verify — Fayda National ID verification\n"
        "• /notifications — Alert center\n"
        "• /settings — Account, blocks &amp; logout\n"
        "• /cancel — Exit current chat or form",
    )
