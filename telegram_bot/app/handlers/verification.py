"""Fayda National Identity Verification handlers."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ..api_client import ApiError, BackendApiClient
from ..constants import MENU_VERIFY
from ..keyboards import main_menu_keyboard, verification_prompt_keyboard
from ..storage import SessionStore
from .helpers import ensure_user_ready, handle_api_error

router = Router(name="verification")


VERIFICATION_PROMPT_TEXT = (
    "🪪 <b>Verify with Fayda National ID</b>\n\n"
    "To protect our community from impersonation, fraud, and bad actors, "
    "only Fayda-verified members can discover, like, and match.\n\n"
    "• <b>Fayda National ID Scan</b> — Instant check against Ethiopian registry\n"
    "• <b>Liveness Selfie</b> — Confirms real human presence\n"
    "• <b>Strict Privacy</b> — Raw ID numbers & biometrics are never stored"
)


@router.message(Command("verify"))
@router.message(F.text == MENU_VERIFY)
async def cmd_verify(
    message: Message,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session:
        return

    try:
        status_data = await api.get_verification_status(session)
    except ApiError as exc:
        await handle_api_error(message, exc, store)
        return

    if session.is_verified:
        fayda_id = escape(str(status_data.get("faydaIdNumber") or "Verified"))
        await message.answer(
            f"✅ <b>Identity Verified! 🇪🇹</b>\n\n"
            f"Provider: <b>FAYDA</b>\n"
            f"Reference: <code>{fayda_id}</code>\n"
            f"Status: <b>VERIFIED</b>\n\n"
            f"You have full access to Discovery, Likes, Matches, and Chat.",
            reply_markup=main_menu_keyboard(is_verified=True),
        )
        return

    await message.answer(VERIFICATION_PROMPT_TEXT, reply_markup=verification_prompt_keyboard())


@router.callback_query(F.data == "verify:start")
async def cb_start_verification(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return

    try:
        res = await api.start_verification(session, provider="FAYDA")
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return

    status = str(res.get("status") or session.verification_status).upper()
    redirect_url = res.get("redirectUrl")

    if callback.message:
        if status == "VERIFIED" or session.is_verified:
            await callback.message.answer(
                "🎉 <b>Fayda Verification Approved! 🇪🇹</b>\n\n"
                "Your profile is now verified. Tap <b>🔍 Discover</b> to meet verified matches!",
                reply_markup=main_menu_keyboard(is_verified=True),
            )
        else:
            extra = f"\n\n🔗 Verification Portal: {redirect_url}" if redirect_url else ""
            await callback.message.answer(
                f"⏳ <b>Verification Status: {escape(status)}</b>{extra}\n\n"
                "Tap <b>Check Status</b> once you complete the Fayda check.",
                reply_markup=verification_prompt_keyboard(),
            )
    await callback.answer()


@router.callback_query(F.data == "verify:status")
async def cb_check_verification_status(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return

    try:
        res = await api.get_verification_status(session)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return

    status = str(res.get("status") or session.verification_status).upper()
    if callback.message:
        if status == "VERIFIED" or session.is_verified:
            await callback.message.answer(
                "✅ <b>Fayda ID Verified 🇪🇹</b>\n"
                "Your account is active and trusted across Sovereign Date.",
                reply_markup=main_menu_keyboard(is_verified=True),
            )
        else:
            await callback.message.answer(
                f"🪪 <b>Verification Status:</b> <code>{escape(status)}</code>",
                reply_markup=verification_prompt_keyboard(),
            )
    await callback.answer()
