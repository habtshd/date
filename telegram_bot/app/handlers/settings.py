"""Account & security settings handlers."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..constants import MENU_SETTINGS
from ..keyboards import settings_keyboard
from ..storage import SessionStore
from .helpers import ensure_user_ready, handle_api_error

router = Router(name="settings")


@router.message(Command("settings"))
@router.message(F.text == MENU_SETTINGS)
async def cmd_settings(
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
        user = await api.get_me(session)
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return

    phone = escape(str(user.get("phoneNumber") or session.phone_number or "Not connected"))
    badge = "✅ Fayda ID Verified 🇪🇹" if session.is_verified else escape(session.verification_status)
    await message.answer(
        "⚙️ <b>Account & Security Settings</b>\n\n"
        f"📱 <b>Phone:</b> <code>{phone}</code>\n"
        f"🪪 <b>Identity:</b> {badge}\n\n"
        "Select an option below:",
        reply_markup=settings_keyboard(),
    )


@router.callback_query(F.data == "settings:blocks")
async def cb_blocked_users(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    try:
        blocks = await api.get_blocked_users(session)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return

    if not callback.message:
        await callback.answer()
        return

    if not blocks:
        await callback.message.answer("🚫 <b>Blocked Users</b>\n\nYou haven't blocked anyone.")
        await callback.answer()
        return

    rows: list[list[InlineKeyboardButton]] = []
    for b in blocks[:15]:
        uid = str(b.get("blockedUserId") or b.get("userId") or b.get("id") or "")
        name = str(b.get("firstName") or uid or "User")
        if uid:
            rows.append(
                [InlineKeyboardButton(text=f"🔓 Unblock {name}", callback_data=f"safety:unblock:{uid}")]
            )
    await callback.message.answer(
        "🚫 <b>Blocked Users</b>\nTap to unblock:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )
    await callback.answer()


@router.callback_query(F.data == "settings:legal")
async def cb_legal_info(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.answer(
            "🔒 <b>Privacy Policy & Safety Guidelines</b>\n\n"
            "• <b>Zero Biometrics Storage:</b> Only cryptographic Fayda verification status is saved.\n"
            "• <b>Privacy Isolation:</b> Phone numbers and private reports are never shared.\n"
            "• <b>Bidirectional Blocking:</b> Blocking removes visibility across Discovery, Matches, and Chat.\n"
            "• <b>Intentional Conversations:</b> One-time 150 ETB unlock per match."
        )
    await callback.answer()
