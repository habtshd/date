"""Shared helper utilities for rich Telegram messages, in-place media swipe, and graceful fallbacks."""

from __future__ import annotations

import asyncio
import logging
import re
from html import escape
from io import BytesIO
from typing import Any, Awaitable, Callable, Optional

from aiogram import BaseMiddleware, Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
)
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    BotCommand,
    BotCommandScopeChat,
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputFile,
    InputMediaPhoto,
    LinkPreviewOptions,
    Message,
    TelegramObject,
)

from ..api_client import ApiError, BackendApiClient
from ..constants import BOT_COMMANDS, BOT_COMMANDS_AM, CUSTOM_EMOJI_IDS
from ..formatters import (
    calculate_profile_completeness,
    fayda_review_text,
    format_profile_incomplete_message,
    pe,
)
from ..keyboards import (
    auth_welcome_keyboard,
    connection_payment_keyboard,
    connection_request_recipient_keyboard,
    fayda_gate_keyboard,
    flow_photo_permission_respond_keyboard,
    photo_permission_respond_keyboard,
    profile_incomplete_keyboard,
)
from ..storage import SessionStore, UserSession

logger = logging.getLogger(__name__)
_TG_EMOJI_RE = re.compile(r'<tg-emoji\s+emoji-id="[^"]+">([^<]*)</tg-emoji>')
_PROTECTED_HTML_RE = re.compile(r'(<tg-emoji\b[^>]*>.*?</tg-emoji>|<code\b[^>]*>.*?</code>|<[^>]+>)', re.DOTALL)
_CUSTOM_EMOJI_RE = re.compile(
    "|".join(re.escape(k) for k in sorted(CUSTOM_EMOJI_IDS.keys(), key=len, reverse=True))
)


def upgrade_to_premium_emojis(text: str) -> str:
    """Replace plain emojis that have an animated custom ID with <tg-emoji> tags."""
    if not text or not _CUSTOM_EMOJI_RE.search(text):
        return text
    parts = _PROTECTED_HTML_RE.split(text)
    for i in range(0, len(parts), 2):  # only text outside HTML tags / <tg-emoji> / <code>
        parts[i] = _CUSTOM_EMOJI_RE.sub(
            lambda m: f'<tg-emoji emoji-id="{CUSTOM_EMOJI_IDS[m.group(0)]}">{m.group(0)}</tg-emoji>',
            parts[i],
        )
    return "".join(parts)

# Cached runtime capability flags: if Telegram rejects <tg-emoji>, icon_custom_emoji_id,
# or message_effect_id, automatically degrade without retrying on every message.
_PREMIUM_EMOJI_SUPPORTED: bool = True
_MESSAGE_EFFECT_SUPPORTED: bool = True
_background_tasks: set[asyncio.Task[Any]] = set()


def _schedule_background(coro: Awaitable[Any]) -> None:
    task = asyncio.create_task(coro)  # type: ignore[arg-type]
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


async def register_chat_commands(bot: Any, chat_id: int | str, lang: str = "en") -> None:
    """Update the per-chat Telegram `/` command menu to Amharic or English."""
    if bot is None or not hasattr(bot, "set_my_commands"):
        return
    cmds = BOT_COMMANDS_AM if lang == "am" else BOT_COMMANDS
    try:
        await bot.set_my_commands(
            [BotCommand(command=cmd, description=desc) for cmd, desc in cmds],
            scope=BotCommandScopeChat(chat_id=chat_id),
        )
    except Exception as exc:
        logger.debug("Per-chat set_my_commands failed: %s", exc)


def strip_custom_emojis_html(text: str) -> str:
    """Replace <tg-emoji ...>X</tg-emoji> with plain X."""
    return _TG_EMOJI_RE.sub(r"\1", text)


def strip_button_custom_emojis(markup: Optional[InlineKeyboardMarkup]) -> Optional[InlineKeyboardMarkup]:
    """Return a copy of InlineKeyboardMarkup without icon_custom_emoji_id."""
    if markup is None:
        return None
    new_rows: list[list[InlineKeyboardButton]] = []
    for row in markup.inline_keyboard:
        new_row: list[InlineKeyboardButton] = []
        for btn in row:
            data = btn.model_dump(exclude_none=True)
            data.pop("icon_custom_emoji_id", None)
            new_row.append(InlineKeyboardButton(**data))
        new_rows.append(new_row)
    return InlineKeyboardMarkup(inline_keyboard=new_rows)


def _is_valid_remote_photo(url: Optional[str]) -> bool:
    return bool(
        isinstance(url, str)
        and url.startswith(("http://", "https://"))
        and "localhost" not in url
        and "127.0.0.1" not in url
    )


def _is_sendable_photo(photo: Any) -> bool:
    if isinstance(photo, InputFile):
        return True
    if _is_valid_remote_photo(photo):
        return True
    if isinstance(photo, str):
        stripped = photo.strip()
        return (
            len(stripped) >= 8
            and " " not in stripped
            and not stripped.startswith(("http://", "https://", "/", "data:"))
        )
    return False


_PRIVATE_SPOILER_BYTES: Optional[bytes] = None
_PRIVATE_SPOILER_FILE_ID: Optional[str] = None


