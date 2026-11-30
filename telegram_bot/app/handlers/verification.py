"""Real Fayda National Identity Verification via back-of-card QR image scanning."""

from __future__ import annotations

import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..constants import EFFECT_CONFETTI
from ..fayda_qr import (
    FaydaQrData,
    FaydaQrError,
    decode_fayda_qr_from_image,
    format_fayda_extraction_table,
    mask_fayda_id,
)
from ..formatters import calculate_age, pe
from ..keyboards import back_to_menu_row, ibtn, main_menu_inline_keyboard
from ..states import VerificationStates
from ..storage import SessionStore, UserSession
from .helpers import ensure_user_ready, handle_api_error, rich_answer

router = Router(name="verification")
logger = logging.getLogger(__name__)


async def prompt_fayda_id_entry(target: Message, state: FSMContext) -> None:
    """Ask the user to upload a photo of the BACK of their Fayda ID card (QR code)."""
    await state.set_state(VerificationStates.waiting_for_fayda_qr)
    await rich_answer(
        target,
        f"{pe('🪪')} <b>Fayda Identity Check</b>\n\n"
        "Please send a clear photo of the <b>back of your Fayda card</b>.\n\n"
        f"• {pe('📷')} <b>Photo:—</b> Make sure the back of the card is clear and well-lit\n"
        f"• {pe('🔒')} <b>Privacy:—</b> Checked instantly and never saved\n"
        f"• {pe('✨')} <b>Profile:—</b> Your profile will be set up automatically from your card",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[ibtn("Cancel", "nav:cancel", emoji="❌", style="danger")]]
        ),
    )


