"""Unit tests for Auto-Delete Previous Menu Message middleware & helper functions."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Chat, Message, User

from app.handlers.helpers import (
    PRESERVE_CALLBACK_KEYWORDS,
    _delete_message_best_effort,
    _handle_callback_query,
    should_preserve_callback_message,
)


def _make_mock_message(message_id: int = 123, chat_id: int = 456) -> Message:
    bot = AsyncMock()
    bot.delete_message = AsyncMock(return_value=True)

    chat = MagicMock(spec=Chat)
    chat.id = chat_id

    user = MagicMock(spec=User)
    user.id = 789

    msg = MagicMock(spec=Message)
    msg.message_id = message_id
    msg.chat = chat
    msg.from_user = user
    msg.bot = bot
    msg.edit_text = AsyncMock()
    msg.edit_media = AsyncMock()
    msg.edit_caption = AsyncMock()
    msg.edit_reply_markup = AsyncMock()
    return msg


def _make_mock_callback(data: str, message: Message | None = None) -> CallbackQuery:
    if message is None:
        message = _make_mock_message()

    cb = MagicMock(spec=CallbackQuery)
    cb.data = data
    cb.message = message
    cb.bot = message.bot
    cb.from_user = message.from_user
    cb.answer = AsyncMock()
    return cb


@pytest.mark.asyncio
async def test_delete_message_best_effort_success() -> None:
    msg = _make_mock_message(101, 202)
    result = await _delete_message_best_effort(msg)
    assert result is True
    msg.bot.delete_message.assert_awaited_once_with(chat_id=202, message_id=101)


@pytest.mark.asyncio
async def test_delete_message_best_effort_ignores_older_than_48h_and_missing() -> None:
    msg = _make_mock_message(101, 202)
    # Simulate Telegram error for messages older than 48 hours
    msg.bot.delete_message = AsyncMock(
        side_effect=TelegramBadRequest(
            method=MagicMock(),
            message="Bad Request: message can't be deleted",
        )
    )
    result = await _delete_message_best_effort(msg)
    assert result is False  # Safely caught, no crash

    # Simulate already deleted message
    msg.bot.delete_message = AsyncMock(
        side_effect=TelegramBadRequest(
            method=MagicMock(),
            message="Bad Request: message to delete not found",
        )
    )
    result2 = await _delete_message_best_effort(msg)
    assert result2 is False


def test_preserve_callback_keywords() -> None:
    for kw in ("stage", "next", "code", "resend", "cancel", "ordqty"):
        assert kw in PRESERVE_CALLBACK_KEYWORDS
        assert should_preserve_callback_message(f"action:{kw}") is True
        assert should_preserve_callback_message(f"{kw}:start") is True

    # Normal navigation and actions should NOT be preserved (they should be auto-deleted)
    assert should_preserve_callback_message("nav:menu") is False
    assert should_preserve_callback_message("nav:discover") is False
    assert should_preserve_callback_message("nav:matches") is False
    assert should_preserve_callback_message("portal:select:MEN") is False
    assert should_preserve_callback_message("verify:start") is False

    # Unauthorized, failed, or in-place flags force preservation
    assert should_preserve_callback_message("nav:menu", is_unauthorized=True) is True
    assert should_preserve_callback_message("nav:menu", is_failed=True) is True
    assert should_preserve_callback_message("nav:menu", was_edited_in_place=True) is True


@pytest.mark.asyncio
async def test_handle_callback_query_dispatches_and_deletes_previous_menu() -> None:
    msg = _make_mock_message(111, 222)
    cb = _make_mock_callback("nav:profile", message=msg)

    async def mock_handler(event: CallbackQuery, data: dict) -> str:
        # Handler executes and sends next reply
        return "next_reply_sent"

    result = await _handle_callback_query(mock_handler, cb, {})
    assert result == "next_reply_sent"
    # Previous menu message was deleted
    msg.bot.delete_message.assert_awaited_once_with(chat_id=222, message_id=111)


@pytest.mark.asyncio
async def test_handle_callback_query_preserves_on_preserved_keywords() -> None:
    for action in ("auth:cancel", "onb:stage:2", "disc:next", "auth:code", "auth:resend_otp", "pay:ordqty:3"):
        msg = _make_mock_message(333, 444)
        cb = _make_mock_callback(action, message=msg)

        async def mock_handler(event: CallbackQuery, data: dict) -> None:
            pass

        await _handle_callback_query(mock_handler, cb, {})
        # Should NOT delete preserved messages
        msg.bot.delete_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_callback_query_preserves_on_in_place_edit() -> None:
    msg = _make_mock_message(555, 666)
    cb = _make_mock_callback("disc:view_card", message=msg)

    async def mock_in_place_handler(event: CallbackQuery, data: dict) -> None:
        # Handler updates message in place
        await event.message.edit_text("Updated Card in place")

    await _handle_callback_query(mock_in_place_handler, cb, {})
    # Since message was updated in-place, it must NOT be deleted
    msg.bot.delete_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_callback_query_preserves_on_failed_action() -> None:
    msg = _make_mock_message(777, 888)
    cb = _make_mock_callback("nav:secret", message=msg)

    async def failing_handler(event: CallbackQuery, data: dict) -> None:
        raise RuntimeError("Network error")

    with pytest.raises(RuntimeError):
        await _handle_callback_query(failing_handler, cb, {})

    # Failed action must NOT delete previous message
    msg.bot.delete_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_callback_query_preserves_on_unauthorized_alert() -> None:
    msg = _make_mock_message(999, 1000)
    cb = _make_mock_callback("admin:metrics", message=msg)

    async def unauthorized_handler(event: CallbackQuery, data: dict) -> None:
        await event.answer("Admin login required", show_alert=True)

    await _handle_callback_query(unauthorized_handler, cb, {})
    # Unauthorized action must NOT delete message
    msg.bot.delete_message.assert_not_awaited()
