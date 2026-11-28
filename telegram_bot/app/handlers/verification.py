"""Fayda National Identity Verification handlers."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ..api_client import ApiError, BackendApiClient
from ..constants import EFFECT_CONFETTI
from ..formatters import pe
from ..keyboards import main_menu_inline_keyboard, verification_prompt_keyboard
from ..storage import SessionStore
from .helpers import ensure_user_ready, handle_api_error, rich_answer

router = Router(name="verification")


def _verification_prompt_text() -> str:
    return (
        f"{pe('🪪')} <b>Verify with Fayda National ID</b>\n\n"
        "<blockquote>To protect our community from impersonation, fraud, and bad actors, "
        "only Fayda-verified members can discover, like, and match.\n\n"
        "• <b>Fayda National ID Scan</b> — Instant check against Ethiopian registry\n"
        "• <b>Liveness Selfie</b> — Confirms real human presence\n"
        "• <b>Strict Privacy</b> — Raw ID numbers &amp; biometrics are never stored</blockquote>"
    )


@router.message(Command("verify"))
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
        await rich_answer(
            message,
            f"{pe('✅')} <b>Identity Verified! {pe('🇪🇹')}</b>\n\n"
            f"<blockquote>Provider: <b>FAYDA</b>\n"
            f"Reference: <code>{fayda_id}</code>\n"
            f"Status: <b>VERIFIED</b></blockquote>\n\n"
            f"You have full access to Discovery, Likes, Matches, and Chat.",
            reply_markup=main_menu_inline_keyboard(is_verified=True),
        )
        return

    await rich_answer(message, _verification_prompt_text(), reply_markup=verification_prompt_keyboard())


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
            await rich_answer(
                callback.message,
                f"{pe('🎉')} <b>Fayda Verification Approved! {pe('🇪🇹')}</b>\n\n"
                "<blockquote>Your profile is now verified. Tap Discover below to meet verified matches!</blockquote>",
                reply_markup=main_menu_inline_keyboard(is_verified=True),
                message_effect_id=EFFECT_CONFETTI,
            )
        else:
            extra = f"\n\n🔗 Verification Portal: {redirect_url}" if redirect_url else ""
            await rich_answer(
                callback.message,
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
            await rich_answer(
                callback.message,
                f"{pe('✅')} <b>Fayda ID Verified {pe('🇪🇹')}</b>\n"
                "<blockquote>Your account is active and trusted across Sovereign Date.</blockquote>",
                reply_markup=main_menu_inline_keyboard(is_verified=True),
            )
        else:
            await rich_answer(
                callback.message,
                f"{pe('🪪')} <b>Verification Status:</b> <code>{escape(status)}</code>",
                reply_markup=verification_prompt_keyboard(),
            )
    await callback.answer()
