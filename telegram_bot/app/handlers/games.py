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


def _resolve_gender(session) -> str:
    if session is None:
        return ""
    for raw in (
        getattr(session, "fayda_gender", ""),
        (getattr(session, "profile_draft", None) or {}).get("gender", ""),
    ):
        g = str(raw or "").strip().upper()
        if g in ("MALE", "FEMALE"):
            return g
    portal = str(getattr(session, "portal", "") or "").strip().upper()
    if portal == "MEN":
        return "MALE"
    if portal == "WOMEN":
        return "FEMALE"
    return ""


def _hub_text(has_webapp: bool = False, lang: str = "am", gender: str = "") -> str:
    if lang != "am":
        if not has_webapp:
            return (
                f"{pe('🎮')} <b>Agar Dating Game</b>\n\n"
                "⚠️ Game URL is not configured. Set HTTPS <code>GAME_WEBAPP_URL</code>."
            )
        if gender == "MALE":
            craft_line = "🏗️ <b>Build a House</b> — Complete all 5 house-building puzzles."
        elif gender == "FEMALE":
            craft_line = "🫖 <b>Brew Coffee</b> — Complete all 5 coffee ceremony puzzles."
        else:
            craft_line = (
                "🫖 <b>Brew Coffee</b> (Women) / 🏗️ <b>Build a House</b> (Men) — "
                "Complete 5 interactive puzzles."
            )
        craft3d = (
            "🏠 <b>3D Build a House</b>" if gender == "MALE"
            else "🫖 <b>3D Coffee Ceremony</b>" if gender == "FEMALE"
            else "🏠 <b>3D House</b> (Men) / 🫖 <b>3D Coffee</b> (Women)"
        )
        return (
            f"{pe('🎮')} <b>Agar Dating Game</b>\n\n"
            f"{craft3d} — 1000 levels in real 3D. Turn the house, walk through every room, "
            "and use your memory to build and serve.\n"
            "☕ <b>Coffee or Tea?</b> — Pick picture cards to see your match %.\n"
            f"{craft_line}\n\n"
            f"🪙 Earn up to {GAME_DAILY_COIN_CAP} coins/day."
        )
    if not has_webapp:
        return (
            f"{pe('🎮')} <b>የአጋር ጨዋታ</b>\n\n"
            "⚠️ የጨዋታው አድራሻ ገና አልተዘጋጀም። HTTPS <code>GAME_WEBAPP_URL</code> ያስገቡ።"
        )
    if gender == "MALE":
        craft_line = "🏗️ <b>ቤት መሥራት</b> — 5 የቤት ግንባታ እንቆቅልሾችን ያጠናቅቁ።"
    elif gender == "FEMALE":
        craft_line = "🫖 <b>ቡና ማፍላት</b> — 5 የቡና እንቆቅልሾችን ያጠናቅቁ።"
    else:
        craft_line = "🫖 <b>ቡና ማፍላት</b> (ለሴቶች) / 🏗️ <b>ቤት መሥራት</b> (ለወንዶች) — 5 እንቆቅልሾችን ያጠናቅቁ።"
    craft3d = (
        "🏠 <b>3D ቤት መሥራት</b>" if gender == "MALE"
        else "🫖 <b>3D የቡና ሥነ ሥርዓት</b>" if gender == "FEMALE"
        else "🏠 <b>3D ቤት</b> (ለወንዶች) / 🫖 <b>3D ቡና</b> (ለሴቶች)"
    )
    return (
        f"{pe('🎮')} <b>የአጋር ጨዋታ</b>\n\n"
        f"{craft3d} — 1000 ደረጃዎች በእውነተኛ 3D። ቤቱን ያዙሩት፣ ወደ እያንዳንዱ ክፍል ይግቡ፣ "
        "በአእምሮዎ አስታውሰው ይገንቡ።\n"
        "☕ <b>ቡና ወይስ ሻይ?</b> — የስዕል ካርዶችን ይምረጡ፣ የመመሳሰል መጠንዎን (%) ይዩ።\n"
        f"{craft_line}\n\n"
        f"🪙 በቀን እስከ {GAME_DAILY_COIN_CAP} ሳንቲም ያግኙ።"
    )


async def cmd_games(message: Message, settings: Settings, store: SessionStore | None = None) -> None:
    lang = "am"
    gender = ""
    if store is not None and message.from_user is not None:
        session = await store.get(message.from_user.id)
        lang = session.language or "am"
        gender = _resolve_gender(session)
    url = settings.game_webapp_url.strip()
    await rich_answer(
        message,
        _hub_text(has_webapp=url.startswith("https://"), lang=lang, gender=gender),
        reply_markup=games_hub_keyboard(url, lang=lang),
    )


@router.callback_query(F.data == "nav:games")
async def cb_games_hub(callback: CallbackQuery, settings: Settings, store: SessionStore | None = None) -> None:
    lang = "am"
    gender = ""
    if store is not None and callback.from_user is not None:
        session = await store.get(callback.from_user.id)
        lang = session.language or "am"
        gender = _resolve_gender(session)
    url = settings.game_webapp_url.strip()
    if callback.message:
        await rich_answer(
            callback.message,
            _hub_text(has_webapp=url.startswith("https://"), lang=lang, gender=gender),
            reply_markup=games_hub_keyboard(url, lang=lang),
        )
    await callback.answer()
