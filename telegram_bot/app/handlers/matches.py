"""Mutual matches handlers."""

from __future__ import annotations

import asyncio
import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..connections import is_connected_with, remember_connection
from ..constants import OFFICIAL_PAYMENT_ACCOUNTS, SUPPORT_CONTACTS, CONNECTION_FEE_ETB, tr_label
from ..formatters import extract_photo_url, format_match_list, format_spec_discovery_card, pe
from ..keyboards import (
    credit_button,
    home_button_keyboard,
    connection_request_recipient_keyboard,
    ibtn,
    matches_list_keyboard,
)
from ..receipt_qr import ReceiptQrData, ReceiptQrError, clean_typed_reference, decode_receipt_qr_from_image
from ..receipt_verify import verify_receipt
from ..states import PaymentStates
from ..storage import SessionStore
from .helpers import (
    ensure_user_ready,
    handle_api_error,
    notify_interest_accepted,
    notify_photo_permission_request,
    require_fayda_verified,
    resolve_target_telegram_id,
    rich_answer,
    send_bot_message_safe,
    send_or_swipe_card,
)

logger = logging.getLogger(__name__)

router = Router(name="matches")


async def cmd_matches(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await require_fayda_verified(
        message, store, api, action_label="view your matches"
    )
    if not session:
        return
    try:
        matches = await api.get_matches(session)
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return
    await rich_answer(message, format_match_list(matches), reply_markup=matches_list_keyboard(matches))


@router.callback_query(F.data == "match:refresh")
async def cb_refresh_matches(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await require_fayda_verified(
        callback, store, api, action_label="view your matches"
    )
    if not session:
        return
    try:
        matches = await api.get_matches(session)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return
    if callback.message:
        await rich_answer(
            callback.message,
            format_match_list(matches),
            reply_markup=matches_list_keyboard(matches),
        )
    await callback.answer("Updated")


@router.callback_query(F.data.startswith("match:unmatch:"))
async def cb_unmatch(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await require_fayda_verified(
        callback, store, api, action_label="view your matches"
    )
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
        await rich_answer(
            callback.message,
            "💔 Unmatched.\n\n" + format_match_list(matches),
            reply_markup=matches_list_keyboard(matches),
        )
    await callback.answer("Unmatched")


# =============================================================================
# PROJECT SPECIFICATION: TALK REQUEST & MUTUAL CONSENT SYSTEM (Section 7)
# =============================================================================


def _flow_home_markup(lang: str = "en") -> InlineKeyboardMarkup:
    return home_button_keyboard(lang)


def _parse_conn_callback(data: str) -> tuple[str, int]:
    """Parse conn:<action>:<req_id>[:<sender_tg_id>]."""
    parts = (data or "").split(":")
    req_id = parts[2] if len(parts) > 2 else ""
    sender_tg_id = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
    return req_id, sender_tg_id


@router.callback_query(F.data.startswith("conn:view:"))
async def cb_conn_view_requester(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Step 2: Show the requester's profile. Private photos remain locked."""
    req_id, sender_tg_id = _parse_conn_callback(callback.data or "")
    session = await store.get(callback.from_user.id) if callback.from_user else None
    if not session or not callback.message:
        return
    if not session.is_authenticated and not sender_tg_id:
        session = await ensure_user_ready(callback, store, api)
        if not session:
            return

    conn_req = None
    if session.is_authenticated:
        try:
            incoming = await api.get_incoming_connection_requests(session)
            conn_req = next((r for r in incoming if r.get("id") == req_id), None)
        except ApiError:
            conn_req = None

    sender_prof: dict = {}
    sender_id = ""
    resolved_sender_tg = sender_tg_id

    if conn_req:
        sender_prof = conn_req.get("senderProfile") or {}
        sender_id = str(conn_req.get("senderId") or "")
        raw_tg = conn_req.get("senderTelegramId") or sender_prof.get("telegramId")
        if raw_tg and str(raw_tg).isdigit():
            resolved_sender_tg = int(str(raw_tg))

    sender_sess = await store.get(resolved_sender_tg) if resolved_sender_tg else None
    local_photo_allowed = bool(
        sender_sess and session.telegram_id in (sender_sess.photo_allowed_tg_ids or [])
    )

    if not sender_prof and sender_sess and (
        sender_sess.is_profile_complete or sender_sess.has_profile or sender_sess.profile_draft
    ):
        draft = sender_sess.profile_draft or {}
        sender_id = sender_sess.user_id or f"usr-tg-{resolved_sender_tg}"
        is_priv = (sender_sess.photo_visibility or "PUBLIC").upper() == "PRIVATE"
        has_perm = (not is_priv) or local_photo_allowed
        sender_prof = {
            "userId": sender_id,
            "telegramId": str(resolved_sender_tg),
            "firstName": draft.get("name") or "Member",
            "age": draft.get("age") or "—",
            "city": draft.get("location") or "Addis Ababa",
            "bio": draft.get("bio") or "",
            "relationshipGoal": draft.get("goal") or "Long term",
            "religion": draft.get("religion") or "",
            "profession": draft.get("work") or draft.get("work_status") or "",
            "photoVisibility": "PRIVATE" if is_priv else "PUBLIC",
            "hasPhotoPermission": has_perm,
            "isPrivatePhoto": is_priv and not has_perm,
            "photoFileId": sender_sess.photo_file_id if has_perm else "",
            "photoUrl": sender_sess.photo_url if has_perm else "",
            "isVerified": sender_sess.is_verified,
        }

    if not sender_prof:
        await callback.answer("Request not found or already processed", show_alert=True)
        return

    is_private_photo = bool(
        not local_photo_allowed
        and (
            sender_prof.get("isPrivatePhoto")
            or (
                str(sender_prof.get("photoVisibility") or "").upper() == "PRIVATE"
                and not sender_prof.get("hasPhotoPermission")
            )
        )
    )

    photo_ref = None
    if not is_private_photo:
        photo_ref = (
            sender_prof.get("photoFileId")
            or sender_prof.get("photo_file_id")
            or extract_photo_url(sender_prof)
            or (sender_sess.photo_file_id or sender_sess.photo_url if sender_sess else None)
        )

    card_text = format_spec_discovery_card(
        sender_prof,
        index=0,
        total=1,
        is_private_photo=is_private_photo,
    )

    kb = connection_request_recipient_keyboard(
        req_id,
        sender_id,
        sender_tg_id=resolved_sender_tg,
        lang=session.language or "en",
    )
    await send_or_swipe_card(
        callback.message,
        card_text,
        photo_url=photo_ref,
        reply_markup=kb,
        has_spoiler=is_private_photo,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("conn:accept:"))
async def cb_conn_accept(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Step 3: Recipient accepts request. Notifies sender to complete payment."""
    req_id, sender_tg_id = _parse_conn_callback(callback.data or "")
    session = await store.get(callback.from_user.id) if callback.from_user else None
    if not session or not callback.message:
        return
    if not session.is_authenticated and not sender_tg_id:
        session = await ensure_user_ready(callback, store, api)
        if not session:
            return

    res: dict = {}
    if session.is_authenticated:
        try:
            res = await api.respond_connection_request(session, req_id, "ACCEPT")
        except ApiError as exc:
            if await _already_answered(callback, exc, session.language or "en"):
                return
            is_local_fallback = (
                exc.code == "BACKEND_UNAVAILABLE"
                or (exc.status_code == 404 and req_id.startswith("cr-local-"))
            )
            if not (is_local_fallback and sender_tg_id):
                await handle_api_error(callback, exc, store)
                return

    req_obj = res.get("request") if isinstance(res.get("request"), dict) else {}
    sender_user_id = str(
        req_obj.get("senderId") or (f"usr-tg-{sender_tg_id}" if sender_tg_id else "")
    )
    bot_obj = getattr(callback, "bot", None) or (
        getattr(callback.message, "bot", None) if callback.message else None
    )
    accepter_display = (
        getattr(callback.from_user, "first_name", "") if callback.from_user else ""
    )
    await notify_interest_accepted(
        bot_obj,
        store,
        session,
        sender_user_id,
        request_id=req_id,
        reference=str(req_obj.get("reference") or ""),
        req_obj=req_obj,
        sender_tg_id=sender_tg_id,
        api=api,
        accepter_display_name=str(accepter_display or ""),
    )

    lang = session.language or "en"
    accept_text = (
        f"{pe('✅')} <b>የግንኙነት ጥያቄ ተቀብለዋል!</b>\n\n"
        "ከዚህ የተረጋገጠ አባል ጋር ለመገናኘት ተስማምተዋል።\n\n"
        "• ሌላው አባል የግንኙነት ክፍያውን እንዲያጠናቅቅ ማሳወቂያ ተልኮለታል።\n"
        "• ክፍያው ሲረጋገጥ የመገናኛ መረጃ በራስ-ሰር ይከፈታል።"
        if lang == "am"
        else f"{pe('✅')} <b>Connection Request Accepted!</b>\n\n"
        "You have agreed to connect with this verified member.\n\n"
        "• The other person has been notified to complete the connection payment.\n"
        "• Once verified, mutual contact details will unlock automatically in <b>My Connections</b>."
    )
    await rich_answer(
        callback.message,
        accept_text,
        reply_markup=_flow_home_markup(lang),
    )
    await callback.answer("ተቀብለዋል! ✅" if lang == "am" else "Accepted! ✅", show_alert=False)


async def _already_answered(callback: CallbackQuery, exc: ApiError, lang: str) -> bool:
    """Old Accept/Decline buttons: tell the person instead of changing anything."""
    if exc.code != "ALREADY_ANSWERED":
        return False
    status = str((exc.payload or {}).get("currentStatus") or "").upper()
    if status == "PAID":
        text = ("ይህ ግንኙነት አስቀድሞ ተከፍሏል — በ<b>ግንኙነቶቼ</b> ውስጥ ይመልከቱ።" if lang == "am"
                else "You're already connected — see Connections.")
    elif status == "ACCEPTED":
        text = ("ይህን ፍላጎት አስቀድመው ተቀብለዋል።" if lang == "am"
                else "You already accepted this interest. Waiting for their payment.")
    elif status == "DECLINED":
        text = "ይህን ፍላጎት አስቀድመው ውድቅ አድርገዋል።" if lang == "am" else "You already declined this interest."
    else:
        text = "ይህ ፍላጎት አስቀድሞ ተመልሷል።" if lang == "am" else "You already answered this interest."
    await callback.answer(text, show_alert=True)
    return True


@router.callback_query(F.data.startswith("conn:decline:"))
async def cb_conn_decline(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Step 3: Recipient declines. No payment requested, no contact info revealed."""
    req_id, sender_tg_id = _parse_conn_callback(callback.data or "")
    session = await store.get(callback.from_user.id) if callback.from_user else None
    if not session or not callback.message:
        return
    if not session.is_authenticated and not sender_tg_id:
        session = await ensure_user_ready(callback, store, api)
        if not session:
            return

    if session.is_authenticated:
        try:
            await api.respond_connection_request(session, req_id, "DECLINE")
        except ApiError as exc:
            if await _already_answered(callback, exc, session.language or "en"):
                return
            is_local_fallback = (
                exc.code == "BACKEND_UNAVAILABLE"
                or (exc.status_code == 404 and req_id.startswith("cr-local-"))
            )
            if not (is_local_fallback and sender_tg_id):
                await handle_api_error(callback, exc, store)
                return

    lang = session.language or "en"
    decline_text = (
        "❌ <b>ጥያቄው ተቀባይነት አላገኘም</b>\n\n"
        "ጥያቄው በትህትና ውድቅ ተደርጓል። ምንም ክፍያ አይጠየቅም እና ምንም የመገናኛ መረጃ አይጋራም።"
        if lang == "am"
        else "❌ <b>Request Declined</b>\n\n"
        "The request was politely declined. No payment is requested and no contact information is shared."
    )
    await rich_answer(
        callback.message,
        decline_text,
        reply_markup=_flow_home_markup(lang),
    )
    await callback.answer("ተሰርዟል" if lang == "am" else "Declined")


@router.callback_query(F.data.startswith("conn:blockuser:"))
async def cb_conn_block(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Block the sender of an interest (interest card). Connections use conn:block:<request_id>."""
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    target_user_id = callback.data.split(":", 2)[2]
    try:
        await api.block_user(session, target_user_id)
        lang = session.language or "en"
        is_am = lang == "am"
        await rich_answer(
            callback.message,
            (
                "🚫 <b>ተጠቃሚው ታግዷል</b>\n\n"
                "ይህ ተጠቃሚ ታግዷል። ጥያቄ መላክ ወይም መገለጫዎን ማየት አይችሉም።"
                if is_am
                else "🚫 <b>User Blocked</b>\n\n"
                "This user has been blocked. They will not be able to send you requests or view your profile."
            ),
            reply_markup=_flow_home_markup(lang),
        )
        await callback.answer("ታግደዋል" if is_am else "User blocked", show_alert=True)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)


@router.callback_query(F.data.startswith("conn:pay:"))
async def cb_conn_payment_screen(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Step 4: Payment screen (only requested after recipient accepts)."""
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    req_id = callback.data.split(":", 2)[2]
    ref = f"CR-{req_id.split('-')[-1].upper()}"
    lang = session.language or "en"

    # Only the person who sent the interest pays, and only after it was accepted.
    try:
        sent = await api.get_sent_connection_requests(session)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return
    req = next((r for r in sent if str(r.get("id")) == req_id), None)
    status = str((req or {}).get("status") or "").upper()
    if req is None or status != "ACCEPTED":
        if req is None:
            alert = (
                "ክፍያ የሚከፍለው ፍላጎት የላከው ሰው ብቻ ነው።"
                if lang == "am"
                else "Only the person who sent the interest pays to unlock contact."
            )
        elif status == "PAID":
            alert = "ይህ ግንኙነት ቀድሞውኑ ተከፍቷል።" if lang == "am" else "This connection is already unlocked."
        else:
            alert = (
                "ክፍያ የሚጠየቀው ፍላጎትዎ ከተቀበለ በኋላ ብቻ ነው።"
                if lang == "am"
                else "Payment is only asked after they accept your interest."
            )
        await callback.answer(alert, show_alert=True)
        return

    # Nobody pays twice for the same person.
    other_id = str(req.get("receiverId") or req.get("targetUserId") or "")
    if other_id and is_connected_with(session, other_id):
        await callback.answer(
            "እርስዎ ቀድሞውኑ ተገናኝተዋል — ግንኙነቶቼን ይመልከቱ።"
            if lang == "am"
            else "You're already connected with this person — see Connections.",
            show_alert=True,
        )
        return

    await state.set_state(PaymentStates.waiting_for_conn_receipt)
    await state.update_data(conn_pay_request_id=req_id)

    payment_text = (
        f"{pe('💳')} <b>Connection Unlocking Payment</b>\n\n"
        f"• <b>Connection Reference:</b> <code>{ref}</code>\n"
        "• <b>Status:</b> Accepted by recipient ✅\n"
        "• <b>Amount:</b> <b>150 ETB</b>\n\n"
        "<b>Pay exactly 150 ETB to one of these accounts only:</b>\n"
        + "".join(
            f"• <b>{escape(acc['bank'])}:</b> <code>{acc['accountNumber']}</code>\n"
            for acc in OFFICIAL_PAYMENT_ACCOUNTS
        )
        + "\n<blockquote>⚠️ Payments to any other account, or of a different amount, can't be verified.\n"
        "ክፍያው ወደ ሌላ አካውንት ወይም በተለየ መጠን ከሆነ ማረጋገጥ አይቻልም።</blockquote>\n\n"
        f"{pe('🧾')} After paying, send a <b>screenshot of your receipt</b> (the bot reads its QR code). "
        "For Telebirr or BOA you can also type the <b>transaction reference</b>.\n"
        "ከከፈሉ በኋላ የደረሰኙን ፎቶ (QR ያለበትን) ይላኩ።\n\n"
        "<blockquote>This payment unlocks authorized mutual contact information exchange. Never charge for declined requests.</blockquote>"
    )
    try:
        await api.get_me(session)  # fresh free-credit count
    except ApiError:
        pass
    credit_rows = (
        [[credit_button(req_id, session.connection_credits, lang)]] if session.connection_credits > 0 else []
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            *credit_rows,
            *[
                [ibtn(f"Copy {acc['bank'].split(' (')[0]}: {acc['accountNumber']}", copy_text=acc["accountNumber"], emoji="🏦", style="primary")]
                for acc in OFFICIAL_PAYMENT_ACCOUNTS
            ],
            [ibtn(tr_label("Cancel", lang), f"conn:cancel_pay:{req_id}", emoji="❌", style="danger")],
        ]
    )
    await rich_answer(callback.message, payment_text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("conn:paycredit:"))
async def cb_conn_pay_with_credit(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Unlock an accepted interest with a free connection credit (no receipt)."""
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    req_id = callback.data.split(":", 2)[2]
    lang = session.language or "en"
    try:
        sent = await api.get_sent_connection_requests(session)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return
    req = next((r for r in sent if str(r.get("id")) == req_id), None)
    if req is None or str(req.get("status") or "").upper() != "ACCEPTED":
        await callback.answer(
            "ይህ ፍላጎት ለክፍያ ዝግጁ አይደለም።" if lang == "am" else "This interest isn't ready to unlock.",
            show_alert=True,
        )
        return
    other_id = str(req.get("receiverId") or "")
    if other_id and is_connected_with(session, other_id):
        await callback.answer(
            "እርስዎ ቀድሞውኑ ተገናኝተዋል — ግንኙነቶቼን ይመልከቱ።"
            if lang == "am"
            else "You're already connected with this person — see Connections.",
            show_alert=True,
        )
        return
    await callback.answer()
    await state.update_data(conn_pay_request_id=req_id)
    await _unlock_connection(callback.message, state, store, api, session, "", use_credit=True)


@router.callback_query(F.data.startswith("conn:pay_confirm:"))
async def cb_conn_pay_confirm_removed(callback: CallbackQuery) -> None:
    """Old 'Verify & Unlock Contact' buttons still in chats: a receipt is now required."""
    await callback.answer(
        "Please send a screenshot of your payment receipt, or type the transaction reference.",
        show_alert=True,
    )


async def _unlock_connection(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session,
    reference: str,
    receipt_bank: str | None = None,
    use_credit: bool = False,
) -> None:
    """Step 5 & 6: Send the receipt reference to the backend and reveal contact information."""
    data = await state.get_data()
    req_id = str(data.get("conn_pay_request_id") or "")
    lang = session.language or "en"
    if not req_id:
        await state.clear()
        await message.answer("⚠️ This payment session expired. Open your matches and tap Continue to Payment again.")
        return
    try:
        res = await api.pay_connection_request(
            session,
            req_id,
            provider="CREDIT" if use_credit else "MANUAL",
            reference=reference,
            receipt_bank=receipt_bank,
            use_credit=use_credit,
        )
    except ApiError as exc:
        if exc.code == "NO_CREDIT":
            await state.clear()
            await message.answer(
                "🎟 You have no free credit left. Please pay with a receipt instead."
                if lang != "am" else "🎟 ነፃ ክሬዲት የለዎትም። እባክዎ በደረሰኝ ይክፈሉ።"
            )
            return
        if exc.code in ("RECEIPT_ALREADY_USED", "RECEIPT_REQUIRED", "SAVE_UNAVAILABLE", "BACKEND_UNAVAILABLE"):
            # Stay on the receipt step so the user can send the right receipt.
            await rich_answer(
                message,
                f"{pe('⚠️')} <b>Receipt Not Accepted</b>\n\n<blockquote>{escape(exc.message)}\n"
                "ይህ ደረሰኝ አልተቀበለም። እባክዎ የዚህን ክፍያ ደረሰኝ ይላኩ።</blockquote>",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[[ibtn(tr_label("Cancel", lang), f"conn:cancel_pay:{req_id}", emoji="❌", style="danger")]]
                ),
            )
            return
        await handle_api_error(message, exc, store, state)
        return

    await state.clear()
    contact = res.get("unlockedContact") or {}
    req_obj = res.get("request") if isinstance(res.get("request"), dict) else {}

    # The payer is the interest sender: show them the other person (the receiver).
    receiver_tg_id = await resolve_target_telegram_id(
        str(req_obj.get("receiverId") or ""), store, req_obj, telegram_id_keys=("receiverTelegramId",)
    )
    receiver_sess = await store.get(receiver_tg_id) if receiver_tg_id else None
    receiver_phone = contact.get("receiverPhone") or (receiver_sess.phone_number if receiver_sess else "")
    await remember_connection(
        store,
        session.telegram_id,
        request_id=str(req_obj.get("id") or req_id),
        user_id=str(req_obj.get("receiverId") or ""),
        name=str(req_obj.get("targetName") or "Your match"),
        telegram_username=contact.get("receiverTelegramUsername"),
        phone=receiver_phone,
        telegram_id=receiver_tg_id,
        i_paid=True,
    )
    if receiver_tg_id and receiver_tg_id != session.telegram_id:
        await remember_connection(
            store,
            receiver_tg_id,
            request_id=str(req_obj.get("id") or req_id),
            user_id=str(req_obj.get("senderId") or session.user_id),
            name=str(req_obj.get("senderName") or "Your match"),
            telegram_username=contact.get("senderTelegramUsername"),
            phone=contact.get("senderPhone") or session.phone_number,
            telegram_id=session.telegram_id,
            i_paid=False,
        )
    receiver_name = str(req_obj.get("targetName") or "Your match")
    sender_name = str(req_obj.get("senderName") or (session.profile_draft or {}).get("name") or "A member")
    await rich_answer(
        message,
        format_contact_card(
            title=paid_notice_for_sender(receiver_name, lang),
            name=receiver_name,
            username=contact.get("receiverTelegramUsername"),
            phone=receiver_phone,
            telegram_id=receiver_tg_id,
            footer=(
                "• <b>Paid with:</b> 🎟 free connection credit"
                if use_credit
                else (f"• <b>Paid via:</b> {escape(receipt_bank)}\n" if receipt_bank else "")
                + f"• <b>Receipt:</b> <code>{escape(reference)}</code>"
            ),
        ),
        reply_markup=contact_card_keyboard(contact.get("receiverTelegramUsername"), lang),
    )

    # Send the payer's contact to the other person so either of them can start the conversation.
    if receiver_tg_id and receiver_tg_id != session.telegram_id:
        receiver_lang = (receiver_sess.language if receiver_sess else "") or "en"
        try:
            await send_bot_message_safe(
                message.bot,
                receiver_tg_id,
                format_contact_card(
                    title=paid_notice_for_receiver(sender_name, receiver_lang),
                    name=sender_name,
                    username=contact.get("senderTelegramUsername"),
                    phone=contact.get("senderPhone") or session.phone_number,
                    telegram_id=session.telegram_id,
                ),
                reply_markup=contact_card_keyboard(contact.get("senderTelegramUsername"), receiver_lang),
            )
        except Exception as exc:  # the payer already has the contact; don't fail the unlock
            logger.warning("Could not send contact to receiver %s: %s", receiver_tg_id, exc)


def paid_notice_for_receiver(sender_name: str, lang: str) -> str:
    """Told to the person who accepted: the sender paid, chat is open, check your DMs."""
    who = escape(sender_name)
    if lang == "am":
        return (
            f"🎉 <b>{who} ክፍያ ፈጽሟል — ተገናኝታችኋል!</b>\n\n"
            f"💬 አሁን በግል ለመወያየት ዝግጁ ናችሁ። <b>የቴሌግራም DM ዎን ይመልከቱ</b> — "
            f"{who} እዚያ መልዕክት ሊልክልዎ ይችላል፣ ወይም እርስዎ መጀመሪያ ይላኩ።"
        )
    return (
        f"🎉 <b>{who} paid — you're connected!</b>\n\n"
        f"💬 You're now ready for a private chat. <b>Check your Telegram DMs</b> — "
        f"{who} can message you there, or you can message them first."
    )


def paid_notice_for_sender(receiver_name: str, lang: str) -> str:
    """Told to the payer: payment verified, chat is open, the other person was told to check DMs."""
    who = escape(receiver_name)
    if lang == "am":
        return (
            "🎉 <b>ክፍያዎ ተረጋግጧል — ተገናኝታችኋል!</b>\n\n"
            f"💬 አሁን በግል ለመወያየት ዝግጁ ናችሁ። {who} DM ውን እንዲመለከት ተነግሮታል — "
            "አሁኑኑ በቴሌግራም መልዕክት ይላኩ።"
        )
    return (
        "🎉 <b>Payment verified — you're connected!</b>\n\n"
        f"💬 You're now ready for a private chat. {who} has been told to check their DMs — "
        "send them a message on Telegram now."
    )


def format_contact_card(
    *,
    title: str,
    name: str,
    username: str | None,
    phone: str | None,
    telegram_id: int | None = None,
    footer: str = "",
) -> str:
    """Telegram username + phone of the person to contact, plus a tap-to-message link."""
    clean_user = str(username or "").strip().lstrip("@")
    clean_phone = str(phone or "").strip()
    shown_name = escape(name)
    if telegram_id:
        shown_name = f'<a href="tg://user?id={int(telegram_id)}">{shown_name}</a>'
    lines = [
        title,
        "",
        f"• <b>Name:</b> {shown_name}",
        f"• <b>Telegram:</b> @{escape(clean_user)}" if clean_user else "• <b>Telegram:</b> no username set",
        f"• <b>Phone:</b> <code>{escape(clean_phone)}</code>" if clean_phone else "• <b>Phone:</b> not shared",
    ]
    if footer:
        lines += ["", footer]
    lines += [
        "",
        "<blockquote>Message them directly on Telegram or call them to start your conversation.\n"
        "በቴሌግራም በቀጥታ መልዕክት ይላኩ ወይም ይደውሉ።</blockquote>",
    ]
    return "\n".join(lines)


def contact_card_keyboard(username: str | None, lang: str) -> InlineKeyboardMarkup:
    rows = []
    clean_user = str(username or "").strip().lstrip("@")
    if clean_user:
        rows.append([ibtn(f"Message @{clean_user}", url=f"https://t.me/{clean_user}", emoji="💬", style="success")])
    rows.append([ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _verify_then_unlock(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session,
    receipt: ReceiptQrData | None = None,
    typed_reference: str | None = None,
) -> None:
    """Check the receipt with the bank (receiver account + exact amount) before unlocking."""
    lang = session.language or "en"
    data = await state.get_data()
    req_id = str(data.get("conn_pay_request_id") or "")
    await message.answer("🔎 Checking your receipt with the bank…" if lang != "am" else "🔎 ደረሰኝዎን ከባንኩ ጋር እያረጋገጥን ነው…")
    result = await verify_receipt(receipt, typed_reference)
    if not result.verified:
        logger.warning(
            "Receipt not verified (req=%s ref=%s): %s",
            req_id,
            (result.details.reference if result.details else (receipt.reference if receipt else typed_reference)),
            result.reason,
        )
        support = " or ".join(SUPPORT_CONTACTS)
        await rich_answer(
            message,
            f"❌ <b>Payment Not Verified</b>\n\n"
            f"<blockquote>{escape(result.reason)}\n\n"
            f"Pay exactly <b>{CONNECTION_FEE_ETB:.0f} ETB</b> to one of the listed accounts only.\n"
            "ክፍያው አልተረጋገጠም። እባክዎ ድጋፍ ሰጪን ያነጋግሩ።</blockquote>\n\n"
            f"{pe('💬')} If you already paid, please contact support: {support}",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Contact Support", url=f"https://t.me/{SUPPORT_CONTACTS[0].lstrip('@')}", emoji="💬", style="primary")],
                    [ibtn(tr_label("Cancel", lang), f"conn:cancel_pay:{req_id}", emoji="❌", style="danger")],
                ]
            ),
        )
        return
    details = result.details
    bank = (result.account or {}).get("bank") or (details.source if details else None)
    await _unlock_connection(message, state, store, api, session, details.reference, bank)


async def _conn_receipt_image(
    message: Message,
    state: FSMContext,
    bot: Bot,
    store: SessionStore,
    api: BackendApiClient,
    file_id: str,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session:
        return
    file = await bot.get_file(file_id)
    buf = await bot.download_file(file.file_path)
    image_bytes = buf.read()
    try:
        receipt = await asyncio.to_thread(decode_receipt_qr_from_image, image_bytes)
    except ReceiptQrError as exc:
        await rich_answer(
            message,
            f"❌ <b>Could Not Read Your Receipt</b>\n\n<blockquote>{escape(str(exc))}</blockquote>\n\n"
            "Send a clearer screenshot (or send it as a File), or type the transaction reference.",
        )
        return
    finally:
        del image_bytes
    await _verify_then_unlock(message, state, store, api, session, receipt=receipt)


@router.message(PaymentStates.waiting_for_conn_receipt, F.photo)
async def conn_receipt_photo(
    message: Message, state: FSMContext, bot: Bot, store: SessionStore, api: BackendApiClient
) -> None:
    if message.photo:
        await _conn_receipt_image(message, state, bot, store, api, message.photo[-1].file_id)


@router.message(PaymentStates.waiting_for_conn_receipt, F.document)
async def conn_receipt_document(
    message: Message, state: FSMContext, bot: Bot, store: SessionStore, api: BackendApiClient
) -> None:
    if not message.document:
        return
    if not (message.document.mime_type or "").lower().startswith("image/"):
        await message.answer("⚠️ Please send the receipt as a photo or image (JPG/PNG).")
        return
    await _conn_receipt_image(message, state, bot, store, api, message.document.file_id)


@router.message(PaymentStates.waiting_for_conn_receipt, F.text)
async def conn_receipt_text(
    message: Message, state: FSMContext, store: SessionStore, api: BackendApiClient
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session:
        return
    reference = clean_typed_reference(message.text or "")
    if not reference:
        await rich_answer(
            message,
            f"{pe('🧾')} <b>Receipt Required</b>\n\n"
            "<blockquote>Send a <b>screenshot of your payment receipt</b>, or type the "
            "<b>transaction reference</b> from it, e.g. <code>FT25123ABCDE</code>.\n"
            "እባክዎ የክፍያ ደረሰኝዎን ፎቶ ወይም የግብይት ቁጥሩን ይላኩ።</blockquote>",
        )
        return
    await _verify_then_unlock(message, state, store, api, session, typed_reference=reference)


@router.callback_query(F.data.startswith("conn:cancel_pay:"))
async def cb_conn_cancel_pay(
    callback: CallbackQuery,
    store: SessionStore,
    state: FSMContext | None = None,
) -> None:
    if state is not None:
        await state.clear()
    lang = "en"
    if callback.from_user:
        session = await store.get(callback.from_user.id)
        lang = session.language or "en"
    if callback.message:
        cancel_text = (
            "ክፍያው ተሰርዟል። በማንኛውም ጊዜ <b>ወደ ክፍያ ይቀጥሉ</b> የሚለውን በመጫን ግንኙነቱን መክፈት ይችላሉ።"
            if lang == "am"
            else "Payment cancelled. You can return to your main menu or complete payment later."
        )
        await rich_answer(
            callback.message,
            cancel_text,
            reply_markup=_flow_home_markup(lang),
        )
    await callback.answer("ተሰርዟል" if lang == "am" else "Cancelled")


# =============================================================================
# PROJECT SPECIFICATION: PRIVATE PHOTO PERMISSION (Section 8)
# =============================================================================


@router.callback_query(F.data.startswith("photo_perm:req:"))
async def cb_photo_perm_request(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Request permission to view private photographs (Section 8)."""
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    owner_id = callback.data.split(":", 2)[2]
    try:
        res = await api.request_photo_permission(session, owner_id)
        perm_obj = res.get("permission") if isinstance(res, dict) and isinstance(res.get("permission"), dict) else {}
        bot_obj = getattr(callback, "bot", None) or (
            getattr(callback.message, "bot", None) if callback.message else None
        )
        cached_prof = next(
            (
                p
                for p in (session.discovery_profiles or [])
                if str(p.get("userId") or p.get("id") or "") == owner_id
            ),
            None,
        )
        requester_display = (
            getattr(callback.from_user, "first_name", "") if callback.from_user else ""
        )
        await notify_photo_permission_request(
            bot_obj,
            store,
            session,
            owner_id,
            perm_id=str(perm_obj.get("id") or ""),
            perm_obj=perm_obj,
            cached_profile=cached_prof,
            requester_display_name=str(requester_display or ""),
            use_flow_keyboard=False,
        )
        lang = session.language or "en"
        is_am = lang == "am"
        await rich_answer(
            callback.message,
            (
                "🔒 <b>የፎቶ ፈቃድ ተጠይቋል</b>\n\n"
                "የግል የፈቃድ ጥያቄ ለፎቶው ባለቤት ተልኳል።\n\n"
                "ፈቃድ ከሰጡዎት ፎቶዎቻቸውን ማየት ይችላሉ።"
                if is_am
                else "🔒 <b>Photo Permission Requested</b>\n\n"
                "A private permission request has been sent to the photo owner.\n\n"
                "You will be able to view their photographs if they grant permission."
            ),
            reply_markup=_flow_home_markup(lang),
        )
        await callback.answer("ጥያቄ ተልኳል" if is_am else "Permission requested", show_alert=False)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)


@router.callback_query(F.data.startswith("photo_perm:grant:"))
async def cb_photo_perm_grant(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    perm_id = callback.data.split(":", 2)[2]
    lang = session.language or "en"
    try:
        await api.respond_photo_permission(session, perm_id, "ALLOW")
        is_am = lang == "am"
        await rich_answer(
            callback.message,
            (
                "✅ <b>ፈቃድ ተሰጥቷል</b>\n\n"
                "ይህ አባል የግል ፎቶዎችዎን እንዲያይ ፈቃድ ሰጥተዋል። በፈለጉት ጊዜ መሰረዝ ይችላሉ።"
                if is_am
                else "✅ <b>Permission Granted</b>\n\n"
                "You have granted permission for this member to view your private photographs. You can revoke it anytime."
            ),
            reply_markup=_flow_home_markup(lang),
        )
        await callback.answer("ተሰጥቷል ✅" if is_am else "Granted ✅")
    except ApiError as exc:
        await handle_api_error(callback, exc, store)


@router.callback_query(F.data.startswith("photo_perm:decline:"))
async def cb_photo_perm_decline(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    perm_id = callback.data.split(":", 2)[2]
    lang = session.language or "en"
    try:
        await api.respond_photo_permission(session, perm_id, "DECLINE")
        is_am = lang == "am"
        await rich_answer(
            callback.message,
            (
                "❌ <b>ፈቃድ ተከልክሏል</b>\n\n"
                "ፎቶዎችዎ በግል ተጠብቀው ይቆያሉ።"
                if is_am
                else "❌ <b>Permission Declined</b>\n\n"
                "Your photographs remain private and inaccessible to this member."
            ),
            reply_markup=_flow_home_markup(lang),
        )
        await callback.answer("ተከልክሏል" if is_am else "Declined")
    except ApiError as exc:
        await handle_api_error(callback, exc, store)

