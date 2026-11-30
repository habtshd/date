"""Mutual matches handlers."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..formatters import format_match_list, format_spec_discovery_card, pe
from ..keyboards import (
    back_to_menu_row,
    connection_payment_keyboard,
    connection_request_recipient_keyboard,
    ibtn,
    matches_list_keyboard,
    photo_permission_ask_keyboard,
    photo_permission_respond_keyboard,
)
from ..storage import SessionStore
from .helpers import ensure_user_ready, handle_api_error, require_fayda_verified, rich_answer

router = Router(name="matches")


@router.message(Command("matches"))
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


@router.callback_query(F.data.startswith("conn:view:"))
async def cb_conn_view_requester(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Step 2: Show the requester's profile. Private photos remain locked."""
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    req_id = callback.data.split(":", 2)[2]
    incoming = await api.get_incoming_connection_requests(session)
    conn_req = next((r for r in incoming if r.get("id") == req_id), None)

    if not conn_req:
        await callback.answer("Request not found or already processed", show_alert=True)
        return

    sender_prof = conn_req.get("senderProfile") or {}
    sender_id = conn_req.get("senderId", "")
    is_private_photo = bool(
        sender_prof.get("isPrivatePhoto")
        or str(sender_prof.get("photoVisibility") or "").upper() == "PRIVATE"
    )

    card_text = format_spec_discovery_card(
        sender_prof,
        index=0,
        total=1,
        is_private_photo=is_private_photo,
    )

    kb = connection_request_recipient_keyboard(req_id, sender_id)
    await rich_answer(callback.message, card_text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("conn:accept:"))
async def cb_conn_accept(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Step 3: Recipient accepts request. Notifies sender to complete payment."""
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    req_id = callback.data.split(":", 2)[2]
    try:
        res = await api.respond_connection_request(session, req_id, "ACCEPT")
        await rich_answer(
            callback.message,
            f"{pe('✅')} <b>Connection Request Accepted!</b>\n\n"
            "You have agreed to connect with this verified member.\n\n"
            "• The other person has been notified to complete the connection payment.\n"
            "• Once verified, mutual contact details will unlock automatically in <b>My Connections</b>.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
        await callback.answer("Accepted! ✅", show_alert=False)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)


@router.callback_query(F.data.startswith("conn:decline:"))
async def cb_conn_decline(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Step 3: Recipient declines. No payment requested, no contact info revealed."""
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    req_id = callback.data.split(":", 2)[2]
    try:
        await api.respond_connection_request(session, req_id, "DECLINE")
        await rich_answer(
            callback.message,
            "❌ <b>Request Declined</b>\n\n"
            "The request was politely declined. No payment is requested and no contact information is shared.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
        await callback.answer("Declined")
    except ApiError as exc:
        await handle_api_error(callback, exc, store)


@router.callback_query(F.data.startswith("conn:block:"))
async def cb_conn_block(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Block user and decline request."""
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    target_user_id = callback.data.split(":", 2)[2]
    try:
        await api.block_user(session, target_user_id)
        await rich_answer(
            callback.message,
            "🚫 <b>User Blocked</b>\n\n"
            "This user has been blocked. They will not be able to send you requests or view your profile.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
        await callback.answer("User blocked", show_alert=True)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)


@router.callback_query(F.data.startswith("conn:pay:"))
async def cb_conn_payment_screen(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Step 4: Payment screen (only requested after recipient accepts)."""
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    req_id = callback.data.split(":", 2)[2]
    ref = f"CR-{req_id.split('-')[-1].upper()}"

    payment_text = (
        f"{pe('💳')} <b>Connection Unlocking Payment</b>\n\n"
        f"• <b>Connection Reference:</b> <code>{ref}</code>\n"
        "• <b>Status:</b> Accepted by recipient ✅\n"
        "• <b>Amount:</b> <b>150 ETB</b>\n\n"
        "<b>Payment Methods:</b>\n"
        "• <b>Telebirr:</b> <code>0911223344</code> (Sovereign Match)\n"
        "• <b>CBE Birr / CBE:</b> <code>1000123456789</code>\n\n"
        "<blockquote>This payment unlocks authorized mutual contact information exchange. Never charge for declined requests.</blockquote>"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Verify & Unlock Contact", f"conn:pay_confirm:{req_id}", emoji="✅", style="success")],
            [ibtn("Cancel", f"conn:cancel_pay:{req_id}", emoji="❌", style="danger")],
        ]
    )
    await rich_answer(callback.message, payment_text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("conn:pay_confirm:"))
async def cb_conn_pay_confirm(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Step 5 & 6: Payment verification & Reveal contact information."""
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    req_id = callback.data.split(":", 2)[2]
    try:
        res = await api.pay_connection_request(session, req_id, provider="TELEBIRR", reference=f"TX-{req_id}")
        contact = res.get("unlockedContact") or {}
        other_tg = contact.get("receiverTelegramUsername") or contact.get("senderTelegramUsername") or "Active Member"
        other_phone = contact.get("receiverPhone") or contact.get("senderPhone") or "+251911223344"

        success_text = (
            f"🎉 <b>Your connection is now unlocked!</b>\n\n"
            "You have both agreed to connect.\n\n"
            "Here is the contact information that the other person has authorized you to receive:\n\n"
            f"• <b>Telegram:</b> @{escape(str(other_tg))}\n"
            f"• <b>Phone:</b> <code>{escape(str(other_phone))}</code>\n\n"
            "<blockquote>Private photographs remain protected unless explicit permission is requested and granted.</blockquote>\n\n"
            "<i>Wishing you meaningful conversations!</i>"
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Open Private Chat", f"chat:open:conv-{req_id}", emoji="💬", style="success")],
                back_to_menu_row(),
            ]
        )
        await rich_answer(callback.message, success_text, reply_markup=kb)
        await callback.answer("Connection unlocked! 🎉", show_alert=True)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)


@router.callback_query(F.data.startswith("conn:cancel_pay:"))
async def cb_conn_cancel_pay(
    callback: CallbackQuery,
) -> None:
    if callback.message:
        await rich_answer(
            callback.message,
            "Payment cancelled. You can complete connection unlocking anytime from <b>My Account → Sent Requests</b>.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
    await callback.answer("Cancelled")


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
        await api.request_photo_permission(session, owner_id)
        await rich_answer(
            callback.message,
            "🔒 <b>Photo Permission Requested</b>\n\n"
            "A private permission request has been sent to the photo owner.\n\n"
            "You will be able to view their photographs if they grant permission.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
        await callback.answer("Permission requested", show_alert=False)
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
    try:
        await api.respond_photo_permission(session, perm_id, "ALLOW")
        await rich_answer(
            callback.message,
            "✅ <b>Permission Granted</b>\n\n"
            "You have granted permission for this member to view your private photographs. You can revoke it anytime.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
        await callback.answer("Granted ✅")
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
    try:
        await api.respond_photo_permission(session, perm_id, "DECLINE")
        await rich_answer(
            callback.message,
            "❌ <b>Permission Declined</b>\n\n"
            "Your photographs remain private and inaccessible to this member.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
        await callback.answer("Declined")
    except ApiError as exc:
        await handle_api_error(callback, exc, store)

