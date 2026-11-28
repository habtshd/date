"""Shared helper utilities for Telegram bot handlers."""

from __future__ import annotations

from typing import Optional

from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..keyboards import auth_welcome_keyboard
from ..storage import SessionStore, UserSession


async def get_authenticated_session(
    event: Message | CallbackQuery,
    store: SessionStore,
) -> Optional[UserSession]:
    """Return UserSession if authenticated; otherwise prompt user to sign in."""
    user = event.from_user
    if user is None:
        return None
    session = await store.get(user.id)
    if session.is_authenticated:
        return session

    text = (
        "🔒 <b>Sign In Required</b>\n\n"
        "Please register or sign in with your Ethiopian phone number first."
    )
    if isinstance(event, CallbackQuery):
        if event.message:
            await event.message.answer(text, reply_markup=auth_welcome_keyboard())
        await event.answer("Sign in required", show_alert=False)
    else:
        await event.answer(text, reply_markup=auth_welcome_keyboard())
    return None


async def handle_api_error(
    event: Message | CallbackQuery,
    exc: ApiError,
    store: SessionStore,
    state: Optional[FSMContext] = None,
) -> None:
    """Display friendly API errors and clear session on 401."""
    if exc.is_unauthorized and event.from_user:
        await store.delete(event.from_user.id)
        if state:
            await state.clear()
        msg = "🔐 Your session expired. Please sign in again with /start."
    elif exc.is_verification_required:
        msg = "🪪 Fayda ID verification is required for this action. Run /verify to verify."
    else:
        msg = f"⚠️ {exc.message}"

    if isinstance(event, CallbackQuery):
        if event.message:
            await event.message.answer(msg)
        await event.answer()
    else:
        await event.answer(msg)


async def send_card_message(
    target: Message,
    text: str,
    photo_url: Optional[str] = None,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
) -> None:
    """Send a photo with caption when a valid URL is available, falling back to text."""
    if photo_url and photo_url.startswith(("http://", "https://")) and "localhost" not in photo_url:
        try:
            await target.answer_photo(
                photo=photo_url,
                caption=text[:1024],
                reply_markup=reply_markup,
            )
            return
        except Exception:
            pass
    await target.answer(text, reply_markup=reply_markup)


async def ensure_user_ready(
    event: Message | CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> Optional[UserSession]:
    """Ensure session is authenticated and refresh basic user state if needed."""
    session = await get_authenticated_session(event, store)
    if not session:
        return None
    if not session.user_id:
        try:
            await api.get_me(session)
        except ApiError:
            pass
    return session
