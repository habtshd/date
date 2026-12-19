"""Background WebSocket listener pushing real-time backend chat & match events to Telegram."""

from __future__ import annotations

import asyncio
import json
import logging
from html import escape

from aiogram import Bot
import websockets

from .keyboards import match_celebration_keyboard
from .storage import SessionStore, UserSession

logger = logging.getLogger(__name__)


class WebSocketManager:
    """Maintains optional per-user WebSocket listeners for live chat delivery."""

    def __init__(
        self,
        ws_base_url: str,
        store: SessionStore,
        enabled: bool = True,
    ) -> None:
        self.ws_base_url = ws_base_url.rstrip("/")
        self.store = store
        self.enabled = enabled
        self._bot: Bot | None = None
        self._tasks: dict[int, asyncio.Task[None]] = {}

    def attach_bot(self, bot: Bot) -> None:
        self._bot = bot

    async def restore_all(self) -> None:
        if not self.enabled:
            return
        sessions = await self.store.list_authenticated()
        for session in sessions:
            await self.ensure_connected(session)

    async def ensure_connected(self, session: UserSession) -> None:
        if not self.enabled or not self._bot or not session.access_token:
            return
        existing = self._tasks.get(session.telegram_id)
        if existing and not existing.done():
            return
        self._tasks[session.telegram_id] = asyncio.create_task(
            self._listen_loop(session.telegram_id),
            name=f"ws-{session.telegram_id}",
        )

    async def disconnect(self, telegram_id: int) -> None:
        task = self._tasks.pop(telegram_id, None)
        if task and not task.done():
            task.cancel()

    async def close_all(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        self._tasks.clear()

    # Give up after this many failed connects in a row, so a backend without a
    # socket doesn't get hammered forever.
    MAX_FAILED_CONNECTS = 5

    async def _listen_loop(self, telegram_id: int) -> None:
        backoff = 3
        failures = 0
        while True:
            session = await self.store.get(telegram_id)
            if not session.is_authenticated or self._bot is None:
                return
            ws_url = f"{self.ws_base_url}?token={session.access_token}"
            try:
                async with websockets.connect(ws_url, ping_interval=25, ping_timeout=10) as ws:
                    backoff = 3
                    failures = 0
                    async for raw in ws:
                        await self._handle_event(telegram_id, raw)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                failures += 1
                if failures >= self.MAX_FAILED_CONNECTS:
                    logger.info("WS listener for %s stopped after %s failed connects", telegram_id, failures)
                    return
                logger.debug("WS listener for %s reconnecting after error: %s", telegram_id, exc)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60)

    async def _handle_event(self, telegram_id: int, raw: str | bytes) -> None:
        if self._bot is None:
            return
        try:
            event = json.loads(raw)
        except Exception:
            return
        ev_type = str(event.get("type") or "").upper()
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else event

        if ev_type == "NEW_MESSAGE":
            sender_id = str(payload.get("senderId") or "")
            session = await self.store.get(telegram_id)
            if sender_id == session.user_id:
                return
            content = escape(str(payload.get("content") or payload.get("text") or ""))
            sender_name = escape(str(payload.get("senderName") or "Your match"))
            if content:
                await self._bot.send_message(
                    chat_id=telegram_id,
                    text=f"💬 <b>{sender_name}:</b>\n{content}",
                )
        elif ev_type == "NEW_MATCH":
            conv_id = str(payload.get("conversationId") or "")
            name = escape(str(payload.get("matchedUserName") or "Someone"))
            await self._bot.send_message(
                chat_id=telegram_id,
                text=f"💖 <b>New Match with {name}!</b>",
                reply_markup=match_celebration_keyboard(conv_id) if conv_id else None,
            )
