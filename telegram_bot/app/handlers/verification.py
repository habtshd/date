"""Fayda National Identity Verification handlers."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..constants import EFFECT_CONFETTI
from ..formatters import pe
from ..keyboards import back_to_menu_row, ibtn, main_menu_inline_keyboard, verification_prompt_keyboard
from ..states import VerificationStates
from ..storage import SessionStore
from .helpers import ensure_user_ready, handle_api_error, rich_answer

router = Router(name="verification")


async def prompt_fayda_id_entry(target: Message, state: FSMContext) -> None:
    await state.set_state(VerificationStates.waiting_for_fayda_id)
    await rich_answer(
        target,
        f"{pe('🪪')} <b>Step 2 of 2: Enter Your Fayda FAN / ID Number</b>\n\n"
        "<blockquote>Type your Ethiopian Fayda ID number (e.g. <code>FAN-8492-ET</code> or 12-digit FIN) "
        "to verify your identity, or tap Quick Demo Verify for local testing.</blockquote>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Quick Verify (Demo FAN)", "verify:demo_confirm", emoji="✅", style="success")],
                [ibtn("Cancel", "nav:cancel", emoji="❌", style="danger")],
            ]
        ),
    )


async def _run_fayda_verification(
    target: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session,
    fayda_id: str | None = None,
) -> None:
    try:
        res = await api.start_verification(
            session, provider="FAYDA", fayda_id_number=fayda_id
        )
    except ApiError as exc:
        await handle_api_error(target, exc, store, state)
        return

    await state.clear()
    status = str(res.get("status") or session.verification_status).upper()
    redirect_url = res.get("redirectUrl")

    if status == "VERIFIED" or session.is_verified:
        await rich_answer(
            target,
            f"{pe('🎉')} <b>Fayda Verification Approved! {pe('🇪🇹')}</b>\n\n"
            "<blockquote>All features are now unlocked! You can view clear photos, swipe &amp; like profiles, "
            "unlock conversations, and chat directly.</blockquote>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        ibtn("Swipe Clear Profiles", "nav:discover", emoji="🔍", style="success"),
                        ibtn("Open Chats", "nav:chats", emoji="💬", style="primary"),
                    ],
                    [
                        ibtn("My Matches", "nav:matches", emoji="💖"),
                        ibtn("Home Hub", "nav:menu", emoji="🌟"),
                    ],
                ]
            ),
            message_effect_id=EFFECT_CONFETTI,
        )
    else:
        extra = f"\n\n🔗 Verification Portal: {redirect_url}" if redirect_url else ""
        await rich_answer(
            target,
            f"⏳ <b>Verification Status: {escape(status)}</b>{extra}\n\n"
            "Tap <b>Check Status</b> once you complete the Fayda check.",
            reply_markup=verification_prompt_keyboard(),
        )


@router.message(Command("verify"))
async def cmd_verify(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    if not session.is_authenticated:
        await rich_answer(
            message,
            f"{pe('🪪')} <b>Verify with Fayda National ID</b>\n\n"
            "<blockquote>To unlock clear photos, liking, and chatting, verify your phone and Fayda ID.</blockquote>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Start Fayda Verification", "verify:gate_start", emoji="🪪", style="success")],
                    back_to_menu_row(),
                ]
            ),
        )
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
            f"• <b>Provider:—</b> FAYDA\n"
            f"• <b>Reference:—</b> <code>{fayda_id}</code>\n"
            f"• <b>Status:—</b> <b>VERIFIED</b>\n\n"
            "You have full access to Discovery, Likes, Matches, and Chat.",
            reply_markup=main_menu_inline_keyboard(is_verified=True, is_authenticated=True),
        )
        return

    await prompt_fayda_id_entry(message, state)


@router.callback_query(F.data == "verify:start")
async def cb_start_verification(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    if callback.message:
        await prompt_fayda_id_entry(callback.message, state)
    await callback.answer()


@router.callback_query(VerificationStates.waiting_for_fayda_id, F.data == "verify:demo_confirm")
async def cb_demo_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    await _run_fayda_verification(
        callback.message, state, store, api, session, fayda_id="FAN-8492-ET"
    )
    await callback.answer("Verified!")


@router.message(VerificationStates.waiting_for_fayda_id, F.text)
async def msg_fayda_id(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session:
        return
    fan = (message.text or "").strip()
    if len(fan) < 4:
        await message.answer("⚠️ Please enter a valid Fayda ID / FAN number (at least 4 characters).")
        return
    await _run_fayda_verification(message, state, store, api, session, fayda_id=fan)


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
                reply_markup=main_menu_inline_keyboard(is_verified=True, is_authenticated=True),
            )
        else:
            await rich_answer(
                callback.message,
                f"{pe('🪪')} <b>Verification Status:</b> <code>{escape(status)}</code>",
                reply_markup=verification_prompt_keyboard(),
            )
    await callback.answer()
