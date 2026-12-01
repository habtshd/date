"""Instant View (Telegram Mini App WebView) game launcher for Agar."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)

from ..config import Settings
from ..formatters import pe
from ..keyboards import ibtn
from .helpers import rich_answer

router = Router(name="games")


def games_hub_keyboard(webapp_url: str = "") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if webapp_url.startswith("https://"):
        rows.append(
            [
                InlineKeyboardButton(
                    text="🎮 Play Agar Sparks (Instant View)",
                    web_app=WebAppInfo(url=webapp_url),
                )
            ]
        )
    rows.append(
        [
            ibtn("Home Hub", "nav:menu", emoji="🏠"),
            ibtn("Discover", "nav:discover", emoji="🔍"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _hub_text(has_webapp: bool = False) -> str:
    if has_webapp:
        return (
            f"{pe('🎮')} <b>Agar Sparks — Instant View Game</b>\n\n"
            "Tap <b>🎮 Play Agar Sparks (Instant View)</b> below to open the visual HTML5 game "
            "(<b>Heart Catcher</b>, <b>Memory Match</b>, <b>Spin Wheel</b> &amp; <b>Neon Leaderboard</b>) "
            "right inside Telegram!"
        )
    return (
        f"{pe('🎮')} <b>Agar Sparks — Instant View Game</b>\n\n"
        "⚠️ Game Instant View URL is not configured yet. Set an HTTPS <code>GAME_WEBAPP_URL</code> in <code>.env</code>."
    )


@router.message(Command("game", "games"))
async def cmd_games(message: Message, settings: Settings) -> None:
    url = settings.game_webapp_url.strip()
    await rich_answer(
        message,
        _hub_text(has_webapp=url.startswith("https://")),
        reply_markup=games_hub_keyboard(url),
    )


@router.callback_query(F.data == "nav:games")
async def cb_games_hub(callback: CallbackQuery, settings: Settings) -> None:
    url = settings.game_webapp_url.strip()
    if callback.message:
        await callback.message.edit_text(
            _hub_text(has_webapp=url.startswith("https://")),
            reply_markup=games_hub_keyboard(url),
        )
    await callback.answer()
