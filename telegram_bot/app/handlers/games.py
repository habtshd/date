"""Agar dating game (Amharic Telegram Mini App) launcher."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from ..config import Settings
from ..constants import GAME_DAILY_COIN_CAP, tr_label
from ..formatters import pe
from ..keyboards import ibtn
from ..storage import SessionStore
from .helpers import rich_answer

router = Router(name="games")


def games_hub_keyboard(webapp_url: str = "", lang: str = "am") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if webapp_url.startswith("https://"):
        btn_label = "🎮 ጨዋታውን ጀምር" if lang == "am" else "🎮 Start Game"
        rows.append([InlineKeyboardButton(text=btn_label, web_app=WebAppInfo(url=webapp_url))])
    rows.append(
        [
            ibtn(tr_label("Wallet", lang), "wallet:open", emoji="🪙"),
            ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _hub_text(has_webapp: bool = False, lang: str = "am") -> str:
    if lang != "am":
        if has_webapp:
            return (
                f"{pe('🎮')} <b>Agar Dating Game</b>\n\n"
                "☕ <b>Coffee or Tea?</b> — Pick picture cards to see your match %.\n"
                "🫖 <b>Brew Coffee</b> — Complete all 5 coffee ceremony puzzles.\n\n"
                f"🪙 Earn up to {GAME_DAILY_COIN_CAP} coins/day."
            )
        return (
            f"{pe('🎮')} <b>Agar Dating Game</b>\n\n"
            "⚠️ Game URL is not configured. Set HTTPS <code>GAME_WEBAPP_URL</code>."
        )
    if has_webapp:
        return (
            f"{pe('🎮')} <b>የአጋር ጨዋታ</b>\n\n"
            "☕ <b>ቡና ወይስ ሻይ?</b> — የስዕል ካርዶችን ይምረጡ፣ የመመሳሰል መጠንዎን (%) ይዩ።\n"
            "🫖 <b>ቡና ማፍላት</b> — 5 የቡና እንቆቅልሾችን ያጠናቅቁ።\n\n"
            f"🪙 በቀን እስከ {GAME_DAILY_COIN_CAP} ሳንቲም ያግኙ።"
        )
    return (
        f"{pe('🎮')} <b>የአጋር ጨዋታ</b>\n\n"
        "⚠️ የጨዋታው አድራሻ ገና አልተዘጋጀም። HTTPS <code>GAME_WEBAPP_URL</code> ያስገቡ።"
    )


async def cmd_games(message: Message, settings: Settings, store: SessionStore | None = None) -> None:
    lang = "am"
    if store is not None and message.from_user is not None:
        lang = (await store.get(message.from_user.id)).language or "am"
    url = settings.game_webapp_url.strip()
    await rich_answer(
        message,
        _hub_text(has_webapp=url.startswith("https://"), lang=lang),
        reply_markup=games_hub_keyboard(url, lang=lang),
    )


@router.callback_query(F.data == "nav:games")
async def cb_games_hub(callback: CallbackQuery, settings: Settings, store: SessionStore | None = None) -> None:
    lang = "am"
    if store is not None and callback.from_user is not None:
        lang = (await store.get(callback.from_user.id)).language or "am"
    url = settings.game_webapp_url.strip()
    if callback.message:
        await rich_answer(
            callback.message,
            _hub_text(has_webapp=url.startswith("https://"), lang=lang),
            reply_markup=games_hub_keyboard(url, lang=lang),
        )
    await callback.answer()
