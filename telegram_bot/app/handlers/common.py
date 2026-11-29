"""Common navigation commands and in-text inline hub routing."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, ReplyKeyboardRemove

from ..api_client import ApiError, BackendApiClient
from ..constants import EFFECT_HEART
from ..formatters import format_hub_message, format_match_list, format_notifications, pe
from ..keyboards import (
    auth_welcome_keyboard,
    back_to_menu_row,
    ibtn,
    main_menu_inline_keyboard,
    matches_list_keyboard,
    notifications_keyboard,
)
from ..storage import SessionStore
from .helpers import ensure_user_ready, require_fayda_verified, rich_answer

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
    if remove_reply_kb:
        msg = await target.answer("✨", reply_markup=ReplyKeyboardRemove())
        try:
            await msg.delete()
        except Exception:
            pass
    await rich_answer(
        target,
        format_hub_message(
            phone=session.phone_number,
            is_verified=session.is_verified,
            is_authenticated=session.is_authenticated,
        ),
        reply_markup=main_menu_inline_keyboard(
            is_verified=session.is_verified,
            is_authenticated=session.is_authenticated,
        ),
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
    await send_main_hub(message, store, message.from_user.id, remove_reply_kb=True)


@router.callback_query(F.data == "nav:cancel")
async def cb_cancel(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    await state.clear()
    if callback.from_user and callback.message:
        await send_main_hub(callback.message, store, callback.from_user.id)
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


@router.callback_query(F.data == "nav:features")
async def cb_features(callback: CallbackQuery, store: SessionStore) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    verify_cb = "verify:start" if session.is_authenticated else "verify:gate_start"
    await rich_answer(
        callback.message,
        f"{pe('🌟')} <b>How Sovereign Date Works</b>\n\n"
        f"• {pe('🔍')} <b>1. Explore &amp; Get Inspired:—</b> Preview member profiles &amp; read Ethiopian community posts right away.\n"
        f"• {pe('🪪')} <b>2. Verify with Fayda ID:—</b> Confirm your Ethiopian National ID to unblur photos, like profiles, and prove you're real.\n"
        f"• {pe('💖')} <b>3. Match &amp; Unlock Chat:—</b> When you both like each other, unlock private chat once (150 ETB via Chapa, Telebirr, or Bank) and talk freely.\n"
        f"• {pe('💎')} <b>4. Zero Catfish Guarantee:—</b> Raw IDs &amp; biometrics are never stored or shared.\n\n"
        f"{pe('✨')} <i>Ready to explore or verify?</i>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    ibtn("Preview Profiles", "nav:discover", emoji="🔍", style="primary"),
                    ibtn("Read Posts", "nav:posts", emoji="💡", style="primary"),
                ],
                [
                    ibtn(
                        "Fayda Verified ✅" if session.is_verified else "Verify with Fayda ID",
                        "verify:status" if session.is_verified else verify_cb,
                        emoji="🪪",
                        style="success",
                    )
                ],
                back_to_menu_row(),
            ]
        ),
    )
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
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if session.is_authenticated:
        try:
            await api.get_me(session)
        except ApiError:
            pass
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
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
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
    await state.clear()
    session = await require_fayda_verified(
        callback, store, api, action_label="view your matches"
    )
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
    session = await require_fayda_verified(
        callback, store, api, action_label="start chatting with matches"
    )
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
        "• /start — Open Member Desk &amp; explore features\n"
        "• /menu — Open Member Desk hub\n"
        "• /discover — Swipe profiles (preview or verified)\n"
        "• /posts — Community posts &amp; date ideas\n"
        "• /verify — Fayda National ID verification\n"
        "• /matches — Mutual matches (Fayda verified)\n"
        "• /chats — Private chats &amp; 150 ETB unlock\n"
        "• /profile — View &amp; edit profile\n"
        "• /notifications — Alert center\n"
        "• /settings — Account, blocks &amp; logout\n"
        "• /cancel — Exit current chat or form",
    )
