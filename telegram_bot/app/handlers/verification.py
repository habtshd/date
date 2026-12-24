"""Real Fayda National Identity Verification via back-of-card QR image scanning."""

from __future__ import annotations

import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..constants import SUPPORT_CONTACTS
from ..formatters import fayda_already_used_text, fayda_review_text
from ..constants import EFFECT_CONFETTI
from ..fayda_qr import (
    FaydaQrData,
    FaydaQrError,
    decode_fayda_qr_from_image,
    format_fayda_extraction_table,
)
from ..formatters import calculate_age, pe
from ..keyboards import back_to_menu_row, ibtn, home_button_keyboard, relationship_goal_keyboard
from ..states import OnboardingStates, VerificationStates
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
        f"• {pe('🔒')} <b>Privacy:—</b> Seen only by our review team, never shown on your profile\n"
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
    card_file_id: str | None = None,
) -> None:
    try:
        result = await api.start_verification(
            session,
            provider="FAYDA",
            fayda_id_number=qr.fayda_id,
            extracted_data=qr.extracted_fields,
            card_file_id=card_file_id,
        )
    except ApiError as exc:
        if exc.code == "FAYDA_ALREADY_USED":
            await state.clear()
            await rich_answer(
                target,
                fayda_already_used_text(session.language),
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [ibtn("Contact Support", url=f"https://t.me/{SUPPORT_CONTACTS[0].lstrip('@')}", emoji="💬", style="primary")]
                    ]
                ),
            )
            return
        await handle_api_error(target, exc, store, state)
        return

    if not result.get("isVerified") or result.get("reviewPending"):
        await state.clear()
        await rich_answer(target, fayda_review_text(session.language), reply_markup=home_button_keyboard(session.language))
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
    await state.set_state(OnboardingStates.waiting_for_goal)
    await state.update_data(fayda_locked=True)

    ref = (qr.verification and qr.verification.verification_reference) or "FID-VERIFIED"
    table_block = format_fayda_extraction_table(qr)

    await rich_answer(
        target,
        f"{pe('🪪')} <b>Fayda National Identity Verified</b> {pe('🇪🇹')}\n"
        f"<i>Verification Ref: <code>{escape(ref)}</code></i>\n\n"
        f"{table_block}\n\n"
        f"📊 <b>Profile Completion: 40%</b>\n"
        f"<code>[████░░░░░░] 40%</code>\n"
        f"• <b>Step 1 (40%):</b> Verify Fayda ID — Name, Age, Gender, City (Locked ✅)\n"
        f"• <b>Steps 2–5 (60%):</b> Profile Details, Bio, Interests &amp; Upload Image.\n\n"
        f"{pe('📝')} <b>Step 2 of 5: Profile Details</b>\n"
        "Select your relationship intention below to continue building your profile:",
        reply_markup=relationship_goal_keyboard("ob_goal"),
        message_effect_id=EFFECT_CONFETTI,
    )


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
        is_am = session.language == "am"
        await rich_answer(
            message,
            (
                f"{pe('✅')} <b>ተረጋግጠዋል! {pe('🇪🇹')}</b>\n\n"
                "<blockquote>የፋይዳ ማንነትዎ ተረጋግጧል፤ መገለጫዎ በአጋር ውስጥ ንቁ ነው።</blockquote>"
                if is_am
                else f"{pe('✅')} <b>You're Verified! {pe('🇪🇹')}</b>\n\n"
                "<blockquote>Your Fayda identity is confirmed and your profile is active across Agar.</blockquote>"
            ),
            reply_markup=home_button_keyboard(session.language),
        )
        return

    if session.verification_status == "PENDING_REVIEW":
        await rich_answer(message, fayda_review_text(session.language), reply_markup=home_button_keyboard(session.language))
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
        is_am = session.language == "am"
        await rich_answer(
            message,
            (
                f"❌ <b>የፋይዳ ካርድዎን ማንበብ አልተቻለም</b>\n\n<blockquote>{exc}</blockquote>"
                if is_am
                else f"❌ <b>Could Not Read Your Fayda Card</b>\n\n<blockquote>{exc}</blockquote>"
            ),
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("ሰርዝ" if is_am else "Cancel", "nav:cancel", emoji="❌", style="danger")]]
            ),
        )
        return
    finally:
        del image_bytes

    await _complete_fayda_qr_verification(message, state, store, api, session, qr_data, photo.file_id)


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
        is_am = session.language == "am"
        await message.answer(
            "⚠️ እባክዎ የፋይዳ ካርድዎን የጀርባ ፎቶ (JPG ወይም PNG) ይላኩ።"
            if is_am
            else "⚠️ Please send a photo (JPG or PNG) of the back of your Fayda card."
        )
        return

    file = await bot.get_file(message.document.file_id)
    buf = await bot.download_file(file.file_path)
    image_bytes = buf.read()

    try:
        qr_data = decode_fayda_qr_from_image(image_bytes)
    except FaydaQrError as exc:
        logger.warning("Fayda QR photo scan failed: %s", exc)
        is_am = session.language == "am"
        await rich_answer(
            message,
            (
                f"❌ <b>የፋይዳ ካርድዎን ማንበብ አልተቻለም</b>\n\n<blockquote>{exc}</blockquote>"
                if is_am
                else f"❌ <b>Could Not Read Your Fayda Card</b>\n\n<blockquote>{exc}</blockquote>"
            ),
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("ሰርዝ" if is_am else "Cancel", "nav:cancel", emoji="❌", style="danger")]]
            ),
        )
        return
    finally:
        del image_bytes

    await _complete_fayda_qr_verification(message, state, store, api, session, qr_data, message.document.file_id)


@router.message(VerificationStates.waiting_for_fayda_qr)
async def handle_fayda_qr_non_image(message: Message, store: SessionStore | None = None) -> None:
    lang = "en"
    if store is not None and message.from_user is not None:
        lang = (await store.get(message.from_user.id)).language or "en"
    is_am = lang == "am"
    await rich_answer(
        message,
        (
            f"{pe('📷')} <b>ፎቶ ያስፈልጋል</b>\n\n"
            "<blockquote>እባክዎ <b>የፋይዳ ካርድዎን የጀርባ</b> ግልጽ ፎቶ ይላኩ።</blockquote>"
            if is_am
            else f"{pe('📷')} <b>Photo Required</b>\n\n"
            "<blockquote>Please send a clear photo of the <b>back of your Fayda card</b>.</blockquote>"
        ),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[ibtn("ሰርዝ" if is_am else "Cancel", "nav:cancel", emoji="❌", style="danger")]]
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
            text = (
                f"{pe('✅')} <b>የፋይዳ ማንነት ተረጋግጧል {pe('🇪🇹')}</b>\n\n"
                "<blockquote>መገለጫዎ በፋይዳ የተረጋገጠ ሲሆን ከለውጥ የተጠበቀ ነው።</blockquote>"
                if session.language == "am"
                else f"{pe('✅')} <b>Fayda Identity Verified {pe('🇪🇹')}</b>\n\n"
                "<blockquote>Your profile is verified with Fayda and protected from edits.</blockquote>"
            )
            await rich_answer(
                callback.message,
                text,
                reply_markup=home_button_keyboard(session.language),
            )
        elif status == "PENDING_REVIEW":
            await rich_answer(
                callback.message, fayda_review_text(session.language), reply_markup=home_button_keyboard(session.language)
            )
        else:
            await prompt_fayda_id_entry(callback.message, state)
    await callback.answer()