def get_private_spoiler_photo() -> BufferedInputFile | str:
    """Return cached Telegram file_id or compact dark blurred JPEG for has_spoiler=True."""
    if _PRIVATE_SPOILER_FILE_ID:
        return _PRIVATE_SPOILER_FILE_ID
    global _PRIVATE_SPOILER_BYTES
    if _PRIVATE_SPOILER_BYTES is None:
        from PIL import Image, ImageDraw, ImageFilter

        img = Image.new("RGB", (320, 240), (24, 28, 46))
        draw = ImageDraw.Draw(img)
        draw.ellipse((70, 30, 250, 210), fill=(92, 62, 132))
        draw.ellipse((100, 60, 220, 180), fill=(52, 84, 138))
        img = img.filter(ImageFilter.GaussianBlur(radius=18))
        overlay = ImageDraw.Draw(img)
        overlay.arc((137, 77, 183, 123), start=180, end=0, fill=(235, 238, 250), width=7)
        overlay.rounded_rectangle((127, 105, 193, 158), radius=9, fill=(235, 238, 250))
        overlay.ellipse((154, 122, 166, 134), fill=(36, 40, 62))
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=75, optimize=True)
        _PRIVATE_SPOILER_BYTES = buf.getvalue()
    return BufferedInputFile(_PRIVATE_SPOILER_BYTES, filename="private-locked.jpg")


def _cache_spoiler_file_id_if_needed(photo_arg: Any, sent_msg: Any) -> None:
    global _PRIVATE_SPOILER_FILE_ID
    if _PRIVATE_SPOILER_FILE_ID is not None:
        return
    if isinstance(photo_arg, BufferedInputFile) and photo_arg.filename == "private-locked.jpg":
        photos = getattr(sent_msg, "photo", None)
        if isinstance(photos, (list, tuple)) and photos:
            fid = getattr(photos[-1], "file_id", None)
            if isinstance(fid, str) and len(fid) >= 8:
                _PRIVATE_SPOILER_FILE_ID = fid


async def rich_answer(
    target: Message,
    text: str,
    *,
    reply_markup: Any = None,
    message_effect_id: Optional[str] = None,
    link_preview_options: Optional[LinkPreviewOptions] = None,
) -> Message:
    """Send a rich HTML message with custom emojis & effects, degrading gracefully if rejected."""
    global _PREMIUM_EMOJI_SUPPORTED, _MESSAGE_EFFECT_SUPPORTED
    send_text = (
        upgrade_to_premium_emojis(text)
        if _PREMIUM_EMOJI_SUPPORTED
        else strip_custom_emojis_html(text)
    )
    send_markup = (
        reply_markup
        if (_PREMIUM_EMOJI_SUPPORTED or not isinstance(reply_markup, InlineKeyboardMarkup))
        else strip_button_custom_emojis(reply_markup)
    )
    send_effect = message_effect_id if _MESSAGE_EFFECT_SUPPORTED else None
    try:
        return await target.answer(
            send_text,
            reply_markup=send_markup,
            message_effect_id=send_effect,
            link_preview_options=link_preview_options,
        )
    except TelegramBadRequest as exc:
        err = str(exc).lower()
        logger.warning("rich_answer fallback triggered: %s", exc)
        if "custom_emoji" in err or "emoji" in err or "effect" in err or "style" in err:
            if "custom_emoji" in err or "emoji" in err:
                _PREMIUM_EMOJI_SUPPORTED = False
            if "effect" in err:
                _MESSAGE_EFFECT_SUPPORTED = False
            fallback_text = strip_custom_emojis_html(text)
            fallback_markup = (
                strip_button_custom_emojis(reply_markup)
                if isinstance(reply_markup, InlineKeyboardMarkup)
                else reply_markup
            )
            return await target.answer(
                fallback_text,
                reply_markup=fallback_markup,
                link_preview_options=link_preview_options,
            )
        raise


