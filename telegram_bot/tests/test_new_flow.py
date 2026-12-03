"""Tests for the brand-new demonstration flow built on the existing Agar template."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from app.api_client import BackendApiClient
from app.bot import create_dispatcher, register_bot_commands
from app.config import Settings
from app.constants import (
    BOT_COMMANDS,
    MIN_AGE,
    PREF_AGE_OPTIONS,
    PREF_GOAL_OPTIONS,
    PREF_LOCATION_OPTIONS,
    PREF_PHYSICAL_OPTIONS,
    PREF_RELIGION_OPTIONS,
    PREF_SENSITIVE_OPTIONS,
    PREF_WORK_MONEY_OPTIONS,
    STATE_PROFILE_COMPLETE,
    STATE_VERIFIED,
    TOP_LIMIT,
)
from app.formatters import (
    format_flow_congrats,
    format_flow_main_menu,
    format_flow_profile_card,
    format_flow_terms,
    pe,
)
from app.handlers.flow import (
    cb_pref_done,
    cb_select_language,
    cb_terms_agree,
    cb_terms_disagree,
    cmd_start,
    handle_verification_photo,
    msg_bio,
    msg_prof_age,
)
from app.keyboards import (
    flow_main_menu_keyboard,
    flow_pref_religion_keyboard,
    flow_pref_sensitive_keyboard,
    flow_terms_keyboard,
    ibtn,
)
from app.matching import find_top_matches, sanitize_profile_for_viewer
from app.states import OnboardingStates, VerificationStates
from app.storage import SessionStore
from app.ws_listener import WebSocketManager


def test_five_commands_only_and_constants() -> None:
    cmds = [c for c, _ in BOT_COMMANDS]
    assert cmds == ["start", "explore", "verify", "terms", "help"]
    assert MIN_AGE == 18
    assert TOP_LIMIT == 5
    assert PREF_AGE_OPTIONS == ("Above my age", "Under my age", "Any")
    assert set(PREF_PHYSICAL_OPTIONS) == {
        "Taller than me", "Shorter than me", "Dark", "Light",
        "Intermediate", "White", "Fat", "Skinny",
    }
    assert set(PREF_WORK_MONEY_OPTIONS) == {
        "Has work", "No work", "Student", "Above my salary", "Below my salary",
    }
    assert "All Ethiopia" in PREF_LOCATION_OPTIONS
    assert "Not Ethiopia" in PREF_LOCATION_OPTIONS
    assert len(PREF_LOCATION_OPTIONS) == 11
    assert set(PREF_GOAL_OPTIONS) == {"Long term", "Friends", "Marriage", "Partner", "Available for all"}
    assert set(PREF_RELIGION_OPTIONS) == {"Orthodox", "Protestant", "Muslim", "Catholic", "None", "Other"}
    assert PREF_SENSITIVE_OPTIONS == ("Virgin", "Not virgin")


@pytest.mark.asyncio
async def test_bot_commands_registration_and_template_wiring() -> None:
    bot = MagicMock()
    bot.set_my_commands = AsyncMock()
    await register_bot_commands(bot)
    bot.set_my_commands.assert_awaited_once()
    registered = [c.command for c in bot.set_my_commands.call_args[0][0]]
    assert registered == ["start", "explore", "verify", "terms", "help"]

    store = SessionStore(":memory:")
    await store.init()
    api = BackendApiClient("http://localhost:3001/api/v1", store)
    ws = WebSocketManager("ws://localhost:3001/api/v1/ws", store, enabled=False)
    dp = create_dispatcher(Settings(), store, api, ws)
    assert dp["ws_manager"] is ws
    assert "telegraph" in dp.workflow_data
    await api.close()
    await store.close()


def test_matching_engine_rules() -> None:
    viewer = {
        "user_id": "v1",
        "age": 25,
        "gender": "Male",
        "height": 1.75,
        "salary": 20000,
    }
    candidates = [
        {
            "user_id": "underage",
            "name": "Kid",
            "age": 17,
            "gender": "Female",
            "skin": "Light",
            "location": "Addis Ababa",
            "goal": "Long term",
            "religion": "Orthodox",
            "photo_url": "https://example.com/kid.jpg",
        },
        {
            "user_id": "c1",
            "name": "Hanna",
            "age": 27,
            "gender": "Female",
            "skin": "Light",
            "height": 1.70,
            "work_status": "Has work",
            "salary": 30000,
            "location": "Addis Ababa",
            "goal": "Marriage",
            "religion": "Orthodox",
            "sensitive_status": "Virgin",
            "is_verified": True,
            "photo_url": "https://example.com/c1.jpg",
        },
        {
            "user_id": "c2",
            "name": "Mekdes",
            "age": 23,
            "gender": "Female",
            "skin": "Dark",
            "height": 1.65,
            "work_status": "Student",
            "salary": 5000,
            "location": "Hawassa",
            "goal": "Friends",
            "religion": "Protestant",
            "sensitive_status": "Not virgin",
            "is_verified": False,
            "photo_url": "https://example.com/c2.jpg",
        },
    ]

    # 1. Hard 18+ check & empty types ignored
    res_all = find_top_matches(viewer, {"age_pref": "Any"}, candidates, viewer_is_verified=False)
    ids_all = {p["user_id"] for p in res_all}
    assert "underage" not in ids_all
    assert ids_all == {"c1", "c2"}
    # Unverified viewer -> photos locked
    assert all(p["photos_locked"] is True and p["photo_url"] == "" for p in res_all)
    # Sensitive never shown on profiles
    assert all("sensitive_status" not in p and "sensitive" not in p for p in res_all)

    # 2. OR within type, AND between types, verified viewer unlocks photos
    prefs = {
        "age_pref": "Above my age",
        "physical": ["Dark", "Light"],  # OR within Physical
        "locations": ["All Ethiopia"],
        "religions": ["Orthodox", "Muslim"],  # OR within Religion
    }
    res_filtered = find_top_matches(viewer, prefs, candidates, viewer_is_verified=True)
    assert [p["user_id"] for p in res_filtered] == ["c1"]
    assert res_filtered[0]["photos_locked"] is False
    assert res_filtered[0]["photo_url"] == "https://example.com/c1.jpg"

    # 3. Sensitive filter off by default vs enabled
    res_sens = find_top_matches(
        viewer,
        {"age_pref": "Any", "sensitive_enabled": True, "sensitive": ["Not virgin"]},
        candidates,
        viewer_is_verified=True,
    )
    assert [p["user_id"] for p in res_sens] == ["c2"]
    assert "sensitive_status" not in res_sens[0]

    # 4. Top 5 limit
    many = [
        {"user_id": f"u{i}", "name": f"User{i}", "age": 22 + i, "gender": "Female"}
        for i in range(10)
    ]
    assert len(find_top_matches(viewer, {}, many, viewer_is_verified=True)) == 5


def test_template_styling_and_keyboards_preserved() -> None:
    assert "<tg-emoji" in pe("✅")
    btn = ibtn("Test", "test:cb", emoji="✅", style="success")
    assert btn.style == "success"
    assert btn.icon_custom_emoji_id is not None

    rel_kb = flow_pref_religion_keyboard(set())
    flat_cbs = [b.callback_data for row in rel_kb.inline_keyboard for b in row]
    assert "flow:pref:done" in flat_cbs
    assert "flow:pref:open_sens" in flat_cbs

    sens_kb = flow_pref_sensitive_keyboard(False, set())
    assert "OFF (Default)" in sens_kb.inline_keyboard[0][0].text

    menu_kb = flow_main_menu_keyboard(is_verified=False)
    menu_labels = [b.text for row in menu_kb.inline_keyboard for b in row]
    assert "Matches (Top 5)" in menu_labels
    assert "Explore" in menu_labels
    assert "Verify Now" in menu_labels
    assert "Edit Profile" in menu_labels
    assert "Help" in menu_labels
    assert "Terms" in menu_labels

    card = format_flow_profile_card(
        {"name": "Sara", "age": 24, "location": "Addis Ababa", "sensitive_status": "Virgin"},
        0,
        5,
        viewer_is_verified=False,
    )
    assert "Photos Locked" in card
    assert "Virgin" not in card


@pytest.mark.asyncio
async def test_onboarding_flow_handlers_end_to_end() -> None:
    store = SessionStore(":memory:")
    await store.init()
    api = MagicMock(spec=BackendApiClient)
    api.telegram_init = AsyncMock(return_value={})
    api.get_discovery = AsyncMock(return_value=[{"userId": "u1", "firstName": "Hanna", "age": 25, "gender": "FEMALE"}])
    api.upload_photo = AsyncMock(return_value={"url": "https://cdn.example.com/v.jpg"})
    api.verify_with_photo = AsyncMock(return_value={"status": "VERIFIED", "isVerified": True})
    api.save_profile = AsyncMock(return_value={})
    api.save_preferences = AsyncMock(return_value={})

    fsm_storage = MemoryStorage()
    state = FSMContext(storage=fsm_storage, key=StorageKey(bot_id=1, chat_id=100, user_id=100))

    def make_msg(text: str = "") -> MagicMock:
        m = MagicMock()
        m.from_user = SimpleNamespace(id=100, username="tester", first_name="Abebe")
        m.chat = SimpleNamespace(id=100)
        m.text = text
        m.message_id = 42
        m.photo = None
        m.answer = AsyncMock(return_value=m)
        m.answer_photo = AsyncMock(return_value=m)
        m.delete = AsyncMock()
        m.bot = MagicMock()
        m.bot.delete_message = AsyncMock()
        return m

    # 1. /start -> Welcome & Language
    msg = make_msg("/start")
    await cmd_start(msg, state, store, api)
    assert await state.get_state() == OnboardingStates.waiting_for_language.state
    assert "Welcome to Agar Dating" in msg.answer.call_args[0][0]

    # 2. Language -> Explore (Top 5 locked)
    cb = MagicMock()
    cb.from_user = msg.from_user
    cb.data = "flow:lang:en"
    cb.message = make_msg()
    cb.answer = AsyncMock()
    await cb_select_language(cb, state, store, api)
    assert await state.get_state() == OnboardingStates.exploring_preview.state
    assert "Photos Locked" in cb.message.answer.call_args[0][0]

    # 3. Verify photo upload -> Verified
    photo_msg = make_msg()
    photo_msg.photo = [SimpleNamespace(file_id="tg-file-123")]
    bot = MagicMock()
    bot.get_file = AsyncMock(return_value=SimpleNamespace(file_path="photos/1.jpg"))
    bot.download_file = AsyncMock()
    await state.set_state(VerificationStates.waiting_for_photo)
    await handle_verification_photo(photo_msg, state, store, api, bot)
    sess = await store.get(100)
    assert sess.is_verified is True
    assert sess.user_state == STATE_VERIFIED

    # 4. Age < 18 hard check
    underage_msg = make_msg("16")
    await state.set_state(OnboardingStates.waiting_for_age)
    await msg_prof_age(underage_msg, state, store)
    assert "18+ Only" in underage_msg.answer.call_args[0][0]
    assert await state.get_state() == OnboardingStates.waiting_for_age.state

    adult_msg = make_msg("26")
    await msg_prof_age(adult_msg, state, store)
    assert await state.get_state() == OnboardingStates.waiting_for_gender.state

    # 5. Match preferences done -> Terms (shows Verified status) -> Disagree goes Home
    cb_done = MagicMock()
    cb_done.from_user = msg.from_user
    cb_done.data = "flow:pref:done"
    cb_done.message = make_msg()
    cb_done.answer = AsyncMock()
    await cb_pref_done(cb_done, state, store, api)
    assert "Status: Verified" in cb_done.message.answer.call_args[0][0]

    cb_dis = MagicMock()
    cb_dis.from_user = msg.from_user
    cb_dis.data = "flow:terms:disagree"
    cb_dis.message = make_msg()
    cb_dis.answer = AsyncMock()
    await cb_terms_disagree(cb_dis, state, store)
    assert "Main Menu" in cb_dis.message.answer.call_args[0][0]

    # 6. Terms Agree -> Bio -> Congrats (auto-deleted after 3s) -> Main Menu
    cb_agr = MagicMock()
    cb_agr.from_user = msg.from_user
    cb_agr.data = "flow:terms:agree"
    cb_agr.message = make_msg()
    cb_agr.answer = AsyncMock()
    await cb_terms_agree(cb_agr, state, store)
    assert await state.get_state() == OnboardingStates.waiting_for_bio.state

    bio_msg = make_msg("Love Ethiopian coffee and music.")
    with patch("app.handlers.flow.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await msg_bio(bio_msg, state, store, api)
        mock_sleep.assert_awaited_once_with(3)
        bio_msg.bot.delete_message.assert_awaited_once()

    final_sess = await store.get(100)
    assert final_sess.user_state == STATE_PROFILE_COMPLETE
    assert final_sess.terms_accepted is True
    assert "Main Menu" in bio_msg.answer.call_args_list[-1][0][0]

    await store.close()
