"""Wallet: in-app coins (no cash-out).

Coins come from the Agar game (daily cap) or a verified top-up receipt, and are spent on
sending interest. The 150 ETB unlock after an interest is accepted is separate.
"""

from __future__ import annotations

import asyncio
import logging
from html import escape
from typing import Any, Optional

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from ..api_client import ApiError, BackendApiClient
from ..config import Settings
from ..constants import (
    GAME_DAILY_COIN_CAP,
    INTEREST_COST_COINS,
    OFFICIAL_PAYMENT_ACCOUNTS,
    SUPPORT_CONTACTS,
    TOPUP_PACKAGES,
    tr_label,
)
from ..formatters import pe
from ..keyboards import ibtn
from ..receipt_qr import ReceiptQrData, ReceiptQrError, clean_typed_reference, decode_receipt_qr_from_image
from ..receipt_verify import verify_receipt
from ..states import PaymentStates
from ..storage import SessionStore, UserSession
from .helpers import ensure_user_ready, rich_answer

logger = logging.getLogger(__name__)

router = Router(name="wallet")

_PACKAGE_COINS: dict[int, int] = dict(TOPUP_PACKAGES)

_TX_LABELS: dict[str, tuple[str, str]] = {
    "GAME_EARN": ("🎮 Game", "🎮 ጨዋታ"),
    "TOPUP": ("💳 Top-up", "💳 ተሞልቷል"),
    "INTEREST": ("💌 Interest sent", "💌 ፍላጎት ተልኳል"),
}


def game_url(settings: Optional[Settings]) -> str:
    url = str(getattr(settings, "game_webapp_url", "") or "").strip()
    return url if url.startswith("https://") else ""


def game_button(settings: Optional[Settings], lang: str) -> Optional[InlineKeyboardButton]:
    url = game_url(settings)
    if not url:
        return None
    return InlineKeyboardButton(
        text="🎮 ተጫውተው ሳንቲም ያግኙ" if lang == "am" else "🎮 Play & earn coins",
        web_app=WebAppInfo(url=url),
    )


def topup_buttons(lang: str) -> list[list[InlineKeyboardButton]]:
    return [
        [
            ibtn(
                f"{etb} ብር → {coins} ሳንቲም" if lang == "am" else f"{etb} ETB → {coins} coins",
                f"wallet:topup:{etb}",
                emoji="💳",
                style="success",
            )
        ]
        for etb, coins in TOPUP_PACKAGES
    ]