async def send_or_swipe_card(
    target: Message,
    text: str,
    photo_url: Any = None,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    *,
    edit_in_place: bool = False,
    has_spoiler: bool = False,
    message_effect_id: Optional[str] = None,
) -> None:
    """Send or edit-in-place a photo card for smooth swipe mode."""
    global _PREMIUM_EMOJI_SUPPORTED
    send_text = (
        upgrade_to_premium_emojis(text)
        if _PREMIUM_EMOJI_SUPPORTED
        else strip_custom_emojis_html(text)
    )
    send_markup = reply_markup if _PREMIUM_EMOJI_SUPPORTED else strip_button_custom_emojis(reply_markup)

    # Try smooth in-place swipe on existing photo message
    if edit_in_place:
        setattr(target, "_edited_in_place", True)
    if edit_in_place and target.photo and _is_sendable_photo(photo_url):
        media = InputMediaPhoto(
            media=photo_url if isinstance(photo_url, InputFile) else str(photo_url),
            caption=send_text[:1024],
            has_spoiler=has_spoiler,
        )
        try:
            sent = await target.edit_media(media=media, reply_markup=send_markup)
            _cache_spoiler_file_id_if_needed(photo_url, sent)
            return
        except TelegramBadRequest as exc:
            err = str(exc).lower()
            if "message is not modified" in err:
                return
            logger.warning("edit_media fallback: %s", exc)
            if "custom_emoji" in err or "emoji" in err:
                _PREMIUM_EMOJI_SUPPORTED = False
                try:
                    await target.edit_media(
                        media=InputMediaPhoto(
                            media=photo_url if isinstance(photo_url, InputFile) else str(photo_url),
                            caption=strip_custom_emojis_html(text)[:1024],
                            has_spoiler=has_spoiler,
                        ),
                        reply_markup=strip_button_custom_emojis(reply_markup),
                    )
                    return
                except Exception:
                    pass
        except Exception as exc:
            logger.warning("edit_media failed: %s", exc)

    # Try smooth in-place edit on existing text message when switching to text-only card
    if edit_in_place and not target.photo and not _is_sendable_photo(photo_url):
        try:
            await target.edit_text(send_text, reply_markup=send_markup)
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return

    if _is_sendable_photo(photo_url):
        photo_arg = photo_url if isinstance(photo_url, InputFile) else str(photo_url)
        try:
            sent = await target.answer_photo(
                photo=photo_arg,
                caption=send_text[:1024],
                reply_markup=send_markup,
                has_spoiler=has_spoiler,
                message_effect_id=message_effect_id,
            )
            _cache_spoiler_file_id_if_needed(photo_arg, sent)
            return
        except TelegramBadRequest as exc:
            err = str(exc).lower()
            logger.warning("answer_photo fallback: %s", exc)
            if "custom_emoji" in err or "emoji" in err or "effect" in err:
                if "custom_emoji" in err or "emoji" in err:
                    _PREMIUM_EMOJI_SUPPORTED = False
                try:
                    await target.answer_photo(
                        photo=photo_arg,
                        caption=strip_custom_emojis_html(text)[:1024],
                        reply_markup=strip_button_custom_emojis(reply_markup),
                        has_spoiler=has_spoiler,
                    )
                    return
                except Exception:
                    pass
        except Exception as exc:
            logger.warning("answer_photo failed: %s", exc)

    await rich_answer(
        target,
        text,
        reply_markup=reply_markup,
        message_effect_id=message_effect_id,
    )


async def get_authenticated_session(
    event: Message | CallbackQuery,
    store: SessionStore,
) -> Optional[UserSession]:
    """Return UserSession if authenticated; otherwise prompt user to sign in."""
    user = event.from_user
    if user is None:
        return None
    session = await store.get(user.id)
    if session.is_authenticated:
        return session

    text = (
        "🔒 <b>Sign In Required</b>\n\n"
        "<blockquote>Please register or sign in with your Ethiopian phone number first.</blockquote>"
    )
    if isinstance(event, CallbackQuery):
        if event.message:
            await rich_answer(event.message, text, reply_markup=auth_welcome_keyboard())
        await event.answer("Sign in required", show_alert=False)
    else:
        await rich_answer(event, text, reply_markup=auth_welcome_keyboard())
    return None


async def handle_api_error(
    event: Message | CallbackQuery,
    exc: ApiError,
    store: SessionStore,
    state: Optional[FSMContext] = None,
) -> None:
    """Display friendly API errors and clear session on 401."""
    if exc.is_unauthorized and event.from_user:
        await store.delete(event.from_user.id)
        if state:
            await state.clear()
        msg = "🔐 Your session expired. Tap /start to sign in again."
    elif exc.is_verification_required:
        msg = "🪪 Fayda ID verification is required for this action. Run /verify."
    else:
        msg = f"⚠️ {exc.message}"

    if isinstance(event, CallbackQuery):
        if event.message:
            await event.message.answer(msg)
        await event.answer()
    else:
        await event.answer(msg)


