"""Main entrypoint for the Agar Telegram Bot."""

from __future__ import annotations

import asyncio
import logging
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramNetworkError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from .api_client import BackendApiClient
from .config import Settings, get_settings
from .constants import BOT_COMMANDS
from .handlers import register_routers
from .handlers.flow import sync_all_sessions_to_backend
from .handlers.flow import stale_button_middleware, step_sync_middleware
from .handlers.helpers import _delete_message_best_effort, _handle_callback_query
from .storage import SessionStore
from .telegraph import TelegraphService
from .ws_listener import WebSocketManager


async def register_bot_commands(bot: Bot) -> None:
    """Register the exact 5 slash commands (/start, /explore, /verify, /terms, /help)."""
    await bot.set_my_commands(
        [BotCommand(command=cmd, description=desc) for cmd, desc in BOT_COMMANDS]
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
    from .handlers.flow import configure_explore_services

    configure_explore_services(
        api=api,
        store=store,
        telegraph=dp["telegraph"],
        game_url=settings.game_webapp_url.strip(),
    )
    dp.callback_query.middleware(_handle_callback_query)
    dp.callback_query.middleware(stale_button_middleware)
    dp.callback_query.middleware(step_sync_middleware)
    dp.message.middleware(step_sync_middleware)
    register_routers(dp)
    return dp


def _ensure_local_backend(api_base_url: str) -> Optional[subprocess.Popen[Any]]:
    """Auto-start backend/standalone-server.js if targeting a local port that isn't listening."""
    parsed = urlparse(api_base_url)
    host = (parsed.hostname or "").lower()
    if host not in {"127.0.0.1", "localhost"}:
        return None
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    def _port_open() -> bool:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                return True
        except OSError:
            return False

    if _port_open():
        return None

    repo_root = Path(__file__).resolve().parents[2]
    server_js = repo_root / "backend" / "standalone-server.js"
    node_bin = shutil.which("node")
    if not server_js.exists() or not node_bin:
        return None

    log = logging.getLogger(__name__)
    try:
        proc = subprocess.Popen(
            [node_bin, str(server_js)],
            cwd=str(repo_root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if _port_open():
                log.info("Auto-started local backend server at %s:%s (pid=%s)", host, port, proc.pid)
                return proc
            if proc.poll() is not None:
                return None
            time.sleep(0.1)
        log.info("Started local backend process (pid=%s)", proc.pid)
        return proc
    except Exception as exc:
        log.warning("Could not auto-start local backend: %s", exc)
        return None


def _build_telegram_session() -> AiohttpSession:
    """Create AiohttpSession tuned for Windows (IPv4 + short DNS TTL + clean closed sockets)."""
    tg_session = AiohttpSession()
    tg_session._connector_init.update(
        {
            "family": socket.AF_INET,
            "ttl_dns_cache": 60,
            "enable_cleanup_closed": True,
        }
    )
    return tg_session


async def _run_polling_resilient(
    dp: Dispatcher,
    bot: Bot,
    *,
    retry_delay: float = 2.0,
) -> None:
    """Register commands and run polling, automatically recovering from TelegramNetworkError."""
    log = logging.getLogger(__name__)
    backoff = retry_delay
    commands_registered = False
    while True:
        try:
            if not commands_registered:
                await register_bot_commands(bot)
                commands_registered = True
            await dp.start_polling(bot)
            return
        except asyncio.CancelledError:
            raise
        except TelegramNetworkError as exc:
            log.warning("Telegram network unreachable (%s); reconnecting in %.0fs...", exc, backoff)
            try:
                await bot.session.close()
            except Exception:
                pass
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 15.0)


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

    backend_proc = _ensure_local_backend(settings.api_base_url)

    store = SessionStore(settings.session_db_path)
    await store.init()

    api = BackendApiClient(settings.api_base_url, store)
    api.reset_circuit()
    await sync_all_sessions_to_backend(store, api)
    api.reset_circuit()
    ws_manager = WebSocketManager(
        ws_base_url=settings.ws_base_url,
        store=store,
        enabled=settings.ws_enabled,
    )
    telegraph = TelegraphService()

    bot = Bot(
        token=settings.bot_token,
        session=_build_telegram_session(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    ws_manager.attach_bot(bot)

    dp = create_dispatcher(settings, store, api, ws_manager, telegraph)
    await ws_manager.restore_all()

    logging.getLogger(__name__).info("Agar Telegram Bot starting polling...")
    try:
        await _run_polling_resilient(dp, bot)
    finally:
        await ws_manager.close_all()
        await api.close()
        await store.close()
        await bot.session.close()
        if backend_proc is not None and backend_proc.poll() is None:
            backend_proc.terminate()


if __name__ == "__main__":
    asyncio.run(main())
