"""Notification center handlers."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from ..api_client import ApiError, BackendApiClient
from ..formatters import format_notifications, pe
from ..keyboards import notifications_keyboard
from ..storage import SessionStore
from .helpers import ensure_user_ready, handle_api_error, rich_answer

router = Router(name="notifications")


@router.message(Command("notifications"))
async def cmd_notifications(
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
        items = await api.get_notifications(session)
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return
    has_unread = any(not item.get("readAt") for item in items)
    await rich_answer(
        message,
        format_notifications(items),
        reply_markup=notifications_keyboard(has_unread),
    )


@router.callback_query(F.data == "notif:refresh")
async def cb_refresh_notifications(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    try:
        items = await api.get_notifications(session)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return
    has_unread = any(not item.get("readAt") for item in items)
    if callback.message:
        await rich_answer(
            callback.message,
            format_notifications(items),
            reply_markup=notifications_keyboard(has_unread),
        )
    await callback.answer("Refreshed")


@router.callback_query(F.data == "notif:read_all")
async def cb_mark_all_read(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    try:
        await api.mark_all_notifications_read(session)
    except ApiError:
        pass
    if callback.message:
        await rich_answer(callback.message, f"{pe('✅')} All notifications marked as read.")
    await callback.answer("Updated")
