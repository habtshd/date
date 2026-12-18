"""Fayda-verified users must not be able to change their locked name, age or gender."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from app.handlers.flow import cb_back, cb_prof_gender, msg_prof_age, msg_prof_name
from app.states import OnboardingStates
from app.storage import SessionStore


def _msg(text: str = "") -> MagicMock:
    m = MagicMock()
    m.from_user = SimpleNamespace(id=7, username="t", first_name="Tg")
    m.chat = SimpleNamespace(id=7)
    m.text = text
    m.answer = AsyncMock(return_value=m)
    m.delete = AsyncMock()
    m.bot = MagicMock()
    return m


def _cb(data: str) -> MagicMock:
    c = MagicMock()
    c.from_user = SimpleNamespace(id=7, username="t", first_name="Tg")
    c.data = data
    c.message = _msg()
    c.answer = AsyncMock()
    return c


@pytest.mark.asyncio
async def test_locked_fields_cannot_be_overwritten() -> None:
    store = SessionStore(":memory:")
    await store.init()
    session = await store.get(7)
    session.verification_status = "VERIFIED"
    session.profile_draft = {"name": "Legal Fayda Name", "age": 30, "gender": "Male", "fayda_locked": True}
    await store.save(session)
    assert (await store.get(7)).is_verified

    state = FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=7, user_id=7))

    await msg_prof_name(_msg("New Name"), state, store)
    await msg_prof_age(_msg("19"), state, store)
    await cb_prof_gender(_cb("flow:prof:gender:Female"), state, store)
    draft = (await store.get(7)).profile_draft
    assert (draft["name"], draft["age"], draft["gender"]) == ("Legal Fayda Name", 30, "Male")

    # Previous into a locked question skips ahead to the first editable one (religion).
    await cb_back(_cb("flow:back:gender"), state, store)
    assert await state.get_state() == OnboardingStates.waiting_for_religion.state
