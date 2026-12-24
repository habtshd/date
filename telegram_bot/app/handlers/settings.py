"""Account & security settings handlers."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..formatters import pe
from ..keyboards import back_to_menu_row, ibtn, settings_keyboard
from ..storage import SessionStore, UserSession
from .helpers import ensure_user_ready, handle_api_error, rich_answer

router = Router(name="settings")


async def render_settings(
    target: Message,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
) -> None:
    try:
        user = await api.get_me(session)
    except ApiError as exc:
        await handle_api_error(target, exc, store)
        return

    is_am = session.language == "am"
    phone = escape(str(user.get("phoneNumber") or session.phone_number or ("አልተገናኘም" if is_am else "Not connected")))
    badge = (
        f"{pe('✅')} {'በፋይዳ ተረጋግጧል' if is_am else 'Fayda ID Verified'} {pe('🇪🇹')}"
        if session.is_verified
        else escape(session.verification_status.replace("_", " ").title())
    )
    text = (
        f"{pe('✨')} <b>መለያና ደህንነት</b>\n\n"
        f"<blockquote>"
        f"{pe('📱')} <b>ስልክ:</b> <code>{phone}</code>\n"
        f"{pe('🪪')} <b>ማንነት:</b> {badge}"
        f"</blockquote>\n\n"
        "ከታች ይምረጡ:"
        if is_am
        else f"{pe('✨')} <b>Account &amp; Security Settings</b>\n\n"
        f"<blockquote>"
        f"{pe('📱')} <b>Phone:</b> <code>{phone}</code>\n"
        f"{pe('🪪')} <b>Identity:</b> {badge}"
        f"</blockquote>\n\n"
        "Select an option below:"
    )
    await rich_answer(
        target,
        text,
        reply_markup=settings_keyboard(lang=session.language),
    )


async def cmd_settings(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await ensure_user_ready(message, store, api)
    if not session:
        return
    await render_settings(message, store, api, session)


@router.callback_query(F.data == "settings:blocks")
async def cb_blocked_users(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    try:
        blocks = await api.get_blocked_users(session)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return

    if not callback.message:
        await callback.answer()
        return

    is_am = session.language == "am"
    if not blocks:
        await rich_answer(
            callback.message,
            (
                "🚫 <b>የታገዱ ሰዎች</b>\n\n<blockquote>ማንንም አላገዱም።</blockquote>"
                if is_am
                else "🚫 <b>Blocked Users</b>\n\n<blockquote>You haven't blocked anyone.</blockquote>"
            ),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row(session.language)]),
        )
        await callback.answer()
        return

    rows = []
    for b in blocks[:15]:
        uid = str(b.get("blockedUserId") or b.get("userId") or b.get("id") or "")
        name = str(b.get("firstName") or uid or ("ተጠቃሚ" if is_am else "User"))
        if uid:
            label = f"እገዳ አንሳ {name}" if is_am else f"Unblock {name}"
            rows.append([ibtn(label, f"safety:unblock:{uid}", emoji="✅", style="success")])
    rows.append(back_to_menu_row(session.language))
    await rich_answer(
        callback.message,
        "🚫 <b>የታገዱ ሰዎች</b>\nእገዳ ለማንሳት ይንኩ:" if is_am else "🚫 <b>Blocked Users</b>\nTap to unblock:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )
    await callback.answer()


@router.callback_query(F.data == "settings:legal")
async def cb_legal_info(callback: CallbackQuery, store: SessionStore | None = None) -> None:
    lang = "en"
    if store is not None and callback.from_user is not None:
        lang = (await store.get(callback.from_user.id)).language or "en"
    is_am = lang == "am"
    if callback.message:
        text = (
            f"{pe('💎')} <b>የግላዊነት ፖሊሲና የደህንነት መመሪያ</b>\n\n"
            "<blockquote expandable>"
            "• <b>ባዮሜትሪክስ አይቀመጥም:</b> ከፋይዳ ካርድዎ ስም፣ የልደት ቀን፣ ጾታ፣ አድራሻና ቁጥር ይቀመጣሉ። የካርዱን ፎቶ የሚያየው የማረጋገጫ ቡድናችን ብቻ ነው።\n"
            "• <b>ግላዊነት:</b> ስልክ ቁጥርና የግል ሪፖርቶች በጭራሽ አይጋሩም።\n"
            "• <b>እገዳ:</b> ማገድ በፍለጋ፣ በተዛማጆችና በውይይት እንዳይታዩ ያደርጋል።\n"
            "• <b>ትክክለኛ ግንኙነት:</b> ለአንድ ግንኙነት አንድ ጊዜ 150 ብር።"
            "</blockquote>"
            if is_am
            else f"{pe('💎')} <b>Privacy Policy &amp; Safety Guidelines</b>\n\n"
            "<blockquote expandable>"
            "• <b>No Biometrics Stored:</b> We keep the name, birth date, gender, address and number from your Fayda card. Only our review team sees the card photo.\n"
            "• <b>Privacy Isolation:</b> Phone numbers and private reports are never shared.\n"
            "• <b>Bidirectional Blocking:</b> Blocking removes visibility across Discovery, Matches, and Chat.\n"
            "• <b>Intentional Conversations:</b> One-time 150 ETB unlock per match."
            "</blockquote>"
        )
        await rich_answer(
            callback.message,
            text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row(lang)]),
        )
    await callback.answer()
