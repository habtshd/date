"""Main entrypoint for the Agar Telegram Bot."""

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
from .constants import BOT_COMMANDS
from .handlers import register_routers
from .storage import SessionStore


async def register_bot_commands(bot: Bot) -> None:
    """Register the exact 5 slash commands (/start, /explore, /verify, /terms, /help)."""
    await bot.set_my_commands(
        [BotCommand(command=cmd, description=desc) for cmd, desc in BOT_COMMANDS]
    )


def create_dispatcher(
    settings: Settings,
    store: SessionStore,
    api: BackendApiClient,
) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp["settings"] = settings
    dp["store"] = store
    dp["api"] = api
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
            "BOT_TOKEN is not configured. Set BOT_TOKEN in telegram_bot/.env."
        )

    store = SessionStore(settings.session_db_path)
    await store.init()
    api = BackendApiClient(settings.api_base_url, store)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    dp = create_dispatcher(settings, store, api)
    await register_bot_commands(bot)

    logging.getLogger(__name__).info("Agar Telegram Bot starting polling...")
    try:
        await dp.start_polling(bot)
    finally:
        await api.close()
        await store.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
