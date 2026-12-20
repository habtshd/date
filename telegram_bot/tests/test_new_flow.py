"""Tests for the brand-new demonstration flow built on the existing Agar template."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommandScopeChat

from app.api_client import ApiError, BackendApiClient
from app.bot import (
    _build_telegram_session,
    _run_polling_resilient,
    create_dispatcher,
    register_bot_commands,
)
from app.config import Settings
from app.constants import (
    BOT_COMMANDS,
    BOT_COMMANDS_AM,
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
from app.fayda_qr import FaydaQrData, FaydaQrError
from app.handlers.common import cb_cancel, cb_menu
from app.handlers.discovery import cb_conn_request
from app.handlers.flow import (
    _build_profile_payload,
    _fetch_explore_profiles,
    _show_explore_card,
    cb_flow_delete_confirm,
    cb_flow_delete_prompt,
    cb_flow_like,
    cb_flow_photo_perm_decline,
    cb_flow_photo_perm_grant,
    cb_flow_photo_perm_request,
    cb_flow_start_fresh,
    cb_home_explore,
    cb_home_matches,
    cb_photo_visibility,
    cb_pref_done,
    cb_prof_goal,
    cb_pref_start,
    cb_prof_job_custom,
    cb_select_language,
    msg_share_contact,
    cb_skip_verify,
    cb_terms_agree,
    cb_terms_disagree,
    cmd_start,
    handle_profile_photo,
    handle_verification_photo,
    msg_bio,
    msg_prof_age,
    msg_prof_job,
    sync_all_sessions_to_backend,
)
from app.handlers.matches import cb_conn_accept, cb_conn_cancel_pay, cb_conn_view_requester
from app.keyboards import (
    flow_age_keyboard,
    flow_bio_keyboard,
    flow_body_keyboard,
    flow_gender_keyboard,
    flow_goal_keyboard,
    flow_height_keyboard,
    flow_job_name_keyboard,
    flow_location_keyboard,
    flow_main_menu_keyboard,
    flow_matches_keyboard,
    flow_name_keyboard,
    flow_photo_privacy_keyboard,
    flow_pref_age_keyboard,
    flow_pref_religion_keyboard,
    flow_pref_sensitive_keyboard,
    flow_profile_photo_keyboard,
    flow_religion_keyboard,
    flow_salary_keyboard,
    flow_skin_keyboard,
    flow_terms_keyboard,
    flow_verify_keyboard,
    flow_work_keyboard,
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
    assert PREF_SENSITIVE_OPTIONS == ("Virgin", "Not virgin", "Divorced", "Have baby")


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
    assert "flow:pref:rel_next" in flat_cbs
    assert "flow:pref:open_sens" not in flat_cbs

    # No Skip buttons on any profile/photo/preference/bio data keyboard
    for kb in (
        flow_profile_photo_keyboard(onboarding_mode=True, has_photo=False),
        flow_name_keyboard("Abebe"),
        flow_age_keyboard(),
        flow_gender_keyboard(),
        flow_religion_keyboard(),
        flow_work_keyboard(),
        flow_salary_keyboard(),
        flow_location_keyboard(),
        flow_skin_keyboard(),
        flow_height_keyboard(),
        flow_body_keyboard(),
        flow_goal_keyboard(),
        flow_pref_age_keyboard(),
        rel_kb,
        flow_pref_sensitive_keyboard(set()),
        flow_bio_keyboard(has_bio=False),
    ):
        if kb is not None:
            for row in kb.inline_keyboard:
                for b in row:
                    assert "Skip" not in b.text
                    assert not (b.callback_data or "").startswith("flow:skip:")

    sens_kb = flow_pref_sensitive_keyboard(set())
    sens_labels = [b.text for row in sens_kb.inline_keyboard for b in row]
    assert "OFF (Default)" not in " ".join(sens_labels)
    assert "Virgin" in sens_labels
    assert "Not virgin" in sens_labels
    assert "Divorced" in sens_labels
    assert "Have baby" in sens_labels
    assert "Done ✅" in sens_labels

    menu_kb = flow_main_menu_keyboard(is_verified=False)
    menu_labels = [b.text for row in menu_kb.inline_keyboard for b in row]
    assert "Matches (Top 5)" in menu_labels
    assert "Explore" in menu_labels
    assert "Verify Now" in menu_labels
    assert "Edit Profile" in menu_labels
    assert "Settings" in menu_labels
    # Help, Terms, Language and Delete Account now live in Settings
    assert "Help" not in menu_labels and "Delete Account" not in menu_labels
    from app.keyboards import flow_settings_keyboard

    settings_labels = [b.text for row in flow_settings_keyboard().inline_keyboard for b in row]
    assert {"Help", "Terms", "Language", "Delete Account"} <= set(settings_labels)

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
    api.start_verification = AsyncMock(return_value={"status": "VERIFIED", "isVerified": True, "faydaGender": "MALE"})
    api.save_profile = AsyncMock(return_value={})
    api.save_preferences = AsyncMock(return_value={})

    async def _fake_verify_contact(session, phone_number, **_kw):
        session.phone_number = phone_number
        await store.save(session)
        return session

    api.verify_telegram_contact = AsyncMock(side_effect=_fake_verify_contact)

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
    # 2a. New users are asked to share their phone number first
    assert await state.get_state() == OnboardingStates.waiting_for_contact.state
    contact_msg = make_msg()
    contact_msg.contact = SimpleNamespace(user_id=100, phone_number="251901779055")
    await msg_share_contact(contact_msg, state, store, api)
    assert api.verify_telegram_contact.await_args.kwargs["phone_number"] == "+251901779055"
    assert (await store.get(100)).phone_number == "+251901779055"
    # 2b. Then on to Explore (Top 5 locked)
    assert await state.get_state() == OnboardingStates.exploring_preview.state
    assert contact_msg.answer_photo.await_args.kwargs["has_spoiler"] is True
    assert "Photos Locked" in contact_msg.answer_photo.await_args.kwargs["caption"]

    # 3a. Non-Fayda image is rejected during Fayda verification (not verified by random upload)
    fayda_msg = make_msg()
    fayda_msg.photo = [SimpleNamespace(file_id="tg-fayda-qr")]
    bot = MagicMock()
    bot.get_file = AsyncMock(return_value=SimpleNamespace(file_path="photos/1.jpg"))
    bot.download_file = AsyncMock()
    await state.set_state(VerificationStates.waiting_for_fayda_qr)
    with patch("app.handlers.flow.decode_fayda_qr_from_image", side_effect=FaydaQrError("No QR found")):
        await handle_verification_photo(fayda_msg, state, store, api, bot)
    sess = await store.get(100)
    assert sess.is_verified is False

    # 3b. Valid Fayda QR verifies user -> next step is Upload Profile Photo
    fake_qr = FaydaQrData(
        fayda_id="1234567890123456",
        first_name="Abebe",
        full_name="Abebe Bikila",
        date_of_birth="1998-05-10",
        age=28,
        gender="MALE",
        address="Addis Ababa",
        city="Addis Ababa",
        extracted_fields={"firstName": "Abebe", "fullName": "Abebe Bikila", "age": 28, "gender": "MALE"},
    )
    with patch("app.handlers.flow.decode_fayda_qr_from_image", return_value=fake_qr):
        await handle_verification_photo(fayda_msg, state, store, api, bot)
    sess = await store.get(100)
    assert sess.is_verified is True
    assert sess.user_state == STATE_VERIFIED
    assert await state.get_state() == OnboardingStates.waiting_for_photo.state
    api.start_verification.assert_awaited_once()

    # 3c. Next step: Upload Profile Photo -> asks Public or Private -> asks user's own profile questions first (Religion)
    profile_photo_msg = make_msg()
    profile_photo_msg.photo = [SimpleNamespace(file_id="tg-profile-pic")]
    await handle_profile_photo(profile_photo_msg, state, store, api, bot)
    sess = await store.get(100)
    assert sess.photo_file_id == "tg-profile-pic"
    assert await state.get_state() == OnboardingStates.waiting_for_photo_privacy.state

    cb_vis = MagicMock()
    cb_vis.from_user = msg.from_user
    cb_vis.data = "flow:photo:vis:PUBLIC"
    cb_vis.message = make_msg()
    cb_vis.answer = AsyncMock()
    await cb_photo_visibility(cb_vis, state, store, api)
    sess = await store.get(100)
    assert sess.photo_visibility == "PUBLIC"
    assert await state.get_state() == OnboardingStates.waiting_for_religion.state

    # 4. Age < 18 hard check & profile goal finishes user's own profile BEFORE Match Preferences.
    # Age entry only applies to users whose age is not locked by Fayda, so unlock it here.
    sess = await store.get(100)
    sess.profile_draft["fayda_locked"] = False
    await store.save(sess)
    underage_msg = make_msg("16")
    await state.set_state(OnboardingStates.waiting_for_age)
    await msg_prof_age(underage_msg, state, store)
    assert "18+ Only" in underage_msg.answer.call_args[0][0]
    assert await state.get_state() == OnboardingStates.waiting_for_age.state

    adult_msg = make_msg("26")
    await msg_prof_age(adult_msg, state, store)
    assert await state.get_state() == OnboardingStates.waiting_for_gender.state

    cb_goal = MagicMock()
    cb_goal.from_user = msg.from_user
    cb_goal.data = "flow:prof:goal:Marriage"
    cb_goal.message = make_msg()
    cb_goal.answer = AsyncMock()
    await state.set_state(OnboardingStates.waiting_for_goal)
    await cb_prof_goal(cb_goal, state, store)
    # Congratulations come first; preferences start only after the Start button.
    start_cb = MagicMock()
    start_cb.from_user = msg.from_user
    start_cb.data = "flow:pref:start"
    start_cb.message = make_msg()
    start_cb.answer = AsyncMock()
    await cb_pref_start(start_cb, state, store)
    assert await state.get_state() == OnboardingStates.waiting_for_pref_age.state

    # 5. Match preferences done requires selection -> then Terms (shows Verified status) -> Disagree goes Home
    cb_done_empty = MagicMock()
    cb_done_empty.from_user = msg.from_user
    cb_done_empty.data = "flow:pref:done"
    cb_done_empty.message = make_msg()
    cb_done_empty.answer = AsyncMock()
    await cb_pref_done(cb_done_empty, state, store, api)
    cb_done_empty.answer.assert_awaited_once()
    assert cb_done_empty.message.answer.call_count == 0

    sess = await store.get(100)
    sess.preferences_draft["religions"] = ["Orthodox"]
    sess.preferences_draft["sensitive"] = ["Virgin"]
    await store.save(sess)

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


@pytest.mark.asyncio
async def test_skip_fayda_and_upload_photo_stays_unverified_and_asks_profile_first() -> None:
    store = SessionStore(":memory:")
    await store.init()
    api = MagicMock(spec=BackendApiClient)
    api.telegram_init = AsyncMock(return_value={})
    api.upload_photo = AsyncMock(return_value={"url": "https://cdn.example.com/u.jpg"})

    fsm_storage = MemoryStorage()
    state = FSMContext(storage=fsm_storage, key=StorageKey(bot_id=1, chat_id=200, user_id=200))

    msg_stub = MagicMock()
    msg_stub.from_user = SimpleNamespace(id=200, username="unver", first_name="Kebede")
    msg_stub.chat = SimpleNamespace(id=200)
    msg_stub.answer = AsyncMock(return_value=msg_stub)

    cb_skip = MagicMock()
    cb_skip.from_user = msg_stub.from_user
    cb_skip.data = "flow:skip:verify"
    cb_skip.message = msg_stub
    cb_skip.answer = AsyncMock()
    await cb_skip_verify(cb_skip, state, store)
    assert await state.get_state() == OnboardingStates.waiting_for_photo.state

    # Uploading a profile photo does NOT verify the user (verification is Fayda only)
    pic = MagicMock()
    pic.from_user = msg_stub.from_user
    pic.chat = SimpleNamespace(id=200)
    pic.photo = [SimpleNamespace(file_id="tg-pic-200")]
    pic.answer = AsyncMock(return_value=pic)
    bot = MagicMock()
    bot.get_file = AsyncMock(return_value=SimpleNamespace(file_path="photos/200.jpg"))
    bot.download_file = AsyncMock()
    await handle_profile_photo(pic, state, store, api, bot)

    sess = await store.get(200)
    assert sess.is_verified is False
    assert sess.photo_file_id == "tg-pic-200"
    assert await state.get_state() == OnboardingStates.waiting_for_photo_privacy.state

    cb_vis = MagicMock()
    cb_vis.from_user = msg_stub.from_user
    cb_vis.data = "flow:photo:vis:PRIVATE"
    cb_vis.message = msg_stub
    cb_vis.answer = AsyncMock()
    await cb_photo_visibility(cb_vis, state, store, api)
    sess = await store.get(200)
    assert sess.photo_visibility == "PRIVATE"
    assert await state.get_state() == OnboardingStates.waiting_for_name.state

    await store.close()


@pytest.mark.asyncio
async def test_amharic_buttons_and_bot_commands_update() -> None:
    store = SessionStore(":memory:")
    await store.init()
    api = MagicMock(spec=BackendApiClient)
    api.telegram_init = AsyncMock(return_value={})
    api.get_discovery = AsyncMock(return_value=[])

    fsm_storage = MemoryStorage()
    state = FSMContext(storage=fsm_storage, key=StorageKey(bot_id=1, chat_id=300, user_id=300))

    bot = MagicMock()
    bot.set_my_commands = AsyncMock()

    msg_stub = MagicMock()
    msg_stub.from_user = SimpleNamespace(id=300, username="amuser", first_name="Abebe")
    msg_stub.chat = SimpleNamespace(id=300)
    msg_stub.bot = bot
    msg_stub.answer = AsyncMock(return_value=msg_stub)

    cb_am = MagicMock()
    cb_am.from_user = msg_stub.from_user
    cb_am.bot = bot
    cb_am.data = "flow:lang:am"
    cb_am.message = msg_stub
    cb_am.answer = AsyncMock()
    await cb_select_language(cb_am, state, store, api)

    sess = await store.get(300)
    assert sess.language == "am"
    bot.set_my_commands.assert_awaited_once()
    call_args, call_kwargs = bot.set_my_commands.await_args
    cmds = call_args[0]
    assert [(c.command, c.description) for c in cmds] == list(BOT_COMMANDS_AM)
    assert isinstance(call_kwargs["scope"], BotCommandScopeChat)
    assert call_kwargs["scope"].chat_id == 300

    # Verify Amharic inline keyboard button labels change while preserving callback_data
    menu_am = flow_main_menu_keyboard(is_verified=False, lang="am")
    menu_btns = {b.callback_data: b.text for row in menu_am.inline_keyboard for b in row}
    assert menu_btns["flow:explore"] != "Explore"
    assert menu_btns["flow:explore"] == "አጋር ፈልግ"
    assert menu_btns["flow:matches"] == "የተመረጡ"
    assert menu_btns["flow:edit_profile"] == "አካውንት ያስተካክሉ"
    assert "አሁን ያረጋግጡ" in menu_btns["flow:step:verify"]
    assert menu_btns["flow:settings"] == "ቅንብሮች"
    assert menu_btns["nav:notifications"] == "ማሳወቂያዎች"

    sens_am = flow_pref_sensitive_keyboard(set(), lang="am")
    sens_am_btns = {b.callback_data: b.text for row in sens_am.inline_keyboard for b in row}
    assert sens_am_btns["flow:pref:sens:0"] == "ድንግል"
    assert sens_am_btns["flow:pref:sens:2"] == "የተፋታ/ች"
    assert sens_am_btns["flow:pref:sens:3"] == "ልጅ ያለው/ላት"

    verify_am = flow_verify_keyboard(onboarding_mode=True, lang="am")
    verify_btns = {b.callback_data: b.text for row in verify_am.inline_keyboard for b in row}
    assert "ያለ ማረጋገጫ ቀጥል" in verify_btns["flow:skip:verify"]

    terms_am = flow_terms_keyboard(show_agree=True, lang="am")
    terms_btns = {b.callback_data: b.text for row in terms_am.inline_keyboard for b in row}
    assert "እስማማለሁ" in terms_btns["flow:terms:agree"]
    assert "አልስማማም" in terms_btns["flow:terms:disagree"]

    await store.close()


@pytest.mark.asyncio
async def test_private_photo_spoiler_and_permission_flow() -> None:
    store = SessionStore(":memory:")
    await store.init()
    api = MagicMock(spec=BackendApiClient)
    api.telegram_init = AsyncMock(return_value={})
    api.request_photo_permission = AsyncMock(
        return_value={"permission": {"id": "perm-401", "ownerTelegramId": 402}}
    )
    api.respond_photo_permission = AsyncMock(return_value={"status": "GRANTED"})

    # Privacy keyboard has Public and Private (Spoiler Locked)
    vis_kb = flow_photo_privacy_keyboard("en")
    vis_cbs = [b.callback_data for row in vis_kb.inline_keyboard for b in row]
    assert vis_cbs == ["flow:photo:vis:PUBLIC", "flow:photo:vis:PRIVATE"]

    # Viewer (verified) sees private owner's card locked with has_spoiler=True + Request Photo Permission button
    viewer = await store.get(401)
    viewer.verification_status = "VERIFIED"
    viewer.profile_draft = {"name": "Dawit", "age": 27, "location": "Addis Ababa"}
    private_candidate = sanitize_profile_for_viewer(
        {
            "userId": "owner-402",
            "telegramId": 402,
            "name": "Sara",
            "age": 24,
            "photoUrl": "https://example.com/sara.jpg",
            "photoVisibility": "PRIVATE",
            "isPrivatePhoto": True,
        },
        viewer_is_verified=True,
    )
    assert private_candidate["photoVisibility"] == "PRIVATE"
    assert private_candidate["isPrivatePhoto"] is True
    assert private_candidate["photos_locked"] is True
    assert private_candidate["photo_url"] == ""
    viewer.discovery_profiles = [private_candidate]
    await store.save(viewer)

    # Owner has their real photo saved
    owner = await store.get(402)
    owner.verification_status = "VERIFIED"
    owner.photo_file_id = "tg-owner-real-photo"
    owner.photo_visibility = "PRIVATE"
    owner.profile_draft = {"name": "Sara"}
    await store.save(owner)

    target_msg = MagicMock()
    target_msg.photo = None
    target_msg.answer = AsyncMock(return_value=target_msg)
    target_msg.answer_photo = AsyncMock(return_value=target_msg)
    await _show_explore_card(target_msg, viewer, store, onboarding_mode=False)

    target_msg.answer_photo.assert_awaited_once()
    photo_kwargs = target_msg.answer_photo.await_args.kwargs
    assert photo_kwargs["has_spoiler"] is True
    assert "Private Photo (Spoiler Locked)" in photo_kwargs["caption"]
    card_cbs = [b.callback_data for row in photo_kwargs["reply_markup"].inline_keyboard for b in row]
    assert "flow:photo_perm:req:owner-402" in card_cbs

    # Requester taps Request Photo Permission -> owner receives Allow/Decline prompt
    bot = MagicMock()
    bot.send_message = AsyncMock()
    bot.send_photo = AsyncMock()

    cb_req = MagicMock()
    cb_req.from_user = SimpleNamespace(id=401, username="dawit", first_name="Dawit")
    cb_req.bot = bot
    cb_req.data = "flow:photo_perm:req:owner-402"
    cb_req.message = target_msg
    cb_req.answer = AsyncMock()
    await cb_flow_photo_perm_request(cb_req, store, api)
    bot.send_message.assert_awaited_once()
    owner_prompt_kwargs = bot.send_message.await_args.kwargs
    assert owner_prompt_kwargs["chat_id"] == 402
    owner_cbs = [
        b.callback_data for row in owner_prompt_kwargs["reply_markup"].inline_keyboard for b in row
    ]
    assert "flow:photo_perm:grant:perm-401:401" in owner_cbs

    # Owner taps Allow -> requester receives the owner's real photo
    owner_msg = MagicMock()
    owner_msg.answer = AsyncMock(return_value=owner_msg)
    cb_grant = MagicMock()
    cb_grant.from_user = SimpleNamespace(id=402, username="sara", first_name="Sara")
    cb_grant.bot = bot
    cb_grant.data = "flow:photo_perm:grant:perm-401:401"
    cb_grant.message = owner_msg
    cb_grant.answer = AsyncMock()
    await cb_flow_photo_perm_grant(cb_grant, store, api)
    bot.send_photo.assert_awaited_once()
    assert bot.send_photo.await_args.kwargs["chat_id"] == 401
    assert bot.send_photo.await_args.kwargs["photo"] == "tg-owner-real-photo"
    grant_cbs = [
        b.callback_data
        for row in bot.send_photo.await_args.kwargs["reply_markup"].inline_keyboard
        for b in row
    ]
    assert "flow:like:usr-tg-402" in grant_cbs
    assert "flow:explore" in grant_cbs
    assert "flow:home" in grant_cbs

    # Consistency check 1: Cached discovery_profiles on requester is immediately unlocked
    viewer_after_grant = await store.get(401)
    assert viewer_after_grant.discovery_profiles[0]["isPrivatePhoto"] is False
    assert viewer_after_grant.discovery_profiles[0]["hasPhotoPermission"] is True
    assert viewer_after_grant.discovery_profiles[0]["photo_file_id"] == "tg-owner-real-photo"

    # Consistency check 2: Re-searching the same user via Explore (SQLite fallback & backend) keeps image unlocked
    owner = await store.get(402)
    owner.user_id = "owner-402"
    owner.user_state = STATE_PROFILE_COMPLETE
    owner.has_profile = True
    owner.profile_draft = {"name": "Sara", "age": 24, "gender": "Female"}
    await store.save(owner)

    viewer_after_grant.access_token = "tok-401"
    viewer_after_grant.user_id = "usr-401"
    viewer_after_grant.user_state = STATE_PROFILE_COMPLETE
    viewer_after_grant.profile_draft = {"name": "Dawit", "age": 27, "gender": "Male"}
    await store.save(viewer_after_grant)

    # 2a. Backend returns unlocked private profile (matching standalone-server.js sanitizeProfilePhotos)
    api.get_discovery = AsyncMock(
        return_value=[
            {
                "userId": "owner-402",
                "telegramId": "402",
                "name": "Sara",
                "age": 24,
                "gender": "Female",
                "photoVisibility": "PRIVATE",
                "hasPhotoPermission": True,
                "has_photo_permission": True,
                "isPrivatePhoto": False,
                "photosLocked": False,
                "photoUrl": "https://example.com/sara.jpg",
                "photoFileId": "tg-owner-real-photo",
            }
        ]
    )
    res_msg = MagicMock()
    res_msg.photo = None
    res_msg.answer = AsyncMock(return_value=res_msg)
    res_msg.answer_photo = AsyncMock(return_value=res_msg)
    cb_explore_again = MagicMock()
    cb_explore_again.from_user = SimpleNamespace(id=401, username="dawit", first_name="Dawit")
    cb_explore_again.data = "flow:explore"
    cb_explore_again.message = res_msg
    cb_explore_again.answer = AsyncMock()
    await cb_home_explore(
        cb_explore_again,
        FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=401, user_id=401)),
        store,
        api,
    )
    re_kwargs = res_msg.answer_photo.await_args.kwargs
    assert re_kwargs["has_spoiler"] is False
    assert re_kwargs["photo"] == "https://example.com/sara.jpg"
    re_cbs = [b.callback_data for row in re_kwargs["reply_markup"].inline_keyboard for b in row]
    assert "flow:photo_perm:req:owner-402" not in re_cbs

    # 2b. Even if backend discovery fails and falls back to SQLite sessions, owner stays unlocked
    api.get_discovery = AsyncMock(side_effect=RuntimeError("offline"))
    sqlite_profiles = await _fetch_explore_profiles(viewer_after_grant, api, store=store)
    assert len(sqlite_profiles) == 1
    assert sqlite_profiles[0]["isPrivatePhoto"] is False
    assert sqlite_profiles[0]["photos_locked"] is False
    assert sqlite_profiles[0]["photo_file_id"] == "tg-owner-real-photo"

    # 2c. Re-searching via Matches also keeps photo unlocked even if backend omitted hasPhotoPermission
    api.get_top5_matches = AsyncMock(
        return_value=[
            {
                "userId": "owner-402",
                "telegramId": "402",
                "name": "Sara",
                "age": 24,
                "gender": "Female",
                "photoVisibility": "PRIVATE",
                "isPrivatePhoto": False,
                "photosLocked": False,
            }
        ]
    )
    match_msg = MagicMock()
    match_msg.photo = None
    match_msg.answer = AsyncMock(return_value=match_msg)
    match_msg.answer_photo = AsyncMock(return_value=match_msg)
    cb_matches_again = MagicMock()
    cb_matches_again.from_user = SimpleNamespace(id=401, username="dawit", first_name="Dawit")
    cb_matches_again.data = "flow:matches"
    cb_matches_again.message = match_msg
    cb_matches_again.answer = AsyncMock()
    await cb_home_matches(
        cb_matches_again,
        FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=401, user_id=401)),
        store,
        api,
    )
    m_kwargs = match_msg.answer_photo.await_args.kwargs
    assert m_kwargs["has_spoiler"] is False
    assert m_kwargs["photo"] == "tg-owner-real-photo"

    # 2d. Declining later revokes local permission and re-locks on subsequent SQLite fallback search
    cb_decline = MagicMock()
    cb_decline.from_user = SimpleNamespace(id=402, username="sara", first_name="Sara")
    cb_decline.bot = bot
    cb_decline.data = "flow:photo_perm:decline:perm-401:401"
    cb_decline.message = owner_msg
    cb_decline.answer = AsyncMock()
    await cb_flow_photo_perm_decline(cb_decline, store, api)
    relocked_profiles = await _fetch_explore_profiles(viewer_after_grant, api, store=store)
    assert relocked_profiles[0]["isPrivatePhoto"] is True
    assert relocked_profiles[0]["photos_locked"] is True

    await store.close()


@pytest.mark.asyncio
async def test_delete_account_flow() -> None:
    store = SessionStore(":memory:")
    await store.init()
    api = MagicMock(spec=BackendApiClient)
    api.telegram_init = AsyncMock(return_value={})
    api.delete_account = AsyncMock(return_value={"success": True})

    fsm_storage = MemoryStorage()
    state = FSMContext(storage=fsm_storage, key=StorageKey(bot_id=1, chat_id=501, user_id=501))

    sess = await store.get(501)
    sess.access_token = "tok-501"
    sess.user_id = "usr-501"
    sess.verification_status = "VERIFIED"
    sess.user_state = STATE_PROFILE_COMPLETE
    sess.photo_file_id = "pic-501"
    sess.profile_draft = {"name": "Mekdes", "age": 24}
    await store.save(sess)

    msg = MagicMock()
    msg.from_user = SimpleNamespace(id=501, username="mekdes", first_name="Mekdes")
    msg.chat = SimpleNamespace(id=501)
    msg.answer = AsyncMock(return_value=msg)

    cb_prompt = MagicMock()
    cb_prompt.from_user = msg.from_user
    cb_prompt.data = "flow:delete_prompt"
    cb_prompt.message = msg
    cb_prompt.answer = AsyncMock()
    await cb_flow_delete_prompt(cb_prompt, store)
    assert "Delete Account" in msg.answer.call_args[0][0]
    prompt_cbs = [
        b.callback_data
        for row in msg.answer.call_args.kwargs["reply_markup"].inline_keyboard
        for b in row
    ]
    assert "flow:delete_confirm" in prompt_cbs
    assert "flow:home" in prompt_cbs

    cb_confirm = MagicMock()
    cb_confirm.from_user = msg.from_user
    cb_confirm.data = "flow:delete_confirm"
    cb_confirm.message = msg
    cb_confirm.answer = AsyncMock()
    await cb_flow_delete_confirm(cb_confirm, state, store, api)
    api.delete_account.assert_awaited_once()
    assert await state.get_state() is None
    after = await store.get(501)
    assert after.user_state == "new"
    assert after.photo_file_id == ""
    assert after.profile_draft == {}
    confirm_cbs = [
        b.callback_data
        for row in msg.answer.call_args.kwargs["reply_markup"].inline_keyboard
        for b in row
    ]
    assert "flow:start_fresh" in confirm_cbs

    cb_fresh = MagicMock()
    cb_fresh.from_user = msg.from_user
    cb_fresh.data = "flow:start_fresh"
    cb_fresh.message = msg
    cb_fresh.answer = AsyncMock()
    await cb_flow_start_fresh(cb_fresh, state, store, api)
    assert await state.get_state() == OnboardingStates.waiting_for_language.state

    await store.close()


@pytest.mark.asyncio
async def test_api_client_circuit_breaker_fast_fails() -> None:
    store = SessionStore(":memory:")
    await store.init()
    calls = 0

    def failing_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ConnectError("Connection refused", request=request)

    client = BackendApiClient(
        "http://127.0.0.1:3001/api/v1",
        store,
        transport=httpx.MockTransport(failing_handler),
    )

    with pytest.raises(ApiError) as exc1:
        await client._send_raw("POST", "/auth/telegram-init")
    assert exc1.value.code == "BACKEND_UNAVAILABLE"
    assert calls == 1

    # Second call during cooldown short-circuits immediately without hitting transport again
    with pytest.raises(ApiError) as exc2:
        await client._send_raw("GET", "/discovery/preview")
    assert exc2.value.code == "BACKEND_UNAVAILABLE"
    assert calls == 1

    await client.close()
    await store.close()


@pytest.mark.asyncio
async def test_custom_work_option_flow() -> None:
    work_cbs = [b.callback_data for row in flow_work_keyboard().inline_keyboard for b in row]
    job_cbs = [b.callback_data for row in flow_job_name_keyboard().inline_keyboard for b in row]
    assert "flow:prof:job_custom" in work_cbs
    assert "flow:prof:job_custom" in job_cbs

    store = SessionStore(":memory:")
    await store.init()
    fsm_storage = MemoryStorage()
    state = FSMContext(storage=fsm_storage, key=StorageKey(bot_id=1, chat_id=601, user_id=601))

    msg = MagicMock()
    msg.from_user = SimpleNamespace(id=601, username="worker", first_name="Hanna")
    msg.chat = SimpleNamespace(id=601)
    msg.answer = AsyncMock(return_value=msg)

    cb_custom = MagicMock()
    cb_custom.from_user = msg.from_user
    cb_custom.data = "flow:prof:job_custom"
    cb_custom.message = msg
    cb_custom.answer = AsyncMock()
    await cb_prof_job_custom(cb_custom, state, store)
    assert await state.get_state() == OnboardingStates.waiting_for_job_name.state

    job_msg = MagicMock()
    job_msg.from_user = msg.from_user
    job_msg.chat = msg.chat
    job_msg.text = "Pharmacist"
    job_msg.answer = AsyncMock(return_value=job_msg)
    await msg_prof_job(job_msg, state, store)

    sess = await store.get(601)
    assert sess.profile_draft["work"] == "Pharmacist"
    assert await state.get_state() == OnboardingStates.waiting_for_salary.state
    await store.close()


@pytest.mark.asyncio
async def test_db_store_and_retrieve_for_explore_and_matches() -> None:
    store = SessionStore(":memory:")
    await store.init()

    # 1. Verify _build_profile_payload includes photoFileId, telegramId, photoVisibility
    sess = await store.get(701)
    sess.photo_file_id = "AgACAgQAAxkBAAIBZrealTgFileId"
    sess.photo_visibility = "PUBLIC"
    sess.profile_draft = {
        "name": "Dawit",
        "age": 27,
        "gender": "Male",
        "religion": "Orthodox",
        "location": "Addis Ababa",
        "bio": "Coffee & hiking",
    }
    payload = _build_profile_payload(sess)
    assert payload["telegramId"] == "701"
    assert payload["photoFileId"] == "AgACAgQAAxkBAAIBZrealTgFileId"
    assert payload["photoVisibility"] == "PUBLIC"

    # 2. Verify telegram_init hydrates a fresh session cleanly from DB response
    def db_init_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/auth/telegram-init"):
            return httpx.Response(
                200,
                json={
                    "accessToken": "token-usr-tg-702",
                    "refreshToken": "refresh-usr-tg-702",
                    "user": {
                        "id": "usr-tg-702",
                        "phoneNumber": "+tg-702",
                        "isVerified": True,
                        "verificationStatus": "VERIFIED",
                        "hasProfile": True,
                        "faydaGender": "MALE",
                        "photoVisibility": "PUBLIC",
                    },
                    "profile": {
                        "firstName": "Dawit",
                        "age": 27,
                        "gender": "MALE",
                        "religion": "Orthodox",
                        "workStatus": "Has work",
                        "work": "Engineer",
                        "salary": 40000,
                        "city": "Addis Ababa",
                        "skin": "Intermediate",
                        "height": 1.80,
                        "body": "Average",
                        "goal": "Marriage",
                        "bio": "Coffee & hiking",
                        "photoFileId": "AgACAgQAAxkBAAIBZrealTgFileId",
                        "photoVisibility": "PUBLIC",
                        "termsAccepted": True,
                        "state": "profile_complete",
                    },
                    "preferences": {
                        "agePref": "Under my age",
                        "physical": ["Intermediate"],
                        "workMoney": ["Has work"],
                        "locations": ["Addis Ababa"],
                        "goals": ["Marriage"],
                        "religions": ["Orthodox"],
                        "sensitiveEnabled": True,
                        "sensitive": ["Virgin"],
                    },
                },
            )
        if request.url.path.endswith("/matches/top5"):
            return httpx.Response(
                200,
                json={
                    "matches": [
                        {
                            "userId": "usr-tg-703",
                            "firstName": "Rahel",
                            "age": 24,
                            "gender": "FEMALE",
                            "religion": "Orthodox",
                            "city": "Addis Ababa",
                            "photoFileId": "AgACAgQAAxkBAAICMatchTgFileId",
                            "photoVisibility": "PUBLIC",
                            "isVerified": True,
                        }
                    ]
                },
            )
        return httpx.Response(404, json={})

    client = BackendApiClient(
        "http://127.0.0.1:3001/api/v1",
        store,
        transport=httpx.MockTransport(db_init_handler),
    )

    fresh_sess = await store.get(702)
    await client.telegram_init(fresh_sess, telegram_user_id=702, username="dawit", first_name="Dawit")
    assert fresh_sess.is_profile_complete is True
    assert fresh_sess.is_verified is True
    assert fresh_sess.photo_file_id == "AgACAgQAAxkBAAIBZrealTgFileId"
    assert fresh_sess.profile_draft["religion"] == "Orthodox"
    assert fresh_sess.preferences_draft["religions"] == ["Orthodox"]
    assert fresh_sess.preferences_draft["sensitive"] == ["Virgin"]

    # 3. Verify Top 5 Matches retrieves from DB & sends matched user's Telegram photo_file_id
    fsm_storage = MemoryStorage()
    state = FSMContext(storage=fsm_storage, key=StorageKey(bot_id=1, chat_id=702, user_id=702))
    msg = MagicMock()
    msg.from_user = SimpleNamespace(id=702, username="dawit", first_name="Dawit")
    msg.chat = SimpleNamespace(id=702)
    msg.photo = None
    msg.answer = AsyncMock(return_value=msg)
    msg.answer_photo = AsyncMock(return_value=msg)

    cb_matches = MagicMock()
    cb_matches.from_user = msg.from_user
    cb_matches.data = "flow:matches"
    cb_matches.message = msg
    cb_matches.answer = AsyncMock()
    await cb_home_matches(cb_matches, state, store, client)

    msg.answer_photo.assert_awaited_once()
    assert msg.answer_photo.await_args.kwargs["photo"] == "AgACAgQAAxkBAAICMatchTgFileId"
    assert "Rahel" in msg.answer_photo.await_args.kwargs["caption"]

    await client.close()
    await store.close()


@pytest.mark.asyncio
async def test_polling_resilience_recovers_from_network_error() -> None:
    import socket

    tg_session = _build_telegram_session()
    assert tg_session._connector_init["family"] == socket.AF_INET
    assert tg_session._connector_init["ttl_dns_cache"] == 60
    assert tg_session._connector_init["enable_cleanup_closed"] is True

    dp = MagicMock()
    dp.start_polling = AsyncMock()
    bot = MagicMock()
    bot.session = MagicMock()
    bot.session.close = AsyncMock()
    bot.set_my_commands = AsyncMock(
        side_effect=[
            TelegramNetworkError(method=MagicMock(), message="network dropped"),
            True,
        ]
    )

    await _run_polling_resilient(dp, bot, retry_delay=0.01)
    assert bot.set_my_commands.await_count == 2
    bot.session.close.assert_awaited_once()
    dp.start_polling.assert_awaited_once_with(bot)


@pytest.mark.asyncio
async def test_sync_all_sessions_to_backend_restores_multiple_accounts() -> None:
    store = SessionStore(":memory:")
    await store.init()

    u1 = await store.get(811)
    u1.access_token = "tok-811"
    u1.user_id = "usr-811"
    u1.verification_status = "VERIFIED"
    u1.user_state = STATE_PROFILE_COMPLETE
    u1.has_profile = True
    u1.photo_visibility = "PUBLIC"
    u1.profile_draft = {"name": "Abebe", "age": 25, "gender": "Male", "fayda_locked": True}
    await store.save(u1)

    u2 = await store.get(822)
    u2.access_token = "tok-822"
    u2.user_id = "usr-822"
    u2.verification_status = "UNVERIFIED"
    u2.user_state = STATE_PROFILE_COMPLETE
    u2.has_profile = True
    u2.photo_visibility = "PRIVATE"
    u2.profile_draft = {"name": "Sara", "age": 22, "gender": "Female"}
    await store.save(u2)

    recorded_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        recorded_paths.append(request.url.path)
        if request.url.path.endswith("/discovery"):
            raise httpx.ConnectError("Backend down", request=request)
        return httpx.Response(200, json={"success": True, "status": "VERIFIED"})

    api = BackendApiClient(
        "http://127.0.0.1:3001/api/v1",
        store,
        transport=httpx.MockTransport(handler),
    )

    count = await sync_all_sessions_to_backend(store, api)
    assert count == 2
    assert any(p.endswith("/verification/start") for p in recorded_paths)
    assert sum(1 for p in recorded_paths if p.endswith("/profile")) == 2
    assert sum(1 for p in recorded_paths if p.endswith("/profile/preferences")) == 2
    assert sum(1 for p in recorded_paths if p.endswith("/photos/privacy")) == 2

    # Even if /discovery returns ConnectError, _fetch_explore_profiles falls back to SQLite sessions
    profs_for_811 = await _fetch_explore_profiles(u1, api, store=store)
    assert [p["name"] for p in profs_for_811] == ["Sara"]

    await api.close()
    await store.close()


@pytest.mark.asyncio
async def test_send_interest_notifies_recipient_and_accept_notifies_sender() -> None:
    store = SessionStore(":memory:")
    await store.init()

    sender = await store.get(901)
    sender.access_token = "tok-901"
    sender.user_id = "usr-tg-901"
    sender.verification_status = "VERIFIED"
    sender.user_state = STATE_PROFILE_COMPLETE
    sender.has_profile = True
    sender.photo_visibility = "PRIVATE"
    sender.photo_file_id = "tg-dawit-photo"
    sender.profile_draft = {
        "name": "Dawit",
        "age": 27,
        "gender": "Male",
        "location": "Addis Ababa",
        "bio": "Looking for a genuine match",
    }
    sender.discovery_profiles = [
        {
            "userId": "usr-tg-902",
            "telegramId": "902",
            "name": "Sara",
            "age": 24,
            "gender": "Female",
        }
    ]
    await store.save(sender)

    recipient = await store.get(902)
    recipient.access_token = "tok-902"
    recipient.user_id = "usr-tg-902"
    recipient.verification_status = "VERIFIED"
    recipient.user_state = STATE_PROFILE_COMPLETE
    recipient.has_profile = True
    recipient.language = "en"
    recipient.profile_draft = {"name": "Sara", "age": 24, "gender": "Female", "location": "Addis Ababa"}
    await store.save(recipient)

    api = MagicMock(spec=BackendApiClient)
    api.telegram_init = AsyncMock(return_value={})
    api.save_profile = AsyncMock(return_value={})
    api.save_preferences = AsyncMock(return_value={})
    api.set_photo_privacy = AsyncMock(return_value={})
    api.verify_with_photo = AsyncMock(return_value={})
    api.create_connection_request = AsyncMock(
        return_value={
            "success": True,
            "request": {
                "id": "cr-901-902",
                "reference": "CR-901902",
                "senderId": "usr-tg-901",
                "receiverId": "usr-tg-902",
                "senderTelegramId": "901",
                "receiverTelegramId": "902",
                "senderName": "Dawit",
                "targetName": "Sara",
                "status": "PENDING",
            },
        }
    )
    api.get_incoming_connection_requests = AsyncMock(
        return_value=[
            {
                "id": "cr-901-902",
                "reference": "CR-901902",
                "senderId": "usr-tg-901",
                "receiverId": "usr-tg-902",
                "senderTelegramId": "901",
                "senderProfile": {
                    "userId": "usr-tg-901",
                    "firstName": "Dawit",
                    "age": 27,
                    "city": "Addis Ababa",
                    "photoVisibility": "PRIVATE",
                    "isPrivatePhoto": True,
                },
            }
        ]
    )
    api.respond_connection_request = AsyncMock(
        return_value={
            "success": True,
            "status": "ACCEPTED",
            "request": {
                "id": "cr-901-902",
                "reference": "CR-901902",
                "senderId": "usr-tg-901",
                "receiverId": "usr-tg-902",
                "senderTelegramId": "901",
                "receiverTelegramId": "902",
                "targetName": "Sara",
                "status": "ACCEPTED",
            },
        }
    )

    bot = MagicMock()
    bot.send_message = AsyncMock()
    bot.send_photo = AsyncMock()

    card_msg = MagicMock()
    card_msg.from_user = SimpleNamespace(id=901, username="dawit", first_name="Dawit")
    card_msg.chat = SimpleNamespace(id=901)
    card_msg.reply_markup = flow_matches_keyboard(
        0, 1, viewer_verified=True, target_user_id="usr-tg-902"
    )
    card_msg.edit_reply_markup = AsyncMock()
    card_msg.answer = AsyncMock(return_value=card_msg)

    cb_like = MagicMock()
    cb_like.from_user = card_msg.from_user
    cb_like.bot = bot
    cb_like.data = "flow:like:usr-tg-902"
    cb_like.message = card_msg
    cb_like.answer = AsyncMock()

    await cb_flow_like(cb_like, store, api)

    # 1. Backend connection request was created & recipient got Telegram notification WITH sender's photo
    api.create_connection_request.assert_awaited_once()
    assert api.create_connection_request.await_args.args[0].telegram_id == 901
    assert api.create_connection_request.await_args.args[1] == "usr-tg-902"
    bot.send_photo.assert_awaited_once()
    notify_kwargs = bot.send_photo.await_args.kwargs
    assert notify_kwargs["chat_id"] == 902
    assert notify_kwargs["photo"] == "tg-dawit-photo"
    assert "Dawit" in notify_kwargs["caption"]
    assert "CR-901902" in notify_kwargs["caption"]
    recipient_cbs = [
        b.callback_data for row in notify_kwargs["reply_markup"].inline_keyboard for b in row
    ]
    assert "conn:view:cr-901-902:901" in recipient_cbs
    assert "conn:accept:cr-901-902:901" in recipient_cbs
    assert "conn:decline:cr-901-902:901" in recipient_cbs

    # Sending interest implicitly permitted recipient (902) to view sender's photo
    sender_after = await store.get(901)
    assert 902 in sender_after.photo_allowed_tg_ids

    # Sender's card was updated in-place to "Interest Sent 💖"
    card_msg.edit_reply_markup.assert_awaited_once()
    updated_cbs = [
        b.callback_data
        for row in card_msg.edit_reply_markup.await_args.kwargs["reply_markup"].inline_keyboard
        for b in row
    ]
    assert "flow:noop" in updated_cbs
    assert "flow:like:usr-tg-902" not in updated_cbs

    # 2. Recipient clicks "View Profile" -> sees sender profile WITH sender's unlocked photo
    rec_msg = MagicMock()
    rec_msg.photo = None
    rec_msg.answer = AsyncMock(return_value=rec_msg)
    rec_msg.answer_photo = AsyncMock(return_value=rec_msg)
    cb_view = MagicMock()
    cb_view.from_user = SimpleNamespace(id=902, username="sara", first_name="Sara")
    cb_view.bot = bot
    cb_view.data = "conn:view:cr-901-902:901"
    cb_view.message = rec_msg
    cb_view.answer = AsyncMock()
    await cb_conn_view_requester(cb_view, store, api)
    rec_msg.answer_photo.assert_awaited_once()
    view_kwargs = rec_msg.answer_photo.await_args.kwargs
    assert view_kwargs["photo"] == "tg-dawit-photo"
    assert view_kwargs["has_spoiler"] is False
    assert "Dawit" in view_kwargs["caption"]

    # 3. Recipient clicks "Accept" -> sender gets Telegram notification with payment button
    bot.send_message.reset_mock()
    cb_accept = MagicMock()
    cb_accept.from_user = SimpleNamespace(id=902, username="sara", first_name="Sara")
    cb_accept.bot = bot
    cb_accept.data = "conn:accept:cr-901-902:901"
    cb_accept.message = rec_msg
    cb_accept.answer = AsyncMock()
    await cb_conn_accept(cb_accept, store, api)

    api.respond_connection_request.assert_awaited_once_with(recipient, "cr-901-902", "ACCEPT")
    bot.send_message.assert_awaited_once()
    accept_kwargs = bot.send_message.await_args.kwargs
    assert accept_kwargs["chat_id"] == 901
    assert "Sara" in accept_kwargs["text"]
    pay_cbs = [
        b.callback_data for row in accept_kwargs["reply_markup"].inline_keyboard for b in row
    ]
    assert "conn:pay:cr-901-902" in pay_cbs

    await store.close()


@pytest.mark.asyncio
async def test_send_interest_offline_fallback_and_discovery_conn_request_notify() -> None:
    store = SessionStore(":memory:")
    await store.init()

    sender = await store.get(951)
    sender.access_token = "tok-951"
    sender.user_id = "usr-951"
    sender.verification_status = "VERIFIED"
    sender.user_state = STATE_PROFILE_COMPLETE
    sender.has_profile = True
    sender.profile_draft = {"name": "Abebe", "age": 28, "gender": "Male", "location": "Adama"}
    await store.save(sender)

    recipient = await store.get(952)
    recipient.access_token = "tok-952"
    recipient.user_id = "usr-952"
    recipient.verification_status = "VERIFIED"
    recipient.user_state = STATE_PROFILE_COMPLETE
    recipient.has_profile = True
    recipient.language = "am"
    recipient.profile_draft = {"name": "Tigist", "age": 25, "gender": "Female", "location": "Adama"}
    await store.save(recipient)

    api = MagicMock(spec=BackendApiClient)
    api.save_profile = AsyncMock(return_value={})
    api.save_preferences = AsyncMock(return_value={})
    api.set_photo_privacy = AsyncMock(return_value={})
    api.verify_with_photo = AsyncMock(return_value={})
    api.create_connection_request = AsyncMock(
        side_effect=ApiError("Backend offline", status_code=503, code="BACKEND_UNAVAILABLE")
    )

    bot = MagicMock()
    bot.send_message = AsyncMock()

    msg = MagicMock()
    msg.answer = AsyncMock(return_value=msg)
    msg.edit_reply_markup = AsyncMock()
    cb_like = MagicMock()
    cb_like.from_user = SimpleNamespace(id=951, username="abebe", first_name="Abebe")
    cb_like.bot = bot
    cb_like.data = "flow:like:usr-952"
    cb_like.message = msg
    cb_like.answer = AsyncMock()

    # Even when backend is unavailable, store lookup resolves usr-952 -> tg 952 and notifies in Amharic
    await cb_flow_like(cb_like, store, api)
    bot.send_message.assert_awaited_once()
    am_kwargs = bot.send_message.await_args.kwargs
    assert am_kwargs["chat_id"] == 952
    assert "Abebe" in am_kwargs["text"]
    assert "ፍላጎት" in am_kwargs["text"]

    # Also test discovery.py cb_conn_request notifies the recipient when backend succeeds
    bot.send_message.reset_mock()
    api.create_connection_request = AsyncMock(
        return_value={
            "success": True,
            "request": {
                "id": "cr-951-952",
                "reference": "CR-951952",
                "senderId": "usr-951",
                "receiverId": "usr-952",
                "receiverTelegramId": "952",
                "senderName": "Abebe",
                "targetName": "Tigist",
                "status": "PENDING",
            },
        }
    )
    cb_req = MagicMock()
    cb_req.from_user = SimpleNamespace(id=951, username="abebe", first_name="Abebe")
    cb_req.bot = bot
    cb_req.data = "conn:req:usr-952"
    cb_req.message = msg
    cb_req.answer = AsyncMock()
    await cb_conn_request(cb_req, store, api)
    bot.send_message.assert_awaited_once()
    assert bot.send_message.await_args.kwargs["chat_id"] == 952

    await store.close()


@pytest.mark.asyncio
async def test_photo_permission_request_keeps_requester_private_photo_private() -> None:
    store = SessionStore(":memory:")
    await store.init()

    requester = await store.get(981)
    requester.access_token = "tok-981"
    requester.user_id = "usr-981"
    requester.verification_status = "VERIFIED"
    requester.user_state = STATE_PROFILE_COMPLETE
    requester.has_profile = True
    requester.photo_visibility = "PRIVATE"
    requester.photo_file_id = "tg-requester-private-photo"
    requester.profile_draft = {"name": "Dawit", "age": 27, "gender": "Male", "location": "Addis Ababa"}
    await store.save(requester)

    owner = await store.get(982)
    owner.access_token = "tok-982"
    owner.user_id = "usr-982"
    owner.verification_status = "VERIFIED"
    owner.user_state = STATE_PROFILE_COMPLETE
    owner.has_profile = True
    owner.photo_visibility = "PRIVATE"
    owner.photo_file_id = "tg-owner-private-photo"
    owner.profile_draft = {"name": "Sara", "age": 24, "gender": "Female", "location": "Addis Ababa"}
    await store.save(owner)

    api = MagicMock(spec=BackendApiClient)
    api.request_photo_permission = AsyncMock(
        return_value={"permission": {"id": "pp-981-982", "ownerTelegramId": "982"}}
    )
    api.get_discovery = AsyncMock(side_effect=RuntimeError("offline"))

    bot = MagicMock()
    bot.send_message = AsyncMock()
    bot.send_photo = AsyncMock()

    msg = MagicMock()
    msg.answer = AsyncMock(return_value=msg)
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=981, username="dawit", first_name="Dawit")
    cb.bot = bot
    cb.data = "flow:photo_perm:req:usr-982"
    cb.message = msg
    cb.answer = AsyncMock()

    await cb_flow_photo_perm_request(cb, store, api)

    # Owner gets the request, but NOT the requester's private photo
    bot.send_photo.assert_not_awaited()
    bot.send_message.assert_awaited()
    req_kwargs = bot.send_message.await_args.kwargs
    assert req_kwargs["chat_id"] == 982
    assert "Dawit" in req_kwargs["text"]

    # Asking to see a photo does not share the requester's own private photo
    requester_after = await store.get(981)
    assert 982 not in requester_after.photo_allowed_tg_ids
    assert "usr-982" not in requester_after.photo_allowed_user_ids

    owner_explore = await _fetch_explore_profiles(owner, api, store=store)
    assert all(p.get("photo_file_id") != "tg-requester-private-photo" or p.get("isPrivatePhoto") for p in owner_explore)

    # A public photo is still shown with the request
    requester_after.photo_visibility = "PUBLIC"
    await store.save(requester_after)
    bot.send_message.reset_mock()
    api.request_photo_permission = AsyncMock(
        return_value={"permission": {"id": "pp-981-982b", "ownerTelegramId": "982"}}
    )
    await cb_flow_photo_perm_request(cb, store, api)
    bot.send_photo.assert_awaited_once()
    assert bot.send_photo.await_args.kwargs["photo"] == "tg-requester-private-photo"

    await store.close()


@pytest.mark.asyncio
async def test_cancel_pay_and_nav_menu_stay_on_new_flow_main_menu() -> None:
    store = SessionStore(":memory:")
    await store.init()

    sess = await store.get(991)
    sess.language = "am"
    sess.verification_status = "VERIFIED"
    sess.user_state = STATE_PROFILE_COMPLETE
    sess.profile_draft = {"name": "Dawit", "age": 27, "location": "Addis Ababa"}
    await store.save(sess)

    msg = MagicMock()
    msg.answer = AsyncMock(return_value=msg)

    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=991, username="dawit", first_name="Dawit")
    cb.data = "conn:cancel_pay:cr-123"
    cb.message = msg
    cb.answer = AsyncMock()

    await cb_conn_cancel_pay(cb, store)
    cancel_cbs = [
        b.callback_data for row in msg.answer.call_args.kwargs["reply_markup"].inline_keyboard for b in row
    ]
    assert cancel_cbs == ["flow:home"]
    assert "ክፍያው ተሰርዟል" in msg.answer.call_args[0][0]

    # Even if nav:menu or nav:cancel is invoked, it renders the new flow main menu (not old hub)
    fsm_storage = MemoryStorage()
    state = FSMContext(storage=fsm_storage, key=StorageKey(bot_id=1, chat_id=991, user_id=991))
    api = MagicMock(spec=BackendApiClient)
    settings = Settings()

    msg.answer.reset_mock()
    cb_nav = MagicMock()
    cb_nav.from_user = cb.from_user
    cb_nav.data = "nav:menu"
    cb_nav.message = msg
    cb_nav.answer = AsyncMock()
    await cb_menu(cb_nav, state, store, api, settings)
    menu_cbs = [
        b.callback_data for row in msg.answer.call_args.kwargs["reply_markup"].inline_keyboard for b in row
    ]
    assert "flow:matches" in menu_cbs
    assert "flow:explore" in menu_cbs
    assert "nav:discover" not in menu_cbs

    msg.answer.reset_mock()
    cb_nav.data = "nav:cancel"
    await cb_cancel(cb_nav, state, store, settings)
    cancel_menu_cbs = [
        b.callback_data for row in msg.answer.call_args.kwargs["reply_markup"].inline_keyboard for b in row
    ]
    assert "flow:matches" in cancel_menu_cbs

    await store.close()


def test_verified_menu_button_opens_status_not_reupload():
    menu = flow_main_menu_keyboard(is_verified=True)
    btns = {b.text: b.callback_data for row in menu.inline_keyboard for b in row}
    assert btns["Verified"] == "verify:status"
    assert "flow:step:verify" not in btns.values()
    assert [b.callback_data for b in menu.inline_keyboard[1]] == ["nav:chats", "nav:notifications"]
    assert [b.callback_data for b in menu.inline_keyboard[2]] == ["nav:posts", "nav:games"]
    assert [b.callback_data for b in menu.inline_keyboard[3]] == ["flow:edit_profile", "flow:settings"]


@pytest.mark.asyncio
async def test_settings_submenu_has_all_buttons():
    from app.handlers.flow import cb_home_settings

    store = SessionStore(":memory:")
    await store.init()
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=601, username="x", first_name="X")
    cb.data = "flow:settings"
    cb.message = MagicMock()
    cb.message.answer = AsyncMock(return_value=cb.message)
    cb.answer = AsyncMock()
    await cb_home_settings(cb, store)
    markup = cb.message.answer.call_args.kwargs["reply_markup"]
    cbs = [b.callback_data for row in markup.inline_keyboard for b in row]
    assert cbs == ["flow:help", "flow:terms_view", "flow:lang_menu", "nav:settings", "flow:delete_prompt", "flow:home"]
    await store.close()


@pytest.mark.asyncio
async def test_verify_status_for_verified_user_shows_only_home():
    from app.handlers import verification

    store = SessionStore(":memory:")
    await store.init()
    sess = await store.get(602)
    sess.access_token = "tok"
    sess.verification_status = "VERIFIED"
    await store.save(sess)
    api = MagicMock(spec=BackendApiClient)
    api.get_verification_status = AsyncMock(return_value={"status": "VERIFIED"})
    api.get_me = AsyncMock(return_value={})
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=602, username="x", first_name="X")
    cb.data = "verify:status"
    cb.message = MagicMock()
    cb.message.answer = AsyncMock(return_value=cb.message)
    cb.answer = AsyncMock()
    with patch.object(verification, "ensure_user_ready", AsyncMock(return_value=sess)):
        await verification.cb_check_verification_status(cb, MagicMock(), store, api)
    assert "Fayda Identity Verified" in cb.message.answer.call_args.args[0]
    markup = cb.message.answer.call_args.kwargs["reply_markup"]
    assert [b.callback_data for row in markup.inline_keyboard for b in row] == ["flow:home"]
    await store.close()


def test_old_main_menus_are_gone():
    import pathlib

    app_dir = pathlib.Path(__file__).resolve().parent.parent / "app"
    for path in app_dir.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "main_menu_inline_keyboard" not in text, path
        assert "standard_main_menu_keyboard" not in text, path
