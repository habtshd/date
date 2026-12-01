"""Router assembly for the Agar dating bot."""

from aiogram import Dispatcher

from .flow import router as flow_router


def register_routers(dp: Dispatcher) -> None:
    """Register only the exact flowchart router."""
    dp.include_router(flow_router)
