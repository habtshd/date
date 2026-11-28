"""Discovery feed, likes, passes, and match celebration handlers."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..constants import MENU_DISCOVER
from ..formatters import extract_photo_url, format_discovery_card
from ..keyboards import discovery_card_keyboard, match_celebration_keyboard
from ..storage import SessionStore, UserSession
from .helpers import ensure_user_ready, handle_api_error, send_card_message

router = Router(name="discovery")


async def _show_current_profile(
    target: Message,
    session: UserSession,
    store: SessionStore,
    is_preview: bool,
) -> None:
    profiles = session.discovery_profiles
    idx = session.discovery_index

    if not profiles or idx >= len(profiles):
        await target.answer(
            "✨ <b>You're all caught up!</b>\n\n"
            "No more profiles right now. Tap below to refresh the discovery feed.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="🔄 Refresh Feed", callback_data="disc:refresh")]
                ]
            ),
        )
        return

    profile = profiles[idx]
    target_user_id = str(profile.get("userId") or profile.get("id") or "")
    text = format_discovery_card(profile, idx, len(profiles), is_preview=is_preview)
    photo_url = extract_photo_url(profile)
    kb = discovery_card_keyboard(target_user_id, is_preview=is_preview)
    await send_card_message(target, text, photo_url=photo_url, reply_markup=kb)


async def _load_and_show_feed(
    target: Message,
    session: UserSession,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    is_preview = not session.is_verified
    profiles = await api.get_discovery(session, preview_only=is_preview)
    session.discovery_profiles = profiles
    session.discovery_index = 0
    await store.save(session)
    await _show_current_profile(target, session, store, is_preview=is_preview)


@router.message(Command("discover"))
@router.message(F.text == MENU_DISCOVER)
async def cmd_discover(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await ensure_user_ready(message, store, api)
    if not session:
        return
    try:
        await api.get_me(session)
        await _load_and_show_feed(message, session, store, api)
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)


@router.callback_query(F.data == "verify:preview")
async def cb_preview_feed(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    try:
        profiles = await api.get_discovery(session, preview_only=True)
        session.discovery_profiles = profiles
        session.discovery_index = 0
        await store.save(session)
        if callback.message:
            await _show_current_profile(callback.message, session, store, is_preview=True)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return
    await callback.answer()


@router.callback_query(F.data == "disc:refresh")
async def cb_refresh_feed(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    try:
        if callback.message:
            await _load_and_show_feed(callback.message, session, store, api)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return
    await callback.answer("Refreshed")


@router.callback_query(F.data == "disc:next")
async def cb_next_profile(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    if callback.message:
        await _show_current_profile(callback.message, session, store, is_preview=not session.is_verified)
    await callback.answer()


@router.callback_query(F.data.startswith("disc:like:"))
async def cb_like_profile(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return

    target_user_id = callback.data.split(":", 2)[2]
    current_profile = (
        session.discovery_profiles[session.discovery_index]
        if session.discovery_index < len(session.discovery_profiles)
        else {}
    )
    target_name = escape(str(current_profile.get("firstName") or "your match"))

    try:
        res = await api.like_user(session, target_user_id)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return

    session.discovery_index += 1
    await store.save(session)

    if callback.message:
        if res.get("matched"):
            conv_id = str(res.get("conversationId") or "")
            await callback.message.answer(
                f"💖 <b>It's a Match!</b>\n\n"
                f"You and <b>{target_name}</b> liked each other!\n"
                f"Unlock your private conversation to start chatting.",
                reply_markup=match_celebration_keyboard(conv_id),
            )
            await callback.answer("It's a Match! 💖")
            return

        await _show_current_profile(
            callback.message, session, store, is_preview=not session.is_verified
        )
    await callback.answer("Liked ❤️")


@router.callback_query(F.data.startswith("disc:pass:"))
async def cb_pass_profile(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return

    target_user_id = callback.data.split(":", 2)[2]
    if session.is_verified:
        try:
            await api.pass_user(session, target_user_id)
        except ApiError:
            pass

    session.discovery_index += 1
    await store.save(session)

    if callback.message:
        await _show_current_profile(
            callback.message, session, store, is_preview=not session.is_verified
        )
    await callback.answer("Passed")
