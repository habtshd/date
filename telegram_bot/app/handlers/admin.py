"""Admin Command Portal handlers: metrics, verification queue, reports, payments, and users."""

from __future__ import annotations

import hmac
import logging
from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..config import Settings
from ..constants import EFFECT_CONFETTI, STATE_VERIFIED
from ..formatters import format_admin_metrics, format_portal_selector, pe
from ..keyboards import admin_dashboard_keyboard, ibtn, portal_selector_keyboard
from ..states import AdminStates
from ..storage import SessionStore, UserSession
from .helpers import rich_answer

router = Router(name="admin")
logger = logging.getLogger(__name__)


async def open_admin_portal_prompt(
    target: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
    settings: Settings,
    *,
    username: str | None = None,
) -> None:
    if not settings.is_admin_user(session.telegram_id, username):
        await rich_answer(
            target,
            f"{pe('🔒')} <b>Admin Access Restricted</b>\n\n"
            "<blockquote>Your account is not authorized for the Admin Command Portal.</blockquote>",
            reply_markup=portal_selector_keyboard(show_admin=False),
        )
        return
    if session.is_admin and session.admin_token:
        await render_admin_dashboard(target, store, api, session)
        return
    await state.set_state(AdminStates.waiting_for_pin)
    await rich_answer(
        target,
        f"{pe('🛡')} <b>Admin Command Portal</b>\n\n"
        "<blockquote>Enter your <b>Admin PIN</b> (or password) to access moderation, "
        "Fayda verification queue, reports, and payments ledger:</blockquote>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[ibtn("Back to Portals", "nav:portals", emoji="🌐")]]
        ),
    )


async def render_admin_dashboard(
    target: Message,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
) -> None:
    try:
        metrics = await api.admin_get_metrics(session)
    except ApiError as exc:
        await target.answer(f"⚠️ Admin error: {exc.message}")
        return
    await rich_answer(
        target,
        format_admin_metrics(metrics),
        reply_markup=admin_dashboard_keyboard(),
    )