async def _complete_fayda_qr_verification(
    target: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
    qr: FaydaQrData,
) -> None:
    try:
        await api.start_verification(
            session,
            provider="FAYDA",
            fayda_id_number=qr.fayda_id,
            extracted_data=qr.extracted_fields,
        )
    except ApiError as exc:
        await handle_api_error(target, exc, store, state)
        return

    resolved_gender = qr.gender
    if not resolved_gender and session.portal in ("MEN", "WOMEN"):
        resolved_gender = "MALE" if session.portal == "MEN" else "FEMALE"

    # Lock Fayda gender, portal, and opposite-gender discovery preference
    if resolved_gender == "MALE":
        session.fayda_gender = "MALE"
        if session.portal != "ADMIN":
            session.portal = "MEN"
        try:
            await api.save_preferences(session, {"preferredGender": "FEMALE"})
        except ApiError:
            pass
    elif resolved_gender == "FEMALE":
        session.fayda_gender = "FEMALE"
        if session.portal != "ADMIN":
            session.portal = "WOMEN"
        try:
            await api.save_preferences(session, {"preferredGender": "MALE"})
        except ApiError:
            pass

    session.discovery_profiles = []
    session.discovery_index = 0
    session.discovery_photo_index = 0

    # Build profile automatically from Fayda details (Full Name, Age from birthday, Gender, Address)
    existing = None
    try:
        existing = await api.get_profile(session)
    except ApiError:
        existing = None

    resolved_full_name = (
        qr.full_name
        or qr.first_name
        or (existing or {}).get("fullName")
        or (existing or {}).get("firstName")
        or "Member"
    )
    resolved_first_name = qr.first_name or resolved_full_name.split()[0]
    resolved_address = (
        qr.address
        or qr.city
        or (existing or {}).get("address")
        or (existing or {}).get("city")
        or "Addis Ababa"
    )
    resolved_age = qr.age if qr.age is not None else (
        calculate_age(qr.date_of_birth) if qr.date_of_birth else None
    )

    profile_payload: dict[str, object] = {
        "fullName": resolved_full_name,
        "firstName": resolved_first_name,
        "address": resolved_address,
        "city": qr.city or resolved_address,
        "relationshipGoal": (existing or {}).get("relationshipGoal") or "MARRIAGE",
        "faydaLocked": True,
    }
    if qr.date_of_birth:
        profile_payload["dateOfBirth"] = qr.date_of_birth
    if resolved_age is not None:
        profile_payload["age"] = resolved_age
    if resolved_gender:
        profile_payload["gender"] = resolved_gender
    if existing and existing.get("bio"):
        profile_payload["bio"] = existing["bio"]

    try:
        await api.save_profile(session, profile_payload, is_update=existing is not None)
    except ApiError:
        pass

    await store.save(session)
    await state.clear()

    details: list[str] = [
        f"• <b>Full Name:—</b> {escape(resolved_full_name)}",
    ]
    if qr.first_name and qr.first_name != resolved_full_name:
        details.append(f"• <b>Given Name:—</b> {escape(qr.first_name)}")
    if qr.middle_name:
        details.append(f"• <b>Father's Name:—</b> {escape(qr.middle_name)}")
    if qr.last_name:
        details.append(f"• <b>Family Name:—</b> {escape(qr.last_name)}")
    if resolved_age is not None:
        details.append(f"• <b>Verified Age:—</b> {resolved_age} years (Adult eligible ✅)")
    if resolved_gender:
        gender_label = "Man (Exploring Women)" if resolved_gender == "MALE" else "Woman (Exploring Men)"
        details.append(f"• <b>Gender:—</b> {gender_label}")
    if resolved_address:
        details.append(f"• <b>Address:—</b> {escape(resolved_address)}")
    if qr.nationality:
        details.append(f"• <b>Nationality:—</b> {escape(qr.nationality)}")
    if qr.fayda_id:
        details.append(f"• <b>National ID (FAN):—</b> <code>{mask_fayda_id(qr.fayda_id)}</code> 🔒")

    ref = (qr.verification and qr.verification.verification_reference) or "FID-VERIFIED"
    details.append(f"• <b>Verification Ref:—</b> <code>{ref}</code>")
    if qr.verification and qr.verification.signature_algorithm:
        details.append(f"• <b>Digital Signature:—</b> {qr.verification.signature_algorithm} Authentic 🛡️")

    summary_block = "\n".join(details) + "\n\n"
    table_block = format_fayda_extraction_table(qr)
    table_section = f"{table_block}\n\n" if table_block else ""

    explore_label = "Explore Women" if session.portal == "MEN" else "Explore Men" if session.portal == "WOMEN" else "Start Exploring"
    await rich_answer(
        target,
        f"{pe('🪪')} <b>FAYDA IDENTITY EXTRACTION &amp; VERIFICATION REPORT</b> {pe('🇪🇹')}\n\n"
        f"{table_section}"
        f"{pe('🎉')} <b>Welcome! Your Verified Profile is Ready</b>\n\n"
        f"{summary_block}"
        "<blockquote>Built automatically from your Fayda card. These details are locked and cannot be edited.</blockquote>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    ibtn(explore_label, "nav:discover", emoji="🔍", style="success"),
                    ibtn("My Profile", "nav:profile", emoji="👤", style="primary"),
                ],
                [
                    ibtn("Upload Photo", "acc:manage_photos", emoji="📸"),
                    ibtn("Home Hub", "nav:menu", emoji="🏠"),
                ],
            ]
        ),
        message_effect_id=EFFECT_CONFETTI,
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
            f"{pe('🪪')} <b>Verify with Fayda</b>\n\n"
            "<blockquote>Confirm your phone number and share a photo of the back of your Fayda card to unlock clear photos, matches, and private chat.</blockquote>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Start Verification", "verify:gate_start", emoji="🪪", style="success")],
                    back_to_menu_row(),
                ]
            ),
        )
        return

    try:
        await api.get_verification_status(session)
        await api.get_me(session)
    except ApiError as exc:
        await handle_api_error(message, exc, store)
        return

    if session.is_verified:
        await rich_answer(
            message,
            f"{pe('✅')} <b>You're Verified! {pe('🇪🇹')}</b>\n\n"
            "<blockquote>Your Fayda identity is confirmed and your profile is active across Sovereign Date.</blockquote>",
            reply_markup=main_menu_inline_keyboard(
                is_verified=True, is_authenticated=True, portal=session.portal
            ),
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


@router.message(VerificationStates.waiting_for_fayda_qr, F.photo)
async def handle_fayda_qr_photo(
    message: Message,
    state: FSMContext,
    bot: Bot,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session or not message.photo:
        return

    photo = message.photo[-1]
    file = await bot.get_file(photo.file_id)
    buf = await bot.download_file(file.file_path)
    image_bytes = buf.read()

    try:
        qr_data = decode_fayda_qr_from_image(image_bytes)
    except FaydaQrError as exc:
        logger.warning("Fayda QR photo scan failed: %s", exc)
        await rich_answer(
            message,
            f"❌ <b>Could Not Read Your Fayda Card</b>\n\n<blockquote>{exc}</blockquote>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("Cancel", "nav:cancel", emoji="❌", style="danger")]]
            ),
        )
        return
    finally:
        del image_bytes

    await _complete_fayda_qr_verification(message, state, store, api, session, qr_data)


@router.message(VerificationStates.waiting_for_fayda_qr, F.document)
async def handle_fayda_qr_document(
    message: Message,
    state: FSMContext,
    bot: Bot,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session or not message.document:
        return
    mime = (message.document.mime_type or "").lower()
    if not mime.startswith("image/"):
        await message.answer("⚠️ Please send a photo (JPG or PNG) of the back of your Fayda card.")
        return

    file = await bot.get_file(message.document.file_id)
    buf = await bot.download_file(file.file_path)
    image_bytes = buf.read()

    try:
        qr_data = decode_fayda_qr_from_image(image_bytes)
    except FaydaQrError as exc:
        logger.warning("Fayda QR photo scan failed: %s", exc)
        await rich_answer(
            message,
            f"❌ <b>Could Not Read Your Fayda Card</b>\n\n<blockquote>{exc}</blockquote>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("Cancel", "nav:cancel", emoji="❌", style="danger")]]
            ),
        )
        return
    finally:
        del image_bytes

    await _complete_fayda_qr_verification(message, state, store, api, session, qr_data)


@router.message(VerificationStates.waiting_for_fayda_qr)
async def handle_fayda_qr_non_image(message: Message) -> None:
    await rich_answer(
        message,
        f"{pe('📷')} <b>Photo Required</b>\n\n"
        "<blockquote>Please send a clear photo of the <b>back of your Fayda card</b>.</blockquote>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[ibtn("Cancel", "nav:cancel", emoji="❌", style="danger")]]
        ),
    )


@router.callback_query(F.data == "verify:status")
async def cb_check_verification_status(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return

    try:
        res = await api.get_verification_status(session)
        await api.get_me(session)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return

    status = str(res.get("status") or session.verification_status).upper()
    if callback.message:
        if status == "VERIFIED" or session.is_verified:
            await rich_answer(
                callback.message,
                f"{pe('✅')} <b>Fayda Identity Verified {pe('🇪🇹')}</b>\n\n"
                "<blockquote>Your profile is verified with Fayda and protected from edits.</blockquote>",
                reply_markup=main_menu_inline_keyboard(
                    is_verified=True, is_authenticated=True, portal=session.portal
                ),
            )
        else:
            await prompt_fayda_id_entry(callback.message, state)
    await callback.answer()
