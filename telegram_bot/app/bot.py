"""Main entrypoint for the Sovereign Date Telegram Bot."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from .api_client import BackendApiClient
from .config import Settings, get_settings
from .handlers import register_routers
from .handlers.helpers import _delete_message_best_effort, _handle_callback_query
from .storage import SessionStore
from .telegraph import TelegraphService
from .ws_listener import WebSocketManager


async def register_bot_commands(bot: Bot) -> None:
    """Register slash commands shown in the Telegram client command menu."""
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Choose Portal (Men / Women / Admin)"),
            BotCommand(command="portal", description="Switch Portal"),
            BotCommand(command="menu", description="Open active portal hub"),
            BotCommand(command="discover", description="Swipe profiles"),
            BotCommand(command="posts", description="Community posts & date ideas"),
            BotCommand(command="matches", description="View your mutual matches"),
            BotCommand(command="chats", description="Open private conversations"),
            BotCommand(command="profile", description="View & edit your profile"),
            BotCommand(command="verify", description="Fayda National ID verification"),
            BotCommand(command="myid", description="Show your Telegram ID"),
            BotCommand(command="notifications", description="View alerts"),
            BotCommand(command="settings", description="Account, blocks & logout"),
            BotCommand(command="cancel", description="Cancel current form or chat"),
            BotCommand(command="help", description="List all commands"),
        ]
    )


def create_dispatcher(
    settings: Settings,
    store: SessionStore,
    api: BackendApiClient,
    ws_manager: WebSocketManager,
    telegraph: TelegraphService | None = None,
) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp["settings"] = settings
    dp["store"] = store
    dp["api"] = api
    dp["ws_manager"] = ws_manager
    dp["telegraph"] = telegraph or TelegraphService()
    dp.callback_query.middleware(_handle_callback_query)
    register_routers(dp)
    return dp


async def main() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if not settings.bot_token or settings.bot_token == "replace_with_your_telegram_bot_token":
        raise RuntimeError(
            "BOT_TOKEN is not configured. Copy telegram_bot/.env.example to telegram_bot/.env and set BOT_TOKEN."
        )

    store = SessionStore(settings.session_db_path)
    await store.init()

    api = BackendApiClient(settings.api_base_url, store)
    ws_manager = WebSocketManager(
        ws_base_url=settings.ws_base_url,
        store=store,
        enabled=settings.ws_enabled,
    )
    telegraph = TelegraphService()

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    ws_manager.attach_bot(bot)

    dp = create_dispatcher(settings, store, api, ws_manager, telegraph)
    await register_bot_commands(bot)
    await ws_manager.restore_all()

    logging.getLogger(__name__).info("Sovereign Date Telegram Bot starting polling...")
    try:
        await dp.start_polling(bot)
    finally:
        await ws_manager.close_all()
        await api.close()
        await store.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
