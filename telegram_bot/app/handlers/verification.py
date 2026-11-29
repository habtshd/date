"""Real Fayda National Identity Verification via back-of-card QR image scanning."""

from __future__ import annotations

from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..constants import EFFECT_CONFETTI
from ..fayda_qr import FaydaQrData, FaydaQrError, decode_fayda_qr_from_image
from ..formatters import pe
from ..keyboards import back_to_menu_row, ibtn, main_menu_inline_keyboard
from ..states import VerificationStates
from ..storage import SessionStore, UserSession
from .helpers import ensure_user_ready, handle_api_error, rich_answer

router = Router(name="verification")


async def prompt_fayda_id_entry(target: Message, state: FSMContext) -> None:
    """Ask the user to upload a photo of the BACK of their Fayda ID card (QR code)."""
    await state.set_state(VerificationStates.waiting_for_fayda_qr)
    await rich_answer(
        target,
        f"{pe('🪪')} <b>Fayda National ID Verification</b>\n\n"
        "Upload a clear photo of the <b>BACK of your Fayda ID card</b> showing the <b>QR code</b>.\n\n"
        f"• {pe('📷')} <b>How:—</b> Send as a Photo or uncompressed Image File\n"
        f"• {pe('🔒')} <b>Privacy:—</b> Your card photo is scanned in memory for the QR code and never saved\n"
        f"• {pe('✅')} <b>Extracted:—</b> Fayda FAN, Name, Gender, Date of Birth &amp; Region",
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

    # Lock portal & preferences from real Fayda gender if present in QR
    if qr.gender == "MALE":
        session.portal = "MEN"
        try:
            await api.save_preferences(session, {"preferredGender": "FEMALE"})
        except ApiError:
            pass
    elif qr.gender == "FEMALE":
        session.portal = "WOMEN"
        try:
            await api.save_preferences(session, {"preferredGender": "MALE"})
        except ApiError:
            pass

    # Auto-populate profile fields extracted from the Fayda QR code
    if qr.first_name and qr.date_of_birth and qr.gender:
        profile_payload = {
            "firstName": qr.first_name,
            "dateOfBirth": qr.date_of_birth,
            "gender": qr.gender,
            "city": qr.city or "Addis Ababa",
            "relationshipGoal": "MARRIAGE",
        }
        try:
            existing = await api.get_profile(session)
            await api.save_profile(session, profile_payload, is_update=existing is not None)
        except ApiError:
            pass

    await store.save(session)
    await state.clear()

    details = [f"• <b>Fayda ID:—</b> <code>{escape(qr.fayda_id)}</code>"]
    if qr.full_name or qr.first_name:
        details.append(f"• <b>Name:—</b> {escape(qr.full_name or qr.first_name)}")
    if qr.gender:
        details.append(f"• <b>Gender:—</b> {escape(qr.gender.title())}")
    if qr.date_of_birth:
        details.append(f"• <b>Date of Birth:—</b> <code>{escape(qr.date_of_birth)}</code>")
    if qr.city:
        details.append(f"• <b>City / Region:—</b> {escape(qr.city)}")
    if session.portal in ("MEN", "WOMEN"):
        portal_name = "Men's Portal (Women Feed)" if session.portal == "MEN" else "Women's Portal (Men Feed)"
        details.append(f"• <b>Locked Portal:—</b> {portal_name}")

    await rich_answer(
        target,
        f"{pe('🎉')} <b>Fayda QR Verified! {pe('🇪🇹')}</b>\n\n"
        + "\n".join(details)
        + "\n\n<blockquote>Your real identity is verified. Clear photos, likes, matches &amp; private chat are now unlocked!</blockquote>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    ibtn("Swipe Clear Profiles", "nav:discover", emoji="🔍", style="success"),
                    ibtn("Open Chats", "nav:chats", emoji="💬", style="primary"),
                ],
                [
                    ibtn("My Matches", "nav:matches", emoji="💖"),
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
            f"{pe('🪪')} <b>Verify with Fayda National ID</b>\n\n"
            "<blockquote>To unlock clear photos, liking, and chatting, verify your phone and scan the QR code on the back of your Fayda ID card.</blockquote>",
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
            f"• <b>Provider:—</b> FAYDA QR\n"
            f"• <b>Reference:—</b> <code>{fayda_id}</code>\n"
            f"• <b>Status:—</b> <b>VERIFIED</b>\n\n"
            "You have full access to Discovery, Likes, Matches, and Chat.",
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
        await rich_answer(
            message,
            f"❌ <b>Could Not Verify Fayda QR</b>\n\n<blockquote>{exc}</blockquote>",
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
        await message.answer("⚠️ Please upload an image file (JPG or PNG) of the back of your Fayda ID card.")
        return

    file = await bot.get_file(message.document.file_id)
    buf = await bot.download_file(file.file_path)
    image_bytes = buf.read()

    try:
        qr_data = decode_fayda_qr_from_image(image_bytes)
    except FaydaQrError as exc:
        await rich_answer(
            message,
            f"❌ <b>Could Not Verify Fayda QR</b>\n\n<blockquote>{exc}</blockquote>",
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
        "<blockquote>Please send a photo (or image file) of the <b>BACK of your Fayda National ID card</b> showing the QR code.</blockquote>",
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
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return

    status = str(res.get("status") or session.verification_status).upper()
    if callback.message:
        if status == "VERIFIED" or session.is_verified:
            fayda_id = escape(str(res.get("faydaIdNumber") or "Verified"))
            await rich_answer(
                callback.message,
                f"{pe('✅')} <b>Fayda ID Verified {pe('🇪🇹')}</b>\n\n"
                f"• <b>Fayda ID:—</b> <code>{fayda_id}</code>\n"
                "<blockquote>Your account is verified and trusted across Sovereign Date.</blockquote>",
                reply_markup=main_menu_inline_keyboard(
                    is_verified=True, is_authenticated=True, portal=session.portal
                ),
            )
        else:
            await prompt_fayda_id_entry(callback.message, state)
    await callback.answer()