def wallet_keyboard(settings: Optional[Settings], lang: str) -> InlineKeyboardMarkup:
    rows = topup_buttons(lang)
    btn = game_button(settings, lang)
    if btn is not None:
        rows.append([btn])
    rows.append([ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def format_wallet(wallet: dict[str, Any], lang: str) -> str:
    balance = int(wallet.get("balance") or 0)
    today = int(wallet.get("gameCoinsToday") or 0)
    cap = int(wallet.get("dailyGameCap") or GAME_DAILY_COIN_CAP)
    cost = int(wallet.get("interestCost") or INTEREST_COST_COINS)
    tx_lines = []
    for tx in list(wallet.get("transactions") or [])[:5]:
        en, am = _TX_LABELS.get(str(tx.get("type")), (str(tx.get("type")), str(tx.get("type"))))
        delta = int(tx.get("delta") or 0)
        tx_lines.append(f"• {am if lang == 'am' else en}: <b>{'+' if delta > 0 else ''}{delta}</b>")
    history = "\n".join(tx_lines)
    if lang == "am":
        text = (
            f"{pe('🪙')} <b>የእርስዎ ቦርሳ</b>\n\n"
            f"• <b>ቀሪ ሳንቲም:</b> <b>{balance}</b>\n"
            f"• <b>ዛሬ ከጨዋታ:</b> {today}/{cap}\n"
            f"• <b>ፍላጎት መላክ:</b> {cost} ሳንቲም\n\n"
            "<blockquote>ሳንቲሞች በመተግበሪያው ውስጥ ብቻ ያገለግላሉ — ወደ ገንዘብ አይቀየሩም።\n"
            "ፍላጎትዎ ከተቀበለ በኋላ ግንኙነቱን ለመክፈት የሚከፈለው 150 ብር እንዳለ ነው።</blockquote>"
        )
        if history:
            text += f"\n\n<b>የቅርብ ጊዜ እንቅስቃሴ</b>\n{history}"
        return text
    text = (
        f"{pe('🪙')} <b>Your Wallet</b>\n\n"
        f"• <b>Balance:</b> <b>{balance}</b> coins\n"
        f"• <b>From games today:</b> {today}/{cap}\n"
        f"• <b>Sending interest:</b> {cost} coins\n\n"
        "<blockquote>Coins are for use inside Agar only — they can't be cashed out.\n"
        "The 150 ETB unlock after someone accepts your interest stays the same.</blockquote>"
    )
    if history:
        text += f"\n\n<b>Recent activity</b>\n{history}"
    return text


def low_balance_text(balance: int, needed: int, lang: str) -> str:
    if lang == "am":
        return (
            f"{pe('🪙')} <b>በቂ ሳንቲም የለዎትም</b>\n\n"
            f"ፍላጎት ለመላክ <b>{needed}</b> ሳንቲም ያስፈልጋል፤ ያለዎት <b>{balance}</b> ነው።\n\n"
            "ቦርሳዎን ይሙሉ ወይም ጨዋታ ተጫውተው ሳንቲም ያግኙ (በቀን እስከ "
            f"{GAME_DAILY_COIN_CAP})።"
        )
    return (
        f"{pe('🪙')} <b>Not enough coins</b>\n\n"
        f"Sending interest costs <b>{needed}</b> coins; you have <b>{balance}</b>.\n\n"
        f"Top up your wallet, or play the game to earn coins (up to {GAME_DAILY_COIN_CAP} a day)."
    )


async def prompt_low_balance(
    event: CallbackQuery | Message,
    session: UserSession,
    payload: dict[str, Any],
    settings: Optional[Settings] = None,
) -> None:
    """Interest was refused for too few coins: offer a top-up or the game."""
    if settings is None:
        try:
            from ..config import get_settings

            settings = get_settings()
        except Exception:
            settings = None
    lang = session.language or "en"
    balance = int(payload.get("balance") or 0)
    needed = int(payload.get("needed") or INTEREST_COST_COINS)
    session.coins = balance
    is_message = isinstance(event, Message)
    target = event if is_message else getattr(event, "message", None)
    if not is_message:
        await event.answer(
            "በቂ ሳንቲም የለም — ቦርሳዎን ይሙሉ" if lang == "am" else "Not enough coins — top up your wallet",
            show_alert=False,
        )
    if target is not None:
        await rich_answer(target, low_balance_text(balance, needed, lang), reply_markup=wallet_keyboard(settings, lang))


@router.callback_query(F.data.in_({"wallet:open", "nav:wallet"}))
async def cb_wallet_open(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    lang = session.language or "en"
    try:
        wallet = await api.get_wallet(session)
        await store.save(session)
    except ApiError:
        wallet = {"balance": session.coins}
    await rich_answer(callback.message, format_wallet(wallet, lang), reply_markup=wallet_keyboard(settings, lang))
    await callback.answer()


@router.callback_query(F.data.startswith("wallet:topup:"))
async def cb_wallet_topup(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    lang = session.language or "en"
    try:
        amount = int(callback.data.split(":")[-1])
    except ValueError:
        amount = 0
    coins = _PACKAGE_COINS.get(amount)
    if not coins or not callback.message:
        await callback.answer()
        return
    await state.set_state(PaymentStates.waiting_for_topup_receipt)
    await state.update_data(topup_amount=amount)
    accounts = "".join(
        f"• <b>{escape(acc['bank'])}:</b> <code>{acc['accountNumber']}</code>\n" for acc in OFFICIAL_PAYMENT_ACCOUNTS
    )
    if lang == "am":
        text = (
            f"{pe('💳')} <b>ቦርሳ መሙያ — {amount} ብር → {coins} ሳንቲም</b>\n\n"
            f"<b>በትክክል {amount} ብር</b> ወደ ከእነዚህ አካውንቶች ወደ አንዱ ብቻ ይክፈሉ (ቴሌብር ይመረጣል):\n"
            f"{accounts}\n"
            "<blockquote>⚠️ ወደ ሌላ አካውንት ወይም በተለየ መጠን የተከፈለ ማረጋገጥ አይቻልም።</blockquote>\n\n"
            f"{pe('🧾')} ከከፈሉ በኋላ የደረሰኙን ፎቶ (QR ያለበትን) ይላኩ፣ ወይም የግብይት ቁጥሩን ይጻፉ።"
        )
    else:
        text = (
            f"{pe('💳')} <b>Wallet Top-up — {amount} ETB → {coins} coins</b>\n\n"
            f"<b>Pay exactly {amount} ETB</b> to one of these accounts only (Telebirr recommended):\n"
            f"{accounts}\n"
            "<blockquote>⚠️ Payments to any other account, or of a different amount, can't be verified.</blockquote>\n\n"
            f"{pe('🧾')} After paying, send a <b>screenshot of your receipt</b> (with its QR code), "
            "or type the <b>transaction reference</b>."
        )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            *[
                [ibtn(f"Copy {acc['bank'].split(' (')[0]}: {acc['accountNumber']}", copy_text=acc["accountNumber"], emoji="🏦", style="primary")]
                for acc in OFFICIAL_PAYMENT_ACCOUNTS
            ],
            [ibtn(tr_label("Cancel", lang), "wallet:cancel", emoji="❌", style="danger")],
        ]
    )
    await rich_answer(callback.message, text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data == "wallet:cancel")
async def cb_wallet_cancel(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    if (await state.get_state() or "").endswith("waiting_for_topup_receipt"):
        await state.clear()
    await cb_wallet_open(callback, state, store, api, settings)


async def _verify_then_credit(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
    settings: Optional[Settings],
    receipt: Optional[ReceiptQrData] = None,
    typed_reference: Optional[str] = None,
) -> None:
    lang = session.language or "en"
    amount = int((await state.get_data()).get("topup_amount") or 0)
    coins = _PACKAGE_COINS.get(amount)
    if not coins:
        await state.clear()
        await rich_answer(message, format_wallet({"balance": session.coins}, lang), reply_markup=wallet_keyboard(settings, lang))
        return
    await message.answer("🔎 ደረሰኝዎን ከባንኩ ጋር እያረጋገጥን ነው…" if lang == "am" else "🔎 Checking your receipt with the bank…")
    result = await verify_receipt(receipt, typed_reference, expected_amount=amount)
    if not result.verified or result.details is None:
        support = " or ".join(SUPPORT_CONTACTS)
        await rich_answer(
            message,
            f"❌ <b>{'ክፍያው አልተረጋገጠም' if lang == 'am' else 'Payment Not Verified'}</b>\n\n"
            f"<blockquote>{escape(result.reason)}\n\n"
            + (
                f"በትክክል <b>{amount} ብር</b> ከተዘረዘሩት አካውንቶች ወደ አንዱ ብቻ ይክፈሉ።"
                if lang == "am"
                else f"Pay exactly <b>{amount} ETB</b> to one of the listed accounts only."
            )
            + f"</blockquote>\n\n{pe('💬')} "
            + (f"ከከፈሉ ድጋፍ ሰጪን ያነጋግሩ: {support}" if lang == "am" else f"If you already paid, contact support: {support}"),
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Contact Support", url=f"https://t.me/{SUPPORT_CONTACTS[0].lstrip('@')}", emoji="💬", style="primary")],
                    [ibtn(tr_label("Cancel", lang), "wallet:cancel", emoji="❌", style="danger")],
                ]
            ),
        )
        return
    bank = (result.account or {}).get("bank") or result.details.source
    try:
        res = await api.topup_wallet(session, amount_etb=amount, reference=result.details.reference, receipt_bank=bank)
    except ApiError as exc:
        await rich_answer(message, f"⚠️ {escape(exc.message)}")
        if exc.code in ("RECEIPT_ALREADY_USED", "INVALID_PACKAGE"):
            await state.clear()
        return
    await state.clear()
    await store.save(session)
    added = int(res.get("added") or coins)
    await rich_answer(
        message,
        (
            f"{pe('🎉')} <b>{added} ሳንቲም ወደ ቦርሳዎ ገብቷል!</b>\n\nቀሪ: <b>{session.coins}</b> ሳንቲም"
            if lang == "am"
            else f"{pe('🎉')} <b>{added} coins added to your wallet!</b>\n\nBalance: <b>{session.coins}</b> coins"
        ),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn(tr_label("Explore", lang), "flow:explore", emoji="🔍", style="primary")],
                [ibtn(tr_label("Home", lang), "flow:home", emoji="🏠")],
            ]
        ),
    )


