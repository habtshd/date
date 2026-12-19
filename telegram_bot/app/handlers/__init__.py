"""Router assembly for all Telegram bot modules."""

from aiogram import Dispatcher

from .admin import router as admin_router
from .auth import router as auth_router
from .common import router as common_router
from .connections import router as connections_router
from .discovery import router as discovery_router
from .flow import router as flow_router
from .games import router as games_router
from .matches import router as matches_router
from .notifications import router as notifications_router
from .onboarding import router as onboarding_router
from .posts import router as posts_router
from .safety import router as safety_router
from .settings import router as settings_router
from .verification import router as verification_router
from .helpers import (
    AutoDeleteMenuMiddleware,
    PRESERVE_CALLBACK_KEYWORDS,
    _delete_message_best_effort,
    _handle_callback_query,
    should_preserve_callback_message,
)


def register_routers(dp: Dispatcher) -> None:
    """Register all feature routers in priority order."""
    # Connections first: its payment-reference state must win over generic text handlers.
    dp.include_router(connections_router)
    dp.include_router(flow_router)
    dp.include_router(common_router)
    dp.include_router(admin_router)
    dp.include_router(auth_router)
    dp.include_router(onboarding_router)
    dp.include_router(verification_router)
    dp.include_router(discovery_router)
    dp.include_router(games_router)
    dp.include_router(matches_router)
    dp.include_router(posts_router)
    dp.include_router(safety_router)
    dp.include_router(notifications_router)
    dp.include_router(settings_router)
