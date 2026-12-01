"""Minimal Telegram message helpers for the Agar dating bot."""

from __future__ import annotations

import logging
from typing import Any, Optional

from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import InlineKeyboardMarkup, Message

logger = logging.getLogger(__name__)


async def delete_message_safe(message: Message) -> bool:
    """Best-effort delete a message (used for 3s Congrats auto-delete)."""
    try:
        await message.delete()
        return True
    except TelegramAPIError as exc:
        logger.debug("Non-fatal delete error: %s", exc)
        return False
    except Exception as exc:
        logger.debug("Unexpected delete error: %s", exc)
        return False


async def edit_or_send(
    target: Message,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    *,
    prefer_edit: bool = False,
) -> Message:
    """Edit message text in place when appropriate, otherwise send a new message."""
    if prefer_edit and not target.photo:
        try:
            edited = await target.edit_text(text, reply_markup=reply_markup)
            if isinstance(edited, Message):
                return edited
            return target
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return target
        except Exception:
            pass
    return await target.answer(text, reply_markup=reply_markup)


def _valid_photo_ref(profile: dict[str, Any]) -> Optional[str]:
    file_id = str(profile.get("photo_file_id") or "").strip()
    if file_id:
        return file_id
    url = str(profile.get("photo_url") or "").strip()
    if url.startswith(("http://", "https://")) and "localhost" not in url and "127.0.0.1" not in url:
        return url
    return None


async def send_profile_card(
    target: Message,
    text: str,
    profile: dict[str, Any],
    reply_markup: InlineKeyboardMarkup,
    *,
    viewer_is_verified: bool,
) -> Message:
    """Send a profile card; only attach the photo when viewer is Verified and unlocked."""
    if viewer_is_verified and not profile.get("photos_locked"):
        photo_ref = _valid_photo_ref(profile)
        if photo_ref:
            try:
                return await target.answer_photo(
                    photo=photo_ref,
                    caption=text[:1024],
                    reply_markup=reply_markup,
                )
            except Exception as exc:
                logger.warning("Failed to send photo card, falling back to text: %s", exc)
    return await target.answer(text, reply_markup=reply_markup)
