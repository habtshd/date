"""Safety handlers: Report user, Block user, and Unblock user."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..formatters import pe
from ..keyboards import ibtn, home_button_keyboard, report_reasons_keyboard
from ..states import SafetyStates
from ..storage import SessionStore
from .helpers import ensure_user_ready, handle_api_error, rich_answer

router = Router(name="safety")


@router.callback_query(F.data.startswith("safety:block:"))
async def cb_block_user(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    target_user_id = callback.data.split(":", 2)[2]
    try:
        await api.block_user(session, target_user_id)
        session.discovery_profiles = [
            p
            for p in session.discovery_profiles
            if str(p.get("userId") or p.get("id")) != target_user_id
        ]
        session.active_conversation_id = None
        await store.save(session)
        await state.clear()
    except ApiError as exc:
        await handle_api_error(callback, exc, store, state)
        return

    is_am = session.language == "am"
    if callback.message:
        await rich_answer(
            callback.message,
            (
                f"{pe('❌')} <b>ተጠቃሚው ታግዷል</b>\n\n"
                "<blockquote>ከፍለጋ፣ ከተዛማጆች እና ከውይይት ተወግደዋል።</blockquote>"
                if is_am
                else f"{pe('❌')} <b>User Blocked</b>\n\n"
                "<blockquote>They have been removed from your Discovery, Matches, and Chat.</blockquote>"
            ),
            reply_markup=home_button_keyboard(session.language),
        )
    await callback.answer("ታግደዋል" if is_am else "Blocked")


@router.callback_query(F.data.startswith("safety:unblock:"))
async def cb_unblock_user(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    target_user_id = callback.data.split(":", 2)[2]
    try:
        await api.unblock_user(session, target_user_id)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('✅')} እገዳ ተነስቷል።" if session.language == "am" else f"{pe('✅')} User unblocked.",
        )
    await callback.answer("ተነስቷል" if session.language == "am" else "Unblocked")


@router.callback_query(F.data.startswith("safety:report:"))
async def cb_report_start(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    parts = callback.data.split(":")
    target_user_id = parts[2]
    conversation_id = parts[3] if len(parts) > 3 else ""
    await state.update_data(
        report_user_id=target_user_id,
        report_conversation_id=conversation_id or None,
    )
    await state.set_state(SafetyStates.choosing_reason)
    is_am = session.language == "am"
    if callback.message:
        await rich_answer(
            callback.message,
            (
                "🛡 <b>ተጠቃሚውን ሪፖርት አድርግ</b>\n\nየሪፖርቱን ምክንያት ይምረጡ:"
                if is_am
                else "🛡 <b>Report User</b>\n\nSelect the reason for your safety report:"
            ),
            reply_markup=report_reasons_keyboard(target_user_id, conversation_id, lang=session.language),
        )
    await callback.answer()


@router.callback_query(F.data == "safety:cancel")
async def cb_report_cancel(callback: CallbackQuery, state: FSMContext, store: SessionStore | None = None) -> None:
    lang = "en"
    if store is not None and callback.from_user is not None:
        lang = (await store.get(callback.from_user.id)).language or "en"
    await state.clear()
    if callback.message:
        await callback.message.answer("ሪፖርት ተሰርዟል።" if lang == "am" else "Report cancelled.")
    await callback.answer()


@router.callback_query(SafetyStates.choosing_reason, F.data.startswith("safety:reason:"))
async def cb_report_reason(callback: CallbackQuery, state: FSMContext, store: SessionStore | None = None) -> None:
    lang = "en"
    if store is not None and callback.from_user is not None:
        lang = (await store.get(callback.from_user.id)).language or "en"
    is_am = lang == "am"
    reason = callback.data.split(":", 2)[2]
    await state.update_data(report_reason=reason)
    await state.set_state(SafetyStates.waiting_for_description)
    if callback.message:
        text = (
            f"ምክንያት: <b>{escape(reason)}</b>\n\n"
            "<blockquote>ተጨማሪ ዝርዝር ይጻፉ ወይም <b>አሁን ላክ</b> ይጫኑ:</blockquote>"
            if is_am
            else f"Reason: <b>{escape(reason)}</b>\n\n"
            "<blockquote>Enter optional details for our Trust &amp; Safety team, or tap Submit Now:</blockquote>"
        )
        await rich_answer(
            callback.message,
            text,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("አሁን ላክ" if is_am else "Submit Now", "safety:submit", emoji="✅", style="success")]]
            ),
        )
    await callback.answer()


@router.callback_query(SafetyStates.waiting_for_description, F.data == "safety:submit")
async def cb_submit_report(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    if callback.message:
        await _submit_report(callback.message, state, store, api, session, description=None)
    await callback.answer()


@router.message(SafetyStates.waiting_for_description, F.text)
async def msg_submit_report(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session:
        return
    raw = (message.text or "").strip()
    desc = None if raw in ("-", "skip", "Skip") else raw[:1000]
    await _submit_report(message, state, store, api, session, description=desc)


async def _submit_report(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session,
    description: str | None,
) -> None:
    data = await state.get_data()
    try:
        await api.file_report(
            session,
            reported_user_id=str(data.get("report_user_id") or ""),
            reason=str(data.get("report_reason") or "OTHER"),
            description=description,
            conversation_id=data.get("report_conversation_id"),
        )
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return

    await state.clear()
    is_am = session.language == "am"
    await rich_answer(
        message,
        (
            f"{pe('✅')} <b>ሪፖርቱ ተልኳል</b>\n\n"
            "<blockquote>ማህበረሰባችንን ደህንነቱ የተጠበቀ ለማድረግ እናመሰግናለን። ቡድናችን በ24 ሰዓት ውስጥ ይመረምረዋል።</blockquote>"
            if is_am
            else f"{pe('✅')} <b>Report Submitted</b>\n\n"
            "<blockquote>Thank you for keeping our community safe. Our moderation team reviews all reports within 24 hours.</blockquote>"
        ),
        reply_markup=home_button_keyboard(session.language),
    )
