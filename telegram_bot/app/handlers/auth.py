"""Authentication handlers: 3-portal entry on /start, Phone OTP login, and Logout."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, ReplyKeyboardRemove

from ..api_client import ApiError, BackendApiClient
from ..config import Settings
from ..constants import EFFECT_CONFETTI, EFFECT_HEART
from ..formatters import (
    format_hub_message,
    format_portal_selector,
    format_spec_welcome_message,
    normalize_ethiopian_phone,
    pe,
)
from ..keyboards import (
    ibtn,
    main_menu_inline_keyboard,
    otp_helper_keyboard,
    portal_selector_keyboard,
    share_phone_keyboard,
    standard_main_menu_keyboard,
)
from ..states import AuthStates, OnboardingStates
from ..storage import SessionStore
from ..ws_listener import WebSocketManager
from .helpers import handle_api_error, rich_answer

router = Router(name="auth")


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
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
    if session.is_authenticated:
        try:
            await api.get_me(session)
        except ApiError as exc:
            if exc.is_unauthorized:
                await store.delete(message.from_user.id)
                session = await store.get(message.from_user.id)

    show_admin = settings.is_admin_user(message.from_user.id, message.from_user.username)

    # Clear unauthorized admin portal state if user is not an admin ID/username
    if session.portal == "ADMIN" and not show_admin:
        session.portal = ""
        session.is_admin = False
        session.admin_token = ""
        await store.save(session)

    # Once Fayda-verified in Men/Women portal (non-admin), portal & gender are locked:
    # go straight to their verified portal without offering a portal switch.
    if session.fayda_gender in ("MALE", "FEMALE") and not show_admin:
        expected_portal = "MEN" if session.fayda_gender == "MALE" else "WOMEN"
        if session.portal != expected_portal:
            session.portal = expected_portal
            await store.save(session)

    # Initial Bot Experience matching Project Spec Section 2
    welcome_text = format_spec_welcome_message()
    welcome_kb = standard_main_menu_keyboard(is_verified=session.is_verified)

    if show_admin:
        # Include quick Admin Command Portal button for authorized administrators
        rows = list(welcome_kb.inline_keyboard)
        rows.append([ibtn("Admin Command Desk", "admin:metrics", emoji="🛡", style="danger")])
        welcome_kb = InlineKeyboardMarkup(inline_keyboard=rows)

    await rich_answer(
        message,
        welcome_text,
        reply_markup=welcome_kb,
        message_effect_id=EFFECT_HEART,
    )


@router.callback_query(F.data.in_({"auth:start", "verify:gate_start"}))
async def cb_start_auth(callback: CallbackQuery, state: FSMContext) -> None:
    is_fayda_gate = callback.data == "verify:gate_start"
    await state.update_data(after_otp_verify_fayda=is_fayda_gate)
    await state.set_state(AuthStates.waiting_for_phone)
    if callback.message:
        title = (
            f"{pe('🪪')} <b>Step 1 of 2: Link Your Phone for Fayda Verification</b>"
            if is_fayda_gate
            else f"{pe('📱')} <b>Enter Your Ethiopian Phone Number</b>"
        )
        await rich_answer(
            callback.message,
            f"{title}\n\n"
            "Tap <b>📲 Share My Phone Number</b> below for <b>instant verification</b> (no SMS OTP required) "
            "or type your number directly (e.g. <code>+251911223344</code> or <code>0911223344</code>).",
            reply_markup=share_phone_keyboard(),
        )
    await callback.answer()


@router.message(AuthStates.waiting_for_phone, F.text == "❌ Cancel")
async def cancel_phone_input(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    settings: Settings,
) -> None:
    await state.clear()
    clr = await message.answer("Cancelled.", reply_markup=ReplyKeyboardRemove())
    try:
        await clr.delete()
    except Exception:
        pass
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    show_admin = settings.is_admin_user(message.from_user.id, message.from_user.username)
    if not session.portal:
        await rich_answer(
            message,
            format_portal_selector(show_admin=show_admin),
            reply_markup=portal_selector_keyboard(show_admin=show_admin),
        )
        return
    await rich_answer(
        message,
        format_hub_message(
            phone=session.phone_number,
            is_verified=session.is_verified,
            is_authenticated=session.is_authenticated,
            portal=session.portal,
        ),
        reply_markup=main_menu_inline_keyboard(
            is_verified=session.is_verified,
            is_authenticated=session.is_authenticated,
            portal=session.portal,
        ),
    )


async def _complete_auth_success(
    message: Message,
    state: FSMContext,
    session: Any,
    api: BackendApiClient,
    ws_manager: WebSocketManager,
    notice_title: str = "Phone Verified!",
) -> None:
    await ws_manager.ensure_connected(session)

    # Route unverified users straight to Fayda ID verification so Name, Gender & Age
    # are extracted and locked automatically without asking manual onboarding questions
    if not session.is_verified:
        from .verification import prompt_fayda_id_entry

        await prompt_fayda_id_entry(message, state)
        return

    profile = None
    try:
        profile = await api.get_profile(session)
    except ApiError:
        pass

    has_photo = bool(
        profile
        and (
            profile.get("photos")
            or profile.get("primaryPhoto")
            or profile.get("primaryPhotoId")
            or profile.get("photoUrl")
            or profile.get("photo")
        )
    )

    if profile is None or not session.has_profile or not has_photo:
        await state.set_state(OnboardingStates.waiting_for_photo)
        await rich_answer(
            message,
            f"{pe('📸')} <b>Upload Your Personal Image (Mandatory)</b>\n\n"
            "Your identity is verified by Fayda. "
            "Uploading a personal image is mandatory to complete your profile (100%) and explore matches.\n\n"
            "Please send a clear photo of yourself now 📸",
            message_effect_id=EFFECT_CONFETTI,
        )
        return

    await state.clear()
    await rich_answer(
        message,
        format_hub_message(
            phone=session.phone_number,
            is_verified=session.is_verified,
            is_authenticated=session.is_authenticated,
            portal=session.portal,
        ),
        reply_markup=main_menu_inline_keyboard(
            is_verified=session.is_verified,
            is_authenticated=session.is_authenticated,
            portal=session.portal,
        ),
        message_effect_id=EFFECT_CONFETTI,
    )


@router.message(AuthStates.waiting_for_phone, F.contact)
async def process_contact(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
    ws_manager: WebSocketManager,
) -> None:
    if message.from_user is None or message.contact is None:
        return

    # Verify the shared contact actually belongs to this Telegram user (anti-spoofing)
    if message.contact.user_id != message.from_user.id:
        await rich_answer(
            message,
            "⚠️ <b>Security Notice:</b> Please share your own contact using the "
            "<b>📲 Share My Phone Number</b> button below.",
            reply_markup=share_phone_keyboard(),
        )
        return

    raw_phone = message.contact.phone_number or ""
    phone = normalize_ethiopian_phone(raw_phone, settings.default_country_code)
    if not phone:
        await rich_answer(
            message,
            "⚠️ Invalid phone number format in contact card. Please provide a valid Ethiopian number.",
            reply_markup=share_phone_keyboard(),
        )
        return

    clr = await message.answer("🔄 Verifying your phone number...", reply_markup=ReplyKeyboardRemove())
    try:
        await clr.delete()
    except Exception:
        pass

    session = await store.get(message.from_user.id)
    try:
        session = await api.verify_telegram_contact(
            session=session,
            phone_number=phone,
            telegram_user_id=message.from_user.id,
            username=message.from_user.username,
            first_name=message.from_user.full_name,
        )
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return

    await _complete_auth_success(
        message,
        state,
        session,
        api,
        ws_manager,
        notice_title="Phone Verified via Telegram!",
    )


@router.message(AuthStates.waiting_for_phone, F.text)
async def process_phone(
    message: Message,
    state: FSMContext,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    raw_phone = message.text or ""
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

    await rich_answer(
        message,
        f"📩 <b>Verification Code Sent</b>\n\n"
        f"Enter the 6-digit OTP code sent to <code>{escape(phone)}</code>.",
        reply_markup=otp_helper_keyboard(),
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
        session = await api.verify_otp(
            session,
            phone,
            code,
            telegram_user_id=message.from_user.id,
            username=message.from_user.username,
            first_name=message.from_user.full_name,
        )
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return

    await _complete_auth_success(
        message,
        state,
        session,
        api,
        ws_manager,
        notice_title="Phone Verified!",
    )


@router.callback_query(F.data == "auth:logout_confirm")
async def cb_logout(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    ws_manager: WebSocketManager,
    settings: Settings,
) -> None:
    if callback.from_user is None:
        return
    session = await store.get(callback.from_user.id)
    await ws_manager.disconnect(callback.from_user.id)
    await api.logout(session)
    await state.clear()
    show_admin = settings.is_admin_user(callback.from_user.id, callback.from_user.username)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('👋')} <b>Logged Out</b>\n\nChoose a portal below:",
            reply_markup=portal_selector_keyboard(show_admin=show_admin),
        )
    await callback.answer("Logged out")


@router.message(Command("logout"))
async def cmd_logout(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    ws_manager: WebSocketManager,
    settings: Settings,
) -> None:
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    await ws_manager.disconnect(message.from_user.id)
    await api.logout(session)
    await state.clear()
    show_admin = settings.is_admin_user(message.from_user.id, message.from_user.username)
    await rich_answer(
        message,
        f"{pe('👋')} <b>Logged Out</b>\n\nChoose a portal below:",
        reply_markup=portal_selector_keyboard(show_admin=show_admin),
    )