async def ensure_user_ready(
    event: Message | CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> Optional[UserSession]:
    """Ensure session is authenticated and refresh basic user state if needed."""
    session = await get_authenticated_session(event, store)
    if not session:
        return None
    if not session.user_id:
        try:
            await api.get_me(session)
        except ApiError:
            pass
    return session


async def require_fayda_verified(
    event: Message | CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
    action_label: str = "unlock full profiles and chat",
) -> Optional[UserSession]:
    """Gate dating actions behind Fayda verification, inspiring the user to verify first."""
    user = event.from_user
    if user is None:
        return None
    session = await store.get(user.id)
    if session.is_authenticated:
        try:
            await api.get_me(session)
        except ApiError:
            pass
    if session.is_authenticated and session.is_verified:
        return session

    if session.is_authenticated and session.verification_status == "PENDING_REVIEW":
        if isinstance(event, CallbackQuery):
            await event.answer()
        target = event.message if isinstance(event, CallbackQuery) else event
        if target:
            await rich_answer(target, fayda_review_text(session.language))
        return None

    if not session.is_authenticated:
        text = (
            "🪪 <b>Fayda Verification Required</b>\n\n"
            f"To <b>{action_label}</b>, verify your identity with <b>Fayda National ID</b>:\n\n"
            "• <b>Step 1:—</b> Confirm your Ethiopian phone number\n"
            "• <b>Step 2:—</b> Verify your Fayda FAN / ID\n"
            "• <b>Unlocked:—</b> Clear photos, likes, matches &amp; private chat!\n\n"
            "<blockquote>This keeps every member safe and 100% real.</blockquote>"
        )
    else:
        text = (
            "🪪 <b>Complete Fayda ID Verification</b>\n\n"
            f"Your phone is connected, and you're one step away from being able to <b>{action_label}</b>!\n\n"
            "<blockquote>Tap <b>Verify with Fayda ID</b> below to unlock clear photos, liking, and chatting.</blockquote>"
        )

    kb = fayda_gate_keyboard(is_authenticated=session.is_authenticated)
    if isinstance(event, CallbackQuery):
        if event.message:
            await rich_answer(event.message, text, reply_markup=kb)
        await event.answer("Fayda verification required 🪪", show_alert=False)
    else:
        await rich_answer(event, text, reply_markup=kb)
    return None


async def check_or_require_100_percent_profile(
    event: Message | CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
    session: Optional[UserSession] = None,
    action_label: Optional[str] = None,
) -> tuple[Optional[UserSession], bool]:
    """Ensure the user's profile is 100% fulfilled before exploring.

    If not 100% fulfilled, displays a rich progress card explaining what is missing
    with direct buttons to complete each requirement.
    """
    user = event.from_user
    if user is None:
        return None, False

    if session is None:
        session = await store.get(user.id)

    profile: dict[str, Any] = {}
    me_user: dict[str, Any] = {}

    if session.is_authenticated:
        try:
            me_user = await api.get_me(session)
        except ApiError:
            pass
        try:
            profile = await api.get_profile(session) or {}
        except ApiError:
            pass

    completeness = calculate_profile_completeness(profile, me_user, session)
    if completeness.get("is_complete"):
        return session, True

    if not action_label:
        portal = (session.portal or "").upper()
        fayda_g = (session.fayda_gender or "").upper()
        if portal == "MEN" or fayda_g == "MALE":
            action_label = "explore girls"
        elif portal == "WOMEN" or fayda_g == "FEMALE":
            action_label = "explore men"
        else:
            action_label = "explore profiles"

    lang = getattr(session, "language", "en") or "en"
    text = format_profile_incomplete_message(completeness, action_label=action_label, lang=lang)
    kb = profile_incomplete_keyboard(completeness, lang=lang)

    if isinstance(event, CallbackQuery):
        if event.message:
            await rich_answer(event.message, text, reply_markup=kb)
        await event.answer(
            "100% የተሟላ መገለጫ ያስፈልጋል 🚫" if lang == "am" else "100% profile completion required 🚫",
            show_alert=True,
        )
    else:
        await rich_answer(event, text, reply_markup=kb)

    return session, False



# Keywords and markers for callbacks whose messages should NOT be deleted
PRESERVE_CALLBACK_KEYWORDS: frozenset[str] = frozenset(
    {
        "stage",
        "next",
        "code",
        "resend",
        "cancel",
        "ordqty",
    }
)

UNAUTHORIZED_ALERT_KEYWORDS: tuple[str, ...] = (
    "required",
    "unauthorized",
    "admin",
    "denied",
    "forbidden",
    "permission",
    "not allowed",
)


def should_preserve_callback_message(
    callback_data: Optional[str],
    *,
    is_unauthorized: bool = False,
    is_failed: bool = False,
    was_edited_in_place: bool = False,
) -> bool:
    """Return True if message should NOT be auto-deleted.

    Preserves messages that update in-place or shouldn't be removed
    (stage, next, code, resend, cancel, ordqty, and failed/unauthorized actions).
    """
    if is_unauthorized or is_failed or was_edited_in_place:
        return True
    if not callback_data:
        return False
    data_lower = callback_data.lower()
    tokens = set(re.split(r"[:_\-\s]+", data_lower))
    if any(k in tokens or k in data_lower for k in PRESERVE_CALLBACK_KEYWORDS):
        return True
    return False


async def _delete_message_best_effort(
    message_or_bot: Any,
    chat_id: Optional[int | str] = None,
    message_id: Optional[int] = None,
    *,
    bot: Optional[Bot] = None,
) -> bool:
    """Safely delete a Telegram message via deleteMessage, ignoring non-fatal deletion errors.

    Safely ignores non-fatal errors such as messages older than 48 hours, already deleted messages,
    or insufficient bot permissions.
    """
    target_bot: Optional[Bot] = bot
    target_chat_id = chat_id
    target_msg_id = message_id

    if isinstance(message_or_bot, Message) or (
        target_chat_id is None
        and target_msg_id is None
        and hasattr(message_or_bot, "bot")
        and hasattr(message_or_bot, "chat")
        and hasattr(message_or_bot, "message_id")
    ):
        target_bot = message_or_bot.bot
        target_chat_id = message_or_bot.chat.id if message_or_bot.chat else None
        target_msg_id = message_or_bot.message_id
    elif hasattr(message_or_bot, "delete_message"):  # Bot instance
        target_bot = message_or_bot
    elif hasattr(message_or_bot, "message") and isinstance(message_or_bot.message, Message):  # CallbackQuery
        target_bot = getattr(message_or_bot, "bot", None) or message_or_bot.message.bot
        target_chat_id = message_or_bot.message.chat.id if message_or_bot.message.chat else None
        target_msg_id = message_or_bot.message.message_id

    if not target_bot or target_chat_id is None or target_msg_id is None:
        return False

    try:
        await target_bot.delete_message(chat_id=target_chat_id, message_id=target_msg_id)
        return True
    except TelegramBadRequest as exc:
        err = str(exc).lower()
        # Non-fatal errors:
        # - messages older than 48 hours ("message can't be deleted", "message is too old")
        # - already deleted / not found ("message to delete not found")
        # - cannot delete for everyone / invalid id
        if any(
            phrase in err
            for phrase in (
                "message to delete not found",
                "message can't be deleted",
                "message is too old",
                "can't be deleted for everyone",
                "chat not found",
                "message_id_invalid",
            )
        ):
            logger.debug("Non-fatal TelegramBadRequest deleting message %s: %s", target_msg_id, exc)
            return False
        logger.warning("TelegramBadRequest while deleting message %s: %s", target_msg_id, exc)
        return False
    except (TelegramForbiddenError, TelegramAPIError) as exc:
        logger.debug("Non-fatal Telegram error deleting message %s: %s", target_msg_id, exc)
        return False
    except Exception as exc:
        logger.debug("Non-fatal unexpected error in _delete_message_best_effort: %s", exc)
        return False


async def _handle_callback_query(
    handler_or_event: Any,
    event_or_data: Any = None,
    data: Optional[dict[str, Any]] = None,
) -> Any:
    """Dispatches the callback query, sends the next reply, and deletes the previous message best-effort.

    Preserves messages that update in-place or shouldn't be removed (stage, next, code, resend,
    cancel, ordqty, and failed/unauthorized actions), and safely ignores non-fatal Telegram deletion errors
    (such as messages older than 48 hours).
    """
    if callable(handler_or_event) and isinstance(event_or_data, CallbackQuery):
        handler = handler_or_event
        event: CallbackQuery = event_or_data
        call_data: dict[str, Any] = data or {}
    elif isinstance(handler_or_event, CallbackQuery):
        event = handler_or_event
        handler = event_or_data if callable(event_or_data) else None
        call_data = data or {}
    else:
        if callable(handler_or_event):
            return await handler_or_event(event_or_data, data or {})
        return None

    cb_data = event.data or ""
    message = event.message if isinstance(event.message, Message) else None

    was_edited_in_place = False
    action_unauthorized = False
    action_failed = False

    orig_answer = event.answer
    orig_edit_text = message.edit_text if message else None
    orig_edit_media = message.edit_media if message else None
    orig_edit_caption = message.edit_caption if message else None
    orig_edit_reply_markup = message.edit_reply_markup if message else None

    async def wrapped_answer(*args: Any, **kwargs: Any) -> Any:
        nonlocal action_unauthorized
        text = str(args[0]) if args else str(kwargs.get("text") or "")
        show_alert = bool(kwargs.get("show_alert", False))
        text_lower = text.lower()
        if any(w in text_lower for w in UNAUTHORIZED_ALERT_KEYWORDS) or (
            show_alert and any(w in text_lower for w in ("login", "admin", "verify", "error", "fail", "denied"))
        ):
            action_unauthorized = True
        try:
            return await orig_answer(*args, **kwargs)
        except TelegramBadRequest as exc:
            err_msg = str(exc).lower()
            if "query is too old" in err_msg or "query id is invalid" in err_msg:
                logger.debug("Ignoring expired callback query answer: %s", exc)
                return False
            raise

    async def wrapped_edit_text(*args: Any, **kwargs: Any) -> Any:
        nonlocal was_edited_in_place
        was_edited_in_place = True
        if message:
            setattr(message, "_edited_in_place", True)
        assert orig_edit_text is not None
        return await orig_edit_text(*args, **kwargs)

    async def wrapped_edit_media(*args: Any, **kwargs: Any) -> Any:
        nonlocal was_edited_in_place
        was_edited_in_place = True
        if message:
            setattr(message, "_edited_in_place", True)
        assert orig_edit_media is not None
        return await orig_edit_media(*args, **kwargs)

    async def wrapped_edit_caption(*args: Any, **kwargs: Any) -> Any:
        nonlocal was_edited_in_place
        was_edited_in_place = True
        if message:
            setattr(message, "_edited_in_place", True)
        assert orig_edit_caption is not None
        return await orig_edit_caption(*args, **kwargs)

    async def wrapped_edit_reply_markup(*args: Any, **kwargs: Any) -> Any:
        nonlocal was_edited_in_place
        was_edited_in_place = True
        if message:
            setattr(message, "_edited_in_place", True)
        assert orig_edit_reply_markup is not None
        return await orig_edit_reply_markup(*args, **kwargs)

    try:
        object.__setattr__(event, "answer", wrapped_answer)
    except Exception:
        pass

    if message:
        for attr, fn in (
            ("edit_text", wrapped_edit_text),
            ("edit_media", wrapped_edit_media),
            ("edit_caption", wrapped_edit_caption),
            ("edit_reply_markup", wrapped_edit_reply_markup),
        ):
            try:
                object.__setattr__(message, attr, fn)
            except Exception:
                pass

    try:
        if handler:
            result = await handler(event, call_data)
        else:
            result = None

        if result is False:
            action_failed = True
        if call_data.get("unauthorized") or call_data.get("action_failed"):
            action_unauthorized = True
        if getattr(event, "_unauthorized", False):
            action_unauthorized = True
        if getattr(event, "_failed", False):
            action_failed = True
        if message and getattr(message, "_edited_in_place", False):
            was_edited_in_place = True

        return result
    except Exception:
        action_failed = True
        raise
    finally:
        try:
            object.__setattr__(event, "answer", orig_answer)
        except Exception:
            pass
        if message:
            for attr, orig_fn in (
                ("edit_text", orig_edit_text),
                ("edit_media", orig_edit_media),
                ("edit_caption", orig_edit_caption),
                ("edit_reply_markup", orig_edit_reply_markup),
            ):
                if orig_fn is not None:
                    try:
                        object.__setattr__(message, attr, orig_fn)
                    except Exception:
                        pass

        preserve = should_preserve_callback_message(
            cb_data,
            is_unauthorized=action_unauthorized,
            is_failed=action_failed,
            was_edited_in_place=was_edited_in_place,
        )

        target_bot = call_data.get("bot") or getattr(event, "bot", None) or (message.bot if message else None)
        if not preserve and message:
            _schedule_background(_delete_message_best_effort(message, bot=target_bot))


class AutoDeleteMenuMiddleware(BaseMiddleware):
    """Aiogram middleware to auto-delete previous menu messages after dispatching callback query."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        return await _handle_callback_query(handler, event, data)


async def send_bot_message_safe(
    bot: Any,
    chat_id: int | str,
    text: str,
    *,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
) -> Optional[Message]:
    """Send a rich Telegram message to another user, degrading custom emojis if rejected."""
    global _PREMIUM_EMOJI_SUPPORTED
    if bot is None or not hasattr(bot, "send_message"):
        return None
    send_text = (
        upgrade_to_premium_emojis(text)
        if _PREMIUM_EMOJI_SUPPORTED
        else strip_custom_emojis_html(text)
    )
    send_markup = (
        reply_markup
        if (_PREMIUM_EMOJI_SUPPORTED or not isinstance(reply_markup, InlineKeyboardMarkup))
        else strip_button_custom_emojis(reply_markup)
    )
    try:
        return await bot.send_message(chat_id=chat_id, text=send_text, reply_markup=send_markup)
    except TelegramBadRequest as exc:
        err = str(exc).lower()
        if "custom_emoji" in err or "emoji" in err or "style" in err:
            if "custom_emoji" in err or "emoji" in err:
                _PREMIUM_EMOJI_SUPPORTED = False
            return await bot.send_message(
                chat_id=chat_id,
                text=strip_custom_emojis_html(text),
                reply_markup=strip_button_custom_emojis(reply_markup),
            )
        raise


async def send_bot_photo_or_message(
    bot: Any,
    chat_id: int | str,
    text: str,
    *,
    photo: Any = None,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
) -> Optional[Message]:
    """Send a photo with caption when a valid photo exists, falling back to text message."""
    global _PREMIUM_EMOJI_SUPPORTED
    if bot is None:
        return None
    if _is_sendable_photo(photo) and hasattr(bot, "send_photo"):
        photo_arg = photo if isinstance(photo, InputFile) else str(photo)
        send_text = (text if _PREMIUM_EMOJI_SUPPORTED else strip_custom_emojis_html(text))[:1024]
        send_markup = (
            reply_markup
            if (_PREMIUM_EMOJI_SUPPORTED or not isinstance(reply_markup, InlineKeyboardMarkup))
            else strip_button_custom_emojis(reply_markup)
        )
        try:
            return await bot.send_photo(
                chat_id=chat_id,
                photo=photo_arg,
                caption=send_text,
                reply_markup=send_markup,
            )
        except TelegramBadRequest as exc:
            err = str(exc).lower()
            if "custom_emoji" in err or "emoji" in err or "style" in err:
                if "custom_emoji" in err or "emoji" in err:
                    _PREMIUM_EMOJI_SUPPORTED = False
                try:
                    return await bot.send_photo(
                        chat_id=chat_id,
                        photo=photo_arg,
                        caption=strip_custom_emojis_html(text)[:1024],
                        reply_markup=strip_button_custom_emojis(reply_markup),
                    )
                except Exception as inner_exc:
                    logger.debug("send_photo fallback to send_message (%s): %s", chat_id, inner_exc)
            else:
                logger.debug("send_photo failed (%s), falling back to text: %s", chat_id, exc)
        except Exception as exc:
            logger.debug("send_photo error (%s), falling back to text: %s", chat_id, exc)

    return await send_bot_message_safe(bot, chat_id, text, reply_markup=reply_markup)


async def grant_reciprocal_photo_permission(
    actor_session: UserSession,
    target_user_id: str,
    target_tg_id: Optional[int],
    store: SessionStore,
) -> None:
    """Implicitly permit target user to view actor_session's photo when actor sends a request."""
    changed = False
    if target_tg_id and target_tg_id != actor_session.telegram_id:
        if target_tg_id not in actor_session.photo_allowed_tg_ids:
            actor_session.photo_allowed_tg_ids.append(target_tg_id)
            changed = True
        target_sess = await store.get(target_tg_id)
        if target_sess.user_id and target_sess.user_id not in actor_session.photo_allowed_user_ids:
            actor_session.photo_allowed_user_ids.append(target_sess.user_id)
            changed = True
    clean_uid = str(target_user_id or "").strip()
    if clean_uid and clean_uid != actor_session.user_id:
        if clean_uid not in actor_session.photo_allowed_user_ids:
            actor_session.photo_allowed_user_ids.append(clean_uid)
            changed = True
    if changed:
        await store.save(actor_session)


async def resolve_target_telegram_id(
    target_user_id: str,
    store: SessionStore,
    *extra_dicts: Optional[dict[str, Any]],
    telegram_id_keys: tuple[str, ...] = (
        "receiverTelegramId",
        "targetTelegramId",
        "senderTelegramId",
        "ownerTelegramId",
        "telegramId",
        "telegram_id",
    ),
) -> Optional[int]:
    """Resolve a target user's numeric Telegram ID from payloads, SessionStore, or usr-tg-* ID."""
    for d in extra_dicts:
        if not isinstance(d, dict):
            continue
        for key in telegram_id_keys:
            raw = d.get(key)
            if raw is not None and str(raw).strip().isdigit():
                return int(str(raw).strip())

    clean_uid = str(target_user_id or "").strip()
    if clean_uid:
        for sess in await store.list_all():
            if (sess.user_id and sess.user_id == clean_uid) or (f"usr-tg-{sess.telegram_id}" == clean_uid):
                return int(sess.telegram_id)

        if clean_uid.startswith("usr-tg-") and clean_uid[7:].isdigit():
            return int(clean_uid[7:])
        if clean_uid.isdigit():
            return int(clean_uid)
    return None


async def notify_interest_recipient(
    bot: Any,
    store: SessionStore,
    sender_session: UserSession,
    target_user_id: str,
    *,
    request_id: str = "",
    reference: str = "",
    req_obj: Optional[dict[str, Any]] = None,
    cached_profile: Optional[dict[str, Any]] = None,
    sender_display_name: str = "",
) -> bool:
    """Deliver a real-time Telegram interest notification with Accept/Decline/View buttons."""
    if bot is None:
        return False

    target_tg_id = await resolve_target_telegram_id(
        target_user_id,
        store,
        req_obj,
        cached_profile,
        telegram_id_keys=("receiverTelegramId", "targetTelegramId", "telegramId", "telegram_id"),
    )
    if not target_tg_id or target_tg_id == sender_session.telegram_id:
        return False

    recipient_sess = await store.get(target_tg_id)
    recipient_lang = recipient_sess.language or "en"

    await grant_reciprocal_photo_permission(sender_session, target_user_id, target_tg_id, store)

    draft = sender_session.profile_draft or {}
    raw_name = str(
        draft.get("name")
        or (req_obj or {}).get("senderName")
        or sender_display_name
        or "A verified member"
    )
    sender_name = escape(raw_name)
    age = draft.get("age")
    city = escape(str(draft.get("location") or draft.get("city") or "Ethiopia"))
    bio = str(draft.get("bio") or "").strip()
    age_str = f", {age}" if age else ""
    bio_line = f"\n<i>\"{escape(bio[:140])}{'…' if len(bio) > 140 else ''}\"</i>\n" if bio else "\n"

    req_id = request_id or f"cr-local-{sender_session.telegram_id}-{target_tg_id}"
    ref = reference or f"CR-{str(sender_session.telegram_id)[-4:]}"
    sender_id = sender_session.user_id or f"usr-tg-{sender_session.telegram_id}"

    if recipient_lang == "am":
        text = (
            f"{pe('💖')} <b>አንድ አባል ለእርስዎ ፍላጎት አሳይቷል!</b>\n\n"
            f"<b>{sender_name}</b>{age_str} • 📍 {city}\n"
            f"{bio_line}"
            f"• <b>መለያ ቁጥር:</b> <code>{escape(ref)}</code>\n\n"
            "<blockquote>የተረጋገጠ አባል ከእርስዎ ጋር መገናኘት ይፈልጋል። መገለጫቸውን ይመልከቱ ወይም ለመቀጠል ይቀበሉ።</blockquote>"
        )
    else:
        text = (
            f"{pe('💖')} <b>Someone is Interested in You!</b>\n\n"
            f"<b>{sender_name}</b>{age_str} • 📍 {city}\n"
            f"{bio_line}"
            f"• <b>Reference:</b> <code>{escape(ref)}</code>\n\n"
            "<blockquote>A verified member would like to connect with you. Review their profile or accept to proceed.</blockquote>"
        )

    kb = connection_request_recipient_keyboard(
        req_id,
        sender_id,
        sender_tg_id=sender_session.telegram_id,
        lang=recipient_lang,
    )
    sender_photo = sender_session.photo_file_id or sender_session.photo_url or ""
    try:
        await send_bot_photo_or_message(
            bot,
            target_tg_id,
            text,
            photo=sender_photo,
            reply_markup=kb,
        )
        return True
    except Exception as exc:
        logger.debug("Interest recipient Telegram notify skipped (%s): %s", target_tg_id, exc)
        return False


async def notify_photo_permission_request(
    bot: Any,
    store: SessionStore,
    requester_session: UserSession,
    owner_id: str,
    *,
    perm_id: str = "",
    perm_obj: Optional[dict[str, Any]] = None,
    cached_profile: Optional[dict[str, Any]] = None,
    requester_display_name: str = "",
    use_flow_keyboard: bool = True,
) -> bool:
    """Deliver a private-photo permission request (with the requester's photo only if it is public)."""
    owner_tg_id = await resolve_target_telegram_id(
        owner_id,
        store,
        perm_obj,
        cached_profile,
        telegram_id_keys=("ownerTelegramId", "telegramId", "telegram_id"),
    )
    if not owner_tg_id or owner_tg_id == requester_session.telegram_id:
        return False

    # Asking to see someone's private photo does not share your own private photo.

    if bot is None:
        return False

    owner_sess = await store.get(owner_tg_id)
    owner_lang = owner_sess.language or "en"
    draft = requester_session.profile_draft or {}
    req_name = str(draft.get("name") or requester_display_name or "A member")
    req_age = draft.get("age")
    req_loc = str(draft.get("location") or draft.get("city") or "")
    who = escape(f"{req_name}{f', {req_age}' if req_age else ''}{f' ({req_loc})' if req_loc else ''}")

    if owner_lang == "am":
        owner_msg = (
            f"🔒 <b>የፎቶ ፈቃድ ጥያቄ</b>\n\n"
            f"<b>{who}</b> የእርስዎን ግላዊ ፎቶ ለማየት ፈቃድ ጠይቋል።"
        )
    else:
        owner_msg = (
            f"🔒 <b>Photo Permission Request</b>\n\n"
            f"<b>{who}</b> wants permission to view your private photo."
        )

    effective_perm_id = perm_id or f"pp-{requester_session.telegram_id}-{owner_id}"
    kb = (
        flow_photo_permission_respond_keyboard(
            effective_perm_id,
            requester_tg_id=requester_session.telegram_id,
            lang=owner_lang,
        )
        if use_flow_keyboard
        else photo_permission_respond_keyboard(effective_perm_id)
    )
    # Only show the requester's photo if it's public; a private one stays private.
    requester_photo = ""
    if (requester_session.photo_visibility or "PUBLIC").upper() == "PUBLIC":
        requester_photo = requester_session.photo_file_id or requester_session.photo_url or ""
    try:
        await send_bot_photo_or_message(
            bot,
            owner_tg_id,
            owner_msg,
            photo=requester_photo,
            reply_markup=kb,
        )
        return True
    except Exception as exc:
        logger.debug("Owner photo permission Telegram notify skipped (%s): %s", owner_tg_id, exc)
        return False


async def notify_interest_accepted(
    bot: Any,
    store: SessionStore,
    accepter_session: UserSession,
    sender_user_id: str,
    *,
    request_id: str,
    reference: str = "",
    req_obj: Optional[dict[str, Any]] = None,
    sender_tg_id: int = 0,
    accepter_display_name: str = "",
    api: Any = None,
) -> bool:
    """Notify the original sender on Telegram when their interest is accepted."""
    if bot is None:
        return False

    resolved_tg_id = sender_tg_id or await resolve_target_telegram_id(
        sender_user_id,
        store,
        req_obj,
        telegram_id_keys=("senderTelegramId", "telegramId", "telegram_id"),
    )
    if not resolved_tg_id or resolved_tg_id == accepter_session.telegram_id:
        return False

    sender_sess = await store.get(resolved_tg_id)
    sender_lang = sender_sess.language or "en"
    draft = accepter_session.profile_draft or {}
    accepter_name = escape(
        str(
            draft.get("name")
            or (req_obj or {}).get("targetName")
            or accepter_display_name
            or "A verified member"
        )
    )
    ref = reference or (req_obj or {}).get("reference") or f"CR-{request_id.split('-')[-1].upper()}"

    if sender_lang == "am":
        text = (
            f"{pe('🎉')} <b>ፍላጎትዎ ተቀባይነት አግኝቷል!</b>\n\n"
            f"<b>{accepter_name}</b> የእርስዎን የግንኙነት ጥያቄ ተቀብለዋል።\n"
            f"• <b>መለያ ቁጥር:</b> <code>{escape(str(ref))}</code>\n\n"
            "<blockquote>የመገናኛ መረጃን (Telegram እና ስልክ) ለመክፈት ከታች ወደ ክፍያ ይቀጥሉ።</blockquote>"
        )
    else:
        text = (
            f"{pe('🎉')} <b>Your Interest Was Accepted!</b>\n\n"
            f"<b>{accepter_name}</b> accepted your connection request.\n"
            f"• <b>Reference:</b> <code>{escape(str(ref))}</code>\n\n"
            "<blockquote>Continue to payment below to unlock mutual contact details.</blockquote>"
        )

    # Fresh credit count, so a free credit is offered when they have one.
    if api is not None and sender_sess.access_token:
        try:
            await api.get_me(sender_sess)
        except Exception as exc:
            logger.debug("Credit refresh skipped: %s", exc)
    kb = connection_payment_keyboard(request_id, lang=sender_lang, credits=sender_sess.connection_credits)
    try:
        await send_bot_message_safe(bot, resolved_tg_id, text, reply_markup=kb)
        return True
    except Exception as exc:
        logger.debug("Interest accepted Telegram notify skipped (%s): %s", resolved_tg_id, exc)
        return False

