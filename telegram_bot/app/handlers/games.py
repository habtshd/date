"""Agar dating game (Amharic Telegram Mini App) launcher."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from ..config import Settings
from ..constants import GAME_DAILY_COIN_CAP, tr_label
from ..formatters import pe
from ..keyboards import ibtn
from .helpers import rich_answer

router = Router(name="games")


def games_hub_keyboard(webapp_url: str = "", lang: str = "am") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if webapp_url.startswith("https://"):
        rows.append([InlineKeyboardButton(text="🎮 ጨዋታውን ጀምር", web_app=WebAppInfo(url=webapp_url))])
    rows.append(
        [
            ibtn(tr_label("Wallet", lang), "wallet:open", emoji="🪙"),
            ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _hub_text(has_webapp: bool = False) -> str:
    if has_webapp:
        return (
            f"{pe('🎮')} <b>የአጋር ጨዋታ</b>\n\n"
            "☕ <b>ቡና ወይስ ሻይ?</b> — የስዕል ካርዶችን ይምረጡ፣ ከሌሎች ጋር ያለዎትን የመመሳሰል መጠን (%) ይዩ።\n"
            "🫖 <b>ቡና ማፍላት</b> — የቡና ሥነ ሥርዓቱን በቅደም ተከተል ያጠናቅቁ።\n\n"
            f"🪙 በመጫወት ሳንቲም ያግኙ (በቀን እስከ {GAME_DAILY_COIN_CAP})። ሳንቲሞች ፍላጎት ለመላክ ያገለግላሉ፤ "
            "ወደ ገንዘብ አይቀየሩም።"
        )
    return (
        f"{pe('🎮')} <b>የአጋር ጨዋታ</b>\n\n"
        "⚠️ የጨዋታው አድራሻ ገና አልተዘጋጀም። HTTPS <code>GAME_WEBAPP_URL</code> ያስገቡ።"
    )


async def cmd_games(message: Message, settings: Settings) -> None:
    url = settings.game_webapp_url.strip()
    await rich_answer(message, _hub_text(has_webapp=url.startswith("https://")), reply_markup=games_hub_keyboard(url))


@router.callback_query(F.data == "nav:games")
async def cb_games_hub(callback: CallbackQuery, settings: Settings) -> None:
    url = settings.game_webapp_url.strip()
    if callback.message:
        await rich_answer(
            callback.message,
            _hub_text(has_webapp=url.startswith("https://")),
            reply_markup=games_hub_keyboard(url),
        )
    await callback.answer()