async def _topup_image(
    message: Message,
    state: FSMContext,
    bot: Bot,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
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
    await _verify_then_credit(message, state, store, api, session, settings, receipt=receipt)


@router.message(PaymentStates.waiting_for_topup_receipt, F.photo)
async def topup_receipt_photo(
    message: Message, state: FSMContext, bot: Bot, store: SessionStore, api: BackendApiClient, settings: Settings
) -> None:
    if message.photo:
        await _topup_image(message, state, bot, store, api, settings, message.photo[-1].file_id)


@router.message(PaymentStates.waiting_for_topup_receipt, F.document)
async def topup_receipt_document(
    message: Message, state: FSMContext, bot: Bot, store: SessionStore, api: BackendApiClient, settings: Settings
) -> None:
    if not message.document:
        return
    if not (message.document.mime_type or "").lower().startswith("image/"):
        await message.answer("⚠️ Please send the receipt as a photo or image (JPG/PNG).")
        return
    await _topup_image(message, state, bot, store, api, settings, message.document.file_id)


@router.message(PaymentStates.waiting_for_topup_receipt, F.text)
async def topup_receipt_text(
    message: Message, state: FSMContext, store: SessionStore, api: BackendApiClient, settings: Settings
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
    await _verify_then_credit(message, state, store, api, session, settings, typed_reference=reference)
