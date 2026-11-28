"""Mutual matches handlers."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from ..api_client import ApiError, BackendApiClient
from ..constants import MENU_MATCHES
from ..formatters import format_match_list
from ..keyboards import matches_list_keyboard
from ..storage import SessionStore
from .helpers import ensure_user_ready, handle_api_error

router = Router(name="matches")


@router.message(Command("matches"))
@router.message(F.text == MENU_MATCHES)
async def cmd_matches(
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
        matches = await api.get_matches(session)
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return
    await message.answer(format_match_list(matches), reply_markup=matches_list_keyboard(matches))


@router.callback_query(F.data == "match:refresh")
async def cb_refresh_matches(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    try:
        matches = await api.get_matches(session)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return
    if callback.message:
        await callback.message.answer(
            format_match_list(matches), reply_markup=matches_list_keyboard(matches)
        )
    await callback.answer("Updated")


@router.callback_query(F.data.startswith("match:unmatch:"))
async def cb_unmatch(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    match_id = callback.data.split(":", 2)[2]
    try:
        await api.unmatch(session, match_id)
        matches = await api.get_matches(session)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return

    if callback.message:
        await callback.message.answer(
            "💔 Unmatched.\n\n" + format_match_list(matches),
            reply_markup=matches_list_keyboard(matches),
        )
    await callback.answer("Unmatched")