async def cmd_admin(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    await state.clear()
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    await open_admin_portal_prompt(
        message, state, store, api, session, settings, username=message.from_user.username
    )


@router.message(AdminStates.waiting_for_pin, F.text)
async def process_admin_pin(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    if message.from_user is None:
        return
    if not settings.is_admin_user(message.from_user.id, message.from_user.username):
        await state.clear()
        await message.answer("🔒 Admin access is restricted to authorized Telegram accounts.")
        return
    pin = (message.text or "").strip()
    session = await store.get(message.from_user.id)

    try:
        session = await api.admin_login(session, pin)
    except ApiError as exc:
        if exc.code == "ADMIN_LOGIN_LOCKED":
            await state.clear()
            await message.answer(f"🔒 {exc.message}")
            return
        # The bot's own PIN is only a fallback for when the backend can't be reached —
        # never after the backend said the PIN is wrong, and never with the default PIN.
        local_pin = (settings.admin_pin or "").strip()
        backend_down = exc.code == "BACKEND_UNAVAILABLE"
        if not backend_down or local_pin in ("", "admin123") or not hmac.compare_digest(pin, local_pin):
            await message.answer("❌ Invalid Admin PIN. Try again or tap Back to Portals.")
            return
        session.is_admin = True
        session.admin_token = "admin-local-pin"
        session.portal = "ADMIN"
        await store.save(session)

    await state.clear()
    try:
        await message.delete()
    except Exception:
        pass
    await rich_answer(
        message,
        f"{pe('✅')} <b>Admin Access Granted</b>",
        message_effect_id=EFFECT_CONFETTI,
    )
    await render_admin_dashboard(message, store, api, session)


@router.callback_query(F.data == "admin:metrics")
async def cb_admin_metrics(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if not session.is_admin:
        await callback.answer("Admin login required", show_alert=True)
        return
    await render_admin_dashboard(callback.message, store, api, session)
    await callback.answer("Refreshed")


@router.callback_query(F.data == "admin:verifications")
async def cb_admin_verifications(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if not session.is_admin:
        await callback.answer("Admin login required", show_alert=True)
        return
    try:
        queue = await api.admin_get_verification_queue(session)
    except ApiError as exc:
        await callback.message.answer(f"⚠️ {exc.message}")
        await callback.answer()
        return

    if not queue:
        await rich_answer(
            callback.message,
            f"{pe('🪪')} <b>Verification Queue</b>\n\n<blockquote>No IDs are waiting for review.</blockquote>",
            reply_markup=admin_dashboard_keyboard(),
        )
        await callback.answer()
        return

    lines = [
        f"{pe('🪪')} <b>IDs Waiting for Review ({len(queue)})</b>\n",
        "<i>The bot read these details from the QR code but can't prove the card is real. "
        "Open the card photo and compare before approving.</i>\n",
    ]
    rows = []
    for number, u in enumerate(queue[:REVIEWS_PER_PAGE], start=1):
        uid = str(u.get("id") or "")
        lines.append(f"<b>{number}.</b> {_review_details(u)}")
        row = [ibtn(f"{number} Approve", f"admin:approve:{uid}", emoji="✅", style="success")]
        row.append(ibtn(f"{number} Reject", f"admin:reject:{uid}", emoji="❌", style="danger"))
        if (u.get("review") or {}).get("cardFileId"):
            row.insert(0, ibtn(f"{number} Card", f"admin:card:{uid}", emoji="📷"))
        rows.append(row)
    rows.append([ibtn("Back to Admin Desk", "admin:metrics", emoji="🛡", style="primary")])
    await rich_answer(
        callback.message,
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )
    await callback.answer()


REVIEWS_PER_PAGE = 5


def _review_details(user: dict) -> str:
    review = user.get("review") or {}
    data = review.get("extracted") or {}

    def field(key: str) -> str:
        return escape(str(data.get(key) or "—"))

    name = escape(str(data.get("fullName") or data.get("firstName") or "—"))
    contact = escape(f"@{user['username']}" if user.get("username") else str(user.get("phoneNumber") or "—"))
    return (
        f"<b>{name}</b>\n"
        f"   Born {field('dateOfBirth')} · Age {field('age')} · {field('gender')}\n"
        f"   {field('address')}\n"
        f"   Fayda number <code>{escape(str(review.get('faydaIdNumber') or '—'))}</code> · {contact}\n"
    )


async def notify_admins_of_review(bot, settings: Settings | None) -> None:
    """Tell the admins (by Telegram ID) that an ID is waiting. No personal details in the message."""
    for admin_id in settings.admin_id_set if settings else ():
        try:
            await bot.send_message(
                admin_id,
                "🪪 A Fayda ID is waiting for review. Open the Admin Portal → Verification Queue.",
            )
        except Exception as exc:
            logger.warning("could not notify admin about a review: %s", exc)


@router.callback_query(F.data.startswith("admin:card:"))
async def cb_admin_view_card(callback: CallbackQuery, store: SessionStore, api: BackendApiClient) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if not session.is_admin:
        await callback.answer("Admin login required", show_alert=True)
        return
    uid = callback.data.split(":", 2)[2]
    try:
        queue = await api.admin_get_verification_queue(session)
    except ApiError as exc:
        await callback.answer(exc.message[:190], show_alert=True)
        return
    user = next((u for u in queue if str(u.get("id")) == uid), None)
    if user is None:
        await callback.answer("This ID was already decided.", show_alert=True)
        return
    try:
        await callback.message.answer_photo(
            user["review"]["cardFileId"], caption=_review_details(user), parse_mode="HTML", protect_content=True
        )
    except Exception as exc:
        logger.warning("could not show card photo: %s", exc)
        await callback.answer("The card photo can't be opened. Reject it to ask for a new one.", show_alert=True)
        return
    await callback.answer()


@router.callback_query(F.data.startswith("admin:approve:") | F.data.startswith("admin:reject:"))
async def cb_admin_decide_verification(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if not session.is_admin:
        await callback.answer("Admin login required", show_alert=True)
        return
    _, action, uid = callback.data.split(":", 2)
    approved = action == "approve"
    try:
        if approved:
            result = await api.admin_approve_verification(session, uid)
        else:
            result = await api.admin_reject_verification(session, uid)
    except ApiError as exc:
        await callback.message.answer(f"⚠️ {exc.message}")
        await callback.answer()
        return
    await _tell_member_the_decision(callback.bot, store, result, approved)
    await rich_answer(
        callback.message,
        f"{pe('✅')} Approved the ID of <code>{escape(uid)}</code>."
        if approved
        else f"{pe('❌')} Rejected the ID of <code>{escape(uid)}</code>. They can send a new photo.",
        reply_markup=admin_dashboard_keyboard(),
    )
    await callback.answer("Approved" if approved else "Rejected")


async def _tell_member_the_decision(bot, store: SessionStore, result: dict, approved: bool) -> None:
    tg_id = str(result.get("telegramId") or "")
    if not tg_id.isdigit():
        return
    member = await store.get(int(tg_id))
    is_am = member.language == "am"
    if approved:
        data = result.get("extracted") or {}
        member.verification_status = "VERIFIED"
        if member.user_state == "new":
            member.user_state = STATE_VERIFIED
        draft = dict(member.profile_draft or {})
        if data.get("fullName") or data.get("firstName"):
            draft["name"] = str(data.get("fullName") or data.get("firstName"))
        if data.get("age"):
            draft["age"] = data["age"]
        if data.get("city") or data.get("address"):
            draft["location"] = str(data.get("city") or data.get("address"))
        gender = str(data.get("gender") or "").upper()
        if gender in ("MALE", "FEMALE"):
            draft["gender"] = "Male" if gender == "MALE" else "Female"
            member.fayda_gender = gender
            if member.portal != "ADMIN":
                member.portal = "MEN" if gender == "MALE" else "WOMEN"
        draft["fayda_locked"] = True
        member.profile_draft = draft
        text = (
            "✅ <b>የፋይዳ መታወቂያዎ ተቀባይነት አግኝቷል!</b> ባጅዎ እና ፎቶዎች ተከፍተዋል።"
            if is_am
            else "✅ <b>Your Fayda ID was approved!</b> Your badge and clear photos are now unlocked."
        )
    else:
        if not member.is_verified:
            member.verification_status = "REJECTED"
        text = (
            "❌ <b>የፋይዳ መታወቂያዎን ማረጋገጥ አልተቻለም።</b> የካርዱን ጀርባ ግልጽ ፎቶ በ /verify እንደገና ይላኩ።"
            if is_am
            else "❌ <b>We couldn't confirm your Fayda ID.</b> Send a clearer photo of the back of your card with /verify."
        )
    await store.save(member)
    try:
        await bot.send_message(int(tg_id), text, parse_mode="HTML")
    except Exception as exc:
        logger.warning("could not tell a member about their ID review: %s", exc)


@router.callback_query(F.data == "admin:reports")
async def cb_admin_reports(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if not session.is_admin:
        await callback.answer("Admin login required", show_alert=True)
        return
    try:
        reports = await api.admin_get_reports(session)
    except ApiError as exc:
        await callback.message.answer(f"⚠️ {exc.message}")
        await callback.answer()
        return

    if not reports:
        await rich_answer(
            callback.message,
            f"{pe('🛡')} <b>Safety Reports Queue</b>\n\n<blockquote>No safety reports filed.</blockquote>",
            reply_markup=admin_dashboard_keyboard(),
        )
        await callback.answer()
        return

    lines = [f"{pe('🛡')} <b>Safety Reports ({len(reports)})</b>\n"]
    rows = []
    for r in reports[:8]:
        rid = str(r.get("id") or "")
        reason = escape(str(r.get("reason") or "OTHER"))
        status = escape(str(r.get("status") or "PENDING"))
        target = escape(str(r.get("reportedUserId") or ""))
        lines.append(f"• <b>{reason}</b> [<code>{status}</code>] — User: <code>{target}</code>")
        if status == "PENDING" and rid:
            rows.append(
                [
                    ibtn(f"Resolve {rid[-4:]}", f"admin:rep_resolve:{rid}", emoji="✅", style="success"),
                    ibtn(f"Dismiss {rid[-4:]}", f"admin:rep_dismiss:{rid}", emoji="❌", style="danger"),
                ]
            )
    rows.append([ibtn("Back to Admin Desk", "admin:metrics", emoji="🛡", style="primary")])
    await rich_answer(
        callback.message,
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin:rep_"))
async def cb_admin_update_report(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if not session.is_admin:
        await callback.answer("Admin login required", show_alert=True)
        return
    action, rid = callback.data.split(":", 2)[1:]
    status = "RESOLVED" if action == "rep_resolve" else "DISMISSED"
    try:
        await api.admin_update_report(session, rid, status)
    except ApiError as exc:
        await callback.message.answer(f"⚠️ {exc.message}")
        await callback.answer()
        return
    await rich_answer(
        callback.message,
        f"{pe('✅')} Report <code>{escape(rid)}</code> marked as <b>{status}</b>.",
        reply_markup=admin_dashboard_keyboard(),
    )
    await callback.answer(status)


@router.callback_query(F.data == "admin:payments")
async def cb_admin_payments(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if not session.is_admin:
        await callback.answer("Admin login required", show_alert=True)
        return
    try:
        payments = await api.admin_get_payments(session)
    except ApiError as exc:
        await callback.message.answer(f"⚠️ {exc.message}")
        await callback.answer()
        return

    if not payments:
        await rich_answer(
            callback.message,
            f"{pe('💰')} <b>Payments Ledger</b>\n\n<blockquote>No payments recorded yet.</blockquote>",
            reply_markup=admin_dashboard_keyboard(),
        )
        await callback.answer()
        return

    lines = [f"{pe('💰')} <b>Payments Ledger ({len(payments)})</b>\n"]
    for p in payments[:12]:
        ref = escape(str(p.get("transactionRef") or p.get("paymentId") or ""))
        prov = escape(str(p.get("provider") or ""))
        amt = float(p.get("amount") or 0)
        lines.append(f"• <b>{amt:.0f} ETB</b> via {prov} — <code>{ref}</code>")
    await rich_answer(
        callback.message,
        "\n".join(lines),
        reply_markup=admin_dashboard_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data == "admin:users")
async def cb_admin_users(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if not session.is_admin:
        await callback.answer("Admin login required", show_alert=True)
        return
    try:
        users = await api.admin_get_users(session)
    except ApiError as exc:
        await callback.message.answer(f"⚠️ {exc.message}")
        await callback.answer()
        return
    if not users:
        await rich_answer(
            callback.message,
            f"{pe('👥')} <b>Members Directory</b>\n\n<blockquote>No registered users yet.</blockquote>",
            reply_markup=admin_dashboard_keyboard(),
        )
        await callback.answer()
        return
    lines = [f"{pe('👥')} <b>Registered Members ({len(users)})</b>\n"]
    for u in users[:15]:
        phone = escape(str(u.get("phoneNumber") or u.get("id") or ""))
        badge = pe("✅") if u.get("isVerified") else "⏳"
        lines.append(f"• {badge} <code>{phone}</code>")
    await rich_answer(
        callback.message,
        "\n".join(lines),
        reply_markup=admin_dashboard_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data == "admin:reset_chats")
async def cb_admin_reset_chats(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if not session.is_admin:
        await callback.answer("Admin login required", show_alert=True)
        return
    try:
        await api.admin_reset_conversations(session)
    except ApiError as exc:
        await callback.message.answer(f"⚠️ {exc.message}")
        await callback.answer()
        return
    await rich_answer(
        callback.message,
        f"{pe('🔄')} All test conversations reset to <b>LOCKED (150 ETB)</b>.",
        reply_markup=admin_dashboard_keyboard(),
    )
    await callback.answer("Reset done")


@router.callback_query(F.data == "admin:logout")
async def cb_admin_logout(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    settings: Settings,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    session.is_admin = False
    session.admin_token = ""
    session.portal = ""
    await store.save(session)
    await state.clear()
    show_admin = settings.is_admin_user(callback.from_user.id, callback.from_user.username)
    await rich_answer(
        callback.message,
        format_portal_selector(show_admin=show_admin),
        reply_markup=portal_selector_keyboard(show_admin=show_admin),
    )
    await callback.answer("Admin logged out")
