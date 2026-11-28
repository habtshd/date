"""Authentication handlers: /start, Phone OTP login, and Logout (inline-first)."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from ..api_client import ApiError, BackendApiClient
from ..config import Settings
from ..constants import EFFECT_CONFETTI, EFFECT_HEART
from ..formatters import format_hub_message, normalize_ethiopian_phone, pe
from ..keyboards import (
    auth_welcome_keyboard,
    main_menu_inline_keyboard,
    otp_helper_keyboard,
    share_phone_keyboard,
)
from ..states import AuthStates, OnboardingStates
from ..storage import SessionStore
from ..ws_listener import WebSocketManager
from .helpers import handle_api_error, rich_answer

router = Router(name="auth")


def _welcome_text() -> str:
    return (
        f"{pe('🇪🇹')} <b>Sovereign Date — Ethiopia</b>\n\n"
        "<i>Meaningful Dating, Built on Trust.</i>\n\n"
        f"• {pe('🪪')} <b>Fayda ID Verified:—</b> Zero catfish, verified humans only\n"
        f"• {pe('💎')} <b>Private &amp; Protected:—</b> Your data stays secure\n"
        f"• {pe('💖')} <b>Intentional Matching:—</b> Serious Ethiopian connections\n\n"
        f"{pe('✨')} <i>Tap below to begin:-</i>"
    )


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    if message.from_user is None:
        return

    clr = await message.answer("✨", reply_markup=ReplyKeyboardRemove())
    try:
        await clr.delete()
    except Exception:
        pass

    session = await store.get(message.from_user.id)
    if not session.is_authenticated:
        await rich_answer(message, _welcome_text(), reply_markup=auth_welcome_keyboard())
        return

    try:
        await api.get_me(session)
    except ApiError as exc:
        if exc.is_unauthorized:
            await store.delete(message.from_user.id)
            await rich_answer(message, _welcome_text(), reply_markup=auth_welcome_keyboard())
            return

    await rich_answer(
        message,
        format_hub_message(session.phone_number, session.is_verified),
        reply_markup=main_menu_inline_keyboard(is_verified=session.is_verified),
        message_effect_id=EFFECT_HEART,
    )


@router.callback_query(F.data == "auth:start")
async def cb_start_auth(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AuthStates.waiting_for_phone)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('📱')} <b>Enter Your Ethiopian Phone Number</b>\n\n"
            "Tap <b>Share My Phone Number</b> below or type it directly "
            "(e.g. <code>+251911223344</code> or <code>0911223344</code>).",
            reply_markup=share_phone_keyboard(),
        )
    await callback.answer()


@router.message(AuthStates.waiting_for_phone, F.text == "❌ Cancel")
async def cancel_phone_input(
    message: Message,
    state: FSMContext,
    store: SessionStore,
) -> None:
    await state.clear()
    clr = await message.answer("Cancelled.", reply_markup=ReplyKeyboardRemove())
    try:
        await clr.delete()
    except Exception:
        pass
    session = await store.get(message.from_user.id) if message.from_user else None
    if session and session.is_authenticated:
        await rich_answer(
            message,
            format_hub_message(session.phone_number, session.is_verified),
            reply_markup=main_menu_inline_keyboard(session.is_verified),
        )
    else:
        await rich_answer(message, _welcome_text(), reply_markup=auth_welcome_keyboard())


@router.message(AuthStates.waiting_for_phone, F.contact)
@router.message(AuthStates.waiting_for_phone, F.text)
async def process_phone(
    message: Message,
    state: FSMContext,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    raw_phone = message.contact.phone_number if message.contact else (message.text or "")
    phone = normalize_ethiopian_phone(raw_phone, settings.default_country_code)
    if not phone:
        await rich_answer(
            message,
            "⚠️ Invalid phone number. Please send a valid Ethiopian number like "
            "<code>+251911223344</code> or <code>0911223344</code>.",
        )
        return

    try:
        resp = await api.send_otp(phone)
    except ApiError as exc:
        await message.answer(f"⚠️ Could not send OTP: {exc.message}")
        return

    clr = await message.answer("📩", reply_markup=ReplyKeyboardRemove())
    try:
        await clr.delete()
    except Exception:
        pass

    await state.update_data(phone_number=phone)
    await state.set_state(AuthStates.waiting_for_otp)

    demo_code = str(resp.get("demoCode")) if resp.get("demoCode") else None
    demo_hint = f"\n\n{pe('💡')} <i>Dev test code:</i> <code>{escape(demo_code)}</code>" if demo_code else ""

    await rich_answer(
        message,
        f"📩 <b>Verification Code Sent</b>\n\n"
        f"Enter the 6-digit OTP code sent to <code>{escape(phone)}</code>.{demo_hint}",
        reply_markup=otp_helper_keyboard(demo_code),
    )


@router.message(AuthStates.waiting_for_otp, F.text)
async def process_otp(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    ws_manager: WebSocketManager,
) -> None:
    if message.from_user is None:
        return
    code = (message.text or "").strip()
    if len(code) < 4 or not code.isdigit():
        await message.answer("⚠️ Please enter the numeric OTP code (e.g. <code>123456</code>).")
        return

    data = await state.get_data()
    phone = str(data.get("phone_number") or "")
    session = await store.get(message.from_user.id)

    try:
        session = await api.verify_otp(session, phone, code)
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return

    await ws_manager.ensure_connected(session)

    profile = None
    try:
        profile = await api.get_profile(session)
    except ApiError:
        pass

    if profile is None or not session.has_profile:
        await state.set_state(OnboardingStates.waiting_for_first_name)
        await rich_answer(
            message,
            f"{pe('✅')} <b>Phone Verified!</b>\n\n"
            "Let's set up your dating profile (Step 1 of 5).\n"
            "What is your <b>First Name</b>?",
            message_effect_id=EFFECT_CONFETTI,
        )
        return

    await state.clear()
    await rich_answer(
        message,
        format_hub_message(session.phone_number, session.is_verified),
        reply_markup=main_menu_inline_keyboard(is_verified=session.is_verified),
        message_effect_id=EFFECT_CONFETTI,
    )


@router.callback_query(F.data == "auth:logout_confirm")
async def cb_logout(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    ws_manager: WebSocketManager,
) -> None:
    if callback.from_user is None:
        return
    session = await store.get(callback.from_user.id)
    await ws_manager.disconnect(callback.from_user.id)
    await api.logout(session)
    await state.clear()
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('👋')} <b>Logged Out</b>\n\nTap below anytime to sign back in.",
            reply_markup=auth_welcome_keyboard(),
        )
    await callback.answer("Logged out")


@router.message(Command("logout"))
async def cmd_logout(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    ws_manager: WebSocketManager,
) -> None:
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    await ws_manager.disconnect(message.from_user.id)
    await api.logout(session)
    await state.clear()
    await rich_answer(
        message,
        f"{pe('👋')} <b>Logged Out</b>\n\nTap below anytime to sign back in.",
        reply_markup=auth_welcome_keyboard(),
    )
