"""Unit tests for the Agar Instant View Mini App game launcher."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
import pytest

from app.config import Settings
from app.handlers.games import cb_games_hub, cmd_games, games_hub_keyboard
from app.keyboards import main_menu_inline_keyboard, standard_main_menu_keyboard


def test_games_menu_only_has_instant_view_and_nav() -> None:
    webapp_kb = games_hub_keyboard("https://example.com/game")
    assert len(webapp_kb.inline_keyboard) == 2
    assert webapp_kb.inline_keyboard[0][0].web_app is not None
    assert webapp_kb.inline_keyboard[0][0].web_app.url == "https://example.com/game"

    nav_cbs = [b.callback_data for b in webapp_kb.inline_keyboard[1]]
    assert nav_cbs == ["nav:menu", "nav:discover"]

    std_cbs = [b.callback_data for r in standard_main_menu_keyboard().inline_keyboard for b in r]
    assert "nav:games" in std_cbs

    main_cbs = [b.callback_data for r in main_menu_inline_keyboard(True, True, "MEN").inline_keyboard for b in r]
    assert "nav:games" in main_cbs


@pytest.mark.asyncio
async def test_games_hub_and_command_render_instant_view() -> None:
    settings = Settings(game_webapp_url="https://example.com/game")

    cb = MagicMock()
    cb.data = "nav:games"
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.edit_text = AsyncMock()

    await cb_games_hub(cb, settings)
    cb.message.edit_text.assert_awaited_once()
    assert "Instant View" in cb.message.edit_text.call_args.args[0]

    msg = MagicMock()
    msg.answer = AsyncMock()
    await cmd_games(msg, settings)
    msg.answer.assert_awaited_once()
    assert "Instant View" in msg.answer.call_args.args[0]
