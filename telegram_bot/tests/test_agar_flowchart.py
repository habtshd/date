"""Comprehensive tests verifying the exact Agar dating bot flowchart & rules."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from app.api_client import BackendApiClient
from app.bot import create_dispatcher, register_bot_commands
from app.config import Settings
from app.constants import (
    BOT_COMMANDS,
    STATE_NEW,
    STATE_PROFILE_COMPLETE,
    STATE_VERIFIED,
)
from app.formatters import format_profile_card
from app.handlers.flow import (
    cb_bio_next,
    cb_bio_skip,
    cb_choose_language,
    cb_explore_to_verify,
    cb_menu_edit_profile,
    cb_menu_explore,
    cb_menu_matches,
    cb_pref_age,
    cb_pref_goal,
    cb_pref_location,
    cb_pref_physical,
    cb_pref_religion,
    cb_pref_sensitive,
    cb_pref_sensitive_open,
    cb_pref_work_money,
    cb_prof_age,
    cb_prof_body,
    cb_prof_gender,
    cb_prof_goal,
    cb_prof_height,
    cb_prof_location,
    cb_prof_name_skip,
    cb_prof_religion,
    cb_prof_salary,
    cb_prof_skin,
    cb_prof_work,
    cb_terms_agree,
    cb_terms_disagree,
    cb_verify_skip,
    cmd_start,
    msg_bio_text,
    msg_prof_age,
    msg_prof_name,
    msg_prof_work,
    msg_verify_photo,
)
from app.matching import (
    candidate_matches_preferences,
    find_top_matches,
    get_explore_profiles,
    sanitize_profile_for_viewer,
)
from app.states import FlowStates
from app.storage import SessionStore, UserSession


def _make_message(user_id: int = 1001, text: str = "", first_name: str = "Abebe"):
    sent_messages: list[SimpleNamespace] = []

    async def _answer(content: str, **kwargs):
        msg = SimpleNamespace(
            text=content,
            reply_markup=kwargs.get("reply_markup"),
            photo=None,
            delete=AsyncMock(return_value=True),
        )
        sent_messages.append(msg)
        return msg

    async def _answer_photo(photo: str, caption: str = "", **kwargs):
        msg = SimpleNamespace(
            text=caption,
            photo=photo,
            reply_markup=kwargs.get("reply_markup"),
            delete=AsyncMock(return_value=True),
        )
        sent_messages.append(msg)
        return msg

    msg = SimpleNamespace(
        from_user=SimpleNamespace(id=user_id, first_name=first_name, username="abebe"),
        text=text,
        photo=None,
        document=None,
        answer=AsyncMock(side_effect=_answer),
        answer_photo=AsyncMock(side_effect=_answer_photo),
        edit_text=AsyncMock(side_effect=_answer),
        sent=sent_messages,
    )
    return msg


def _make_callback(data: str, user_id: int = 1001, first_name: str = "Abebe"):
    msg = _make_message(user_id=user_id, first_name=first_name)
    return SimpleNamespace(
        data=data,
        from_user=msg.from_user,
        message=msg,
        answer=AsyncMock(),
    )


def _make_fsm(user_id: int = 1001) -> FSMContext:
    storage = MemoryStorage()
    return FSMContext(storage=storage, key=StorageKey(bot_id=1, chat_id=user_id, user_id=user_id))


def _offline_api(store: SessionStore) -> BackendApiClient:
    def _fail(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline test mode")

    return BackendApiClient(
        "http://test.local/api/v1",
        store,
        transport=httpx.MockTransport(_fail),
    )


# ------------------------------------------------------------------
# 1. Exact 5 Commands Only
# ------------------------------------------------------------------

@pytest.mark.asyncio
async def test_only_five_commands_registered():
    bot = SimpleNamespace(set_my_commands=AsyncMock())
    await register_bot_commands(bot)
    bot.set_my_commands.assert_awaited_once()
    cmds = [c.command for c in bot.set_my_commands.call_args.args[0]]
    assert cmds == ["start", "explore", "verify", "terms", "help"]
    assert len(BOT_COMMANDS) == 5


@pytest.mark.asyncio
async def test_dispatcher_has_no_extra_commands():
    store = SessionStore(":memory:")
    await store.init()
    api = _offline_api(store)
    settings = Settings(bot_token="test", congrats_delete_seconds=0.0)
    dp = create_dispatcher(settings, store, api)
    assert len(dp.sub_routers) == 1
    assert dp.sub_routers[0].name == "agar_flow"
    await api.close()
    await store.close()


# ------------------------------------------------------------------
# 2. Full Verified Onboarding Flow (Start -> Explore -> Verify -> Profile
#    -> Preferences -> Verified? -> Terms -> Bio -> Congrats (auto-delete)
#    -> Main Menu)
# ------------------------------------------------------------------

@pytest.mark.asyncio
async def test_full_verified_onboarding_flow():
    store = SessionStore(":memory:")
    await store.init()
    api = _offline_api(store)
    settings = Settings(bot_token="test", congrats_delete_seconds=0.0)
    fsm = _make_fsm(1001)

    # Seed another user so Explore & Matches have data
    other = UserSession(
        telegram_id=2002,
        is_verified=True,
        state=STATE_PROFILE_COMPLETE,
        verification_photo_file_id="file_other_photo",
        profile={
            "name": "Hana",
            "age": 24,
            "gender": "Female",
            "religion": "Orthodox",
            "work_status": "Has work",
            "work": "Architect",
            "salary": 30000,
            "location": "Addis Ababa",
            "skin": "Light",
            "height": 1.65,
            "body": "Skinny",
            "goal": "Marriage",
            "bio": "Love coffee",
            "sensitive_status": "Virgin",
        },
    )
    await store.save(other)

    # 1. /start -> Welcome + Language
    m = _make_message(1001, "/start")
    await cmd_start(m, fsm, store, api)
    assert await fsm.get_state() == FlowStates.choosing_language
    assert "Welcome to Agar" in m.sent[-1].text

    # 2. Choose language -> Explore (top 5, locked)
    cb = _make_callback("lang:en", 1001)
    await cb_choose_language(cb, fsm, store, api)
    assert await fsm.get_state() == FlowStates.exploring_onboarding
    assert "Photo Locked" in cb.message.sent[-1].text
    assert "Virgin" not in cb.message.sent[-1].text  # Private never shown!

    # 3. Explore -> Verify (upload photo -> Verified)
    cb_v = _make_callback("flow:verify", 1001)
    await cb_explore_to_verify(cb_v, fsm, store)
    assert await fsm.get_state() == FlowStates.verifying_photo

    # Upload photo
    photo_msg = _make_message(1001)
    photo_msg.photo = [SimpleNamespace(file_id="my_photo_123")]
    fake_bot = SimpleNamespace(
        get_file=AsyncMock(return_value=SimpleNamespace(file_path="p.jpg")),
        download_file=AsyncMock(return_value=SimpleNamespace(read=lambda: b"imgbytes")),
    )
    await msg_verify_photo(photo_msg, fsm, fake_bot, store, api)
    sess = await store.get(1001)
    assert sess.is_verified is True
    assert sess.state == STATE_VERIFIED
    assert await fsm.get_state() == FlowStates.profile_name

    # 4. Profile questions
    await msg_prof_name(_make_message(1001, "Dawit"), fsm, store)
    assert await fsm.get_state() == FlowStates.profile_age

    # Hard 18+ age check rejects under 18
    under_msg = _make_message(1001, "17")
    await msg_prof_age(under_msg, fsm, store)
    assert await fsm.get_state() == FlowStates.profile_age
    assert "18+ Only" in under_msg.sent[-1].text

    # Valid age 27 advances
    await msg_prof_age(_make_message(1001, "27"), fsm, store)
    assert await fsm.get_state() == FlowStates.profile_gender

    await cb_prof_gender(_make_callback("prof:gender:Male", 1001), fsm, store)
    assert await fsm.get_state() == FlowStates.profile_religion

    await cb_prof_religion(_make_callback("prof:religion:Orthodox", 1001), fsm, store)
    assert await fsm.get_state() == FlowStates.profile_work

    await msg_prof_work(_make_message(1001, "Software Engineer"), fsm, store)
    assert await fsm.get_state() == FlowStates.profile_salary

    await cb_prof_salary(_make_callback("prof:salary:25000", 1001), fsm, store)
    assert await fsm.get_state() == FlowStates.profile_location

    await cb_prof_location(_make_callback("prof:location:Addis Ababa", 1001), fsm, store)
    assert await fsm.get_state() == FlowStates.profile_skin

    await cb_prof_skin(_make_callback("prof:skin:Intermediate", 1001), fsm, store)
    assert await fsm.get_state() == FlowStates.profile_height

    await cb_prof_height(_make_callback("prof:height:1.8", 1001), fsm, store)
    assert await fsm.get_state() == FlowStates.profile_body

    await cb_prof_body(_make_callback("prof:body:Average", 1001), fsm, store)
    assert await fsm.get_state() == FlowStates.profile_goal

    await cb_prof_goal(_make_callback("prof:goal:Marriage", 1001), fsm, store, api)
    assert await fsm.get_state() == FlowStates.pref_age

    # 5. Match preferences (6 screens)
    await cb_pref_age(_make_callback("pref:age:pick:Under my age", 1001), fsm, store)
    await cb_pref_age(_make_callback("pref:age:next", 1001), fsm, store)
    assert await fsm.get_state() == FlowStates.pref_physical

    await cb_pref_physical(_make_callback("pref:physical:toggle:Shorter than me", 1001), fsm, store)
    await cb_pref_physical(_make_callback("pref:physical:next", 1001), fsm, store)
    assert await fsm.get_state() == FlowStates.pref_work_money

    await cb_pref_work_money(_make_callback("pref:work:toggle:Has work", 1001), fsm, store)
    await cb_pref_work_money(_make_callback("pref:work:next", 1001), fsm, store)
    assert await fsm.get_state() == FlowStates.pref_location

    await cb_pref_location(_make_callback("pref:location:toggle:Addis Ababa", 1001), fsm, store)
    await cb_pref_location(_make_callback("pref:location:next", 1001), fsm, store)
    assert await fsm.get_state() == FlowStates.pref_goal

    await cb_pref_goal(_make_callback("pref:goal:toggle:Marriage", 1001), fsm, store)
    await cb_pref_goal(_make_callback("pref:goal:next", 1001), fsm, store)
    assert await fsm.get_state() == FlowStates.pref_religion

    # Screen 6 -> Done -> Verified? check -> Terms
    await cb_pref_religion(_make_callback("pref:religion:toggle:Orthodox", 1001), fsm, store, api)
    done_cb = _make_callback("pref:religion:done", 1001)
    await cb_pref_religion(done_cb, fsm, store, api)
    assert await fsm.get_state() == FlowStates.terms
    assert "Verified" in done_cb.message.sent[-1].text
    assert "photos unlocked" in done_cb.message.sent[-1].text

    # 6. Terms Agree -> Bio
    terms_cb = _make_callback("terms:agree", 1001)
    await cb_terms_agree(terms_cb, fsm, store, api)
    assert await fsm.get_state() == FlowStates.bio

    # 7. Bio text + Next -> Congrats (auto-deleted) -> Main menu
    await msg_bio_text(_make_message(1001, "Serious and kind"), fsm, store)
    bio_cb = _make_callback("bio:next", 1001)
    await cb_bio_next(bio_cb, fsm, store, api, settings)
    assert await fsm.get_state() is None
    assert len(bio_cb.message.sent) == 2
    congrats_msg, menu_msg = bio_cb.message.sent[0], bio_cb.message.sent[1]
    assert "Congratulations" in congrats_msg.text
    congrats_msg.delete.assert_awaited_once()
    assert "Main Menu" in menu_msg.text
    assert "Verified" in menu_msg.text

    sess = await store.get(1001)
    assert sess.state == STATE_PROFILE_COMPLETE
    assert sess.profile["bio"] == "Serious and kind"

    # 8. Main menu -> Matches (Top 5) unlocks photo for Verified viewer
    match_cb = _make_callback("menu:matches", 1001)
    await cb_menu_matches(match_cb, fsm, store, api)
    assert len(match_cb.message.sent) == 1
    assert match_cb.message.sent[0].photo == "file_other_photo"
    assert "Hana" in match_cb.message.sent[0].text
    assert "Virgin" not in match_cb.message.sent[0].text

    # 9. Main menu -> Edit Profile restarts profile screens
    edit_cb = _make_callback("menu:edit_profile", 1001)
    await cb_menu_edit_profile(edit_cb, fsm, store)
    assert await fsm.get_state() == FlowStates.profile_name

    await api.close()
    await store.close()


# ------------------------------------------------------------------
# 3. Unverified Path + Terms Disagree -> Home + Terms Required Before Bio
# ------------------------------------------------------------------

@pytest.mark.asyncio
async def test_unverified_path_and_terms_disagree():
    store = SessionStore(":memory:")
    await store.init()
    api = _offline_api(store)
    settings = Settings(bot_token="test", congrats_delete_seconds=0.0)
    fsm = _make_fsm(3003)

    # Start -> skip explore -> skip verify (stays Unverified)
    await cmd_start(_make_message(3003, "/start"), fsm, store, api)
    await cb_choose_language(_make_callback("lang:en", 3003), fsm, store, api)
    await cb_explore_to_verify(_make_callback("flow:skip_explore", 3003), fsm, store)
    await cb_verify_skip(_make_callback("verify:skip", 3003), fsm, store)

    sess = await store.get(3003)
    assert sess.is_verified is False
    assert sess.state == STATE_NEW

    # Skip profile fields except Age 18+
    await cb_prof_name_skip(_make_callback("prof:name:skip", 3003), fsm)
    await cb_prof_age(_make_callback("prof:age:22", 3003), fsm, store)
    await cb_prof_gender(_make_callback("prof:gender:skip", 3003), fsm, store)
    await cb_prof_religion(_make_callback("prof:religion:skip", 3003), fsm, store)
    await cb_prof_work(_make_callback("prof:work:skip", 3003), fsm, store)
    await cb_prof_salary(_make_callback("prof:salary:skip", 3003), fsm, store)
    await cb_prof_location(_make_callback("prof:location:skip", 3003), fsm, store)
    await cb_prof_skin(_make_callback("prof:skin:skip", 3003), fsm, store)
    await cb_prof_height(_make_callback("prof:height:skip", 3003), fsm, store)
    await cb_prof_body(_make_callback("prof:body:skip", 3003), fsm, store)
    await cb_prof_goal(_make_callback("prof:goal:skip", 3003), fsm, store, api)

    # Skip all 6 preferences
    await cb_pref_age(_make_callback("pref:age:skip", 3003), fsm, store)
    await cb_pref_physical(_make_callback("pref:physical:skip", 3003), fsm, store)
    await cb_pref_work_money(_make_callback("pref:work:skip", 3003), fsm, store)
    await cb_pref_location(_make_callback("pref:location:skip", 3003), fsm, store)
    await cb_pref_goal(_make_callback("pref:goal:skip", 3003), fsm, store)
    rel_cb = _make_callback("pref:religion:skip", 3003)
    await cb_pref_religion(rel_cb, fsm, store, api)

    # Verified? check shows Unverified label & locked photos before Terms
    assert await fsm.get_state() == FlowStates.terms
    assert "Unverified" in rel_cb.message.sent[-1].text
    assert "Photos locked" in rel_cb.message.sent[-1].text

    # Disagree on Terms -> goes straight to Main Menu (home), NOT Bio!
    disagree_cb = _make_callback("terms:disagree", 3003)
    await cb_terms_disagree(disagree_cb, fsm, store)
    assert await fsm.get_state() is None
    assert "Main Menu" in disagree_cb.message.sent[-1].text
    assert "Unverified" in disagree_cb.message.sent[-1].text

    # Verify Terms required before Bio guard
    await fsm.set_state(FlowStates.bio)
    guard_cb = _make_callback("bio:skip", 3003)
    await cb_bio_skip(guard_cb, fsm, store, api, settings)
    assert await fsm.get_state() == FlowStates.terms

    # Now Agree -> Skip Bio -> Congrats -> Main Menu
    await cb_terms_agree(_make_callback("terms:agree", 3003), fsm, store, api)
    skip_bio_cb = _make_callback("bio:skip", 3003)
    await cb_bio_skip(skip_bio_cb, fsm, store, api, settings)
    assert (await store.get(3003)).state == STATE_PROFILE_COMPLETE
    skip_bio_cb.message.sent[0].delete.assert_awaited_once()

    await api.close()
    await store.close()


# ------------------------------------------------------------------
# 4. Matching Logic: OR within type, AND between types, Empty ignored,
#    18+ hard rule, Private Sensitive filter, Top 5 limit
# ------------------------------------------------------------------

def test_matching_or_within_and_between_empty_ignored_and_privacy():
    viewer = {
        "age": 26,
        "gender": "Male",
        "height": 1.75,
        "salary": 20000,
    }
    candidates = [
        # Under 18 -> MUST always be excluded
        {
            "user_id": "u_minor",
            "age": 17,
            "gender": "Female",
            "location": "Addis Ababa",
            "religion": "Orthodox",
            "goal": "Marriage",
            "skin": "Light",
            "height": 1.65,
            "body": "Skinny",
            "work_status": "Student",
            "salary": 5000,
            "sensitive_status": "Virgin",
            "is_verified": True,
            "photo_url": "https://example.com/minor.jpg",
        },
        # Matches Addis Ababa (OR) + Orthodox (OR) + Student (OR) + Light (OR)
        {
            "user_id": "u1",
            "name": "Sara",
            "age": 23,
            "gender": "Female",
            "location": "Addis Ababa",
            "religion": "Orthodox",
            "goal": "Marriage",
            "skin": "Light",
            "height": 1.68,
            "body": "Skinny",
            "work_status": "Student",
            "salary": 5000,
            "sensitive_status": "Virgin",
            "is_verified": True,
            "photo_url": "https://example.com/u1.jpg",
        },
        # Matches Hawassa (OR) + Protestant (OR) + Above my salary (OR) + Dark (OR)
        {
            "user_id": "u2",
            "name": "Meron",
            "age": 24,
            "gender": "Female",
            "location": "Hawassa",
            "religion": "Protestant",
            "goal": "Long term",
            "skin": "Dark",
            "height": 1.80,
            "body": "Average",
            "work_status": "Has work",
            "salary": 50000,
            "sensitive_status": "Not virgin",
            "is_verified": False,
            "photo_url": "https://example.com/u2.jpg",
        },
        # Fails Location (Jimma not in [Addis Ababa, Hawassa]) -> excluded by AND
        {
            "user_id": "u3",
            "name": "Tigist",
            "age": 24,
            "gender": "Female",
            "location": "Jimma",
            "religion": "Orthodox",
            "goal": "Marriage",
            "skin": "Light",
            "height": 1.65,
            "body": "Skinny",
            "work_status": "Student",
            "salary": 5000,
            "sensitive_status": "Virgin",
            "is_verified": True,
        },
    ]

    prefs = {
        "age": "Under my age",
        "physical": ["Light", "Taller than me"],      # OR within Physical
        "work_and_money": ["Student", "Above my salary"],  # OR within Work & Money
        "location": ["Addis Ababa", "Hawassa"],       # OR within Location
        "relationship_goal": [],                      # Empty type -> IGNORED!
        "religion": ["Orthodox", "Protestant"],       # OR within Religion
        "sensitive_enabled": False,                   # Off by default -> IGNORED!
        "sensitive": ["Virgin"],
    }

    # Unverified viewer -> photos locked, sensitive never shown
    matches_unverified = find_top_matches(
        "viewer-1", viewer, prefs, candidates, viewer_is_verified=False
    )
    assert [m["user_id"] for m in matches_unverified] == ["u1", "u2"]
    for m in matches_unverified:
        assert m["photos_locked"] is True
        assert m["photo_url"] == ""
        assert "sensitive_status" not in m
        assert "virgin" not in m

    # Enable sensitive filter privately -> only u1 (Virgin) matches, STILL never exposed!
    prefs_sensitive = {**prefs, "sensitive_enabled": True, "sensitive": ["Virgin"]}
    matches_verified = find_top_matches(
        "viewer-1", viewer, prefs_sensitive, candidates, viewer_is_verified=True
    )
    assert [m["user_id"] for m in matches_verified] == ["u1"]
    assert matches_verified[0]["photos_locked"] is False
    assert matches_verified[0]["photo_url"] == "https://example.com/u1.jpg"
    assert "sensitive_status" not in matches_verified[0]

    card = format_profile_card(
        matches_verified[0],
        index=0,
        total=1,
        title="Matches (Top 5)",
        viewer_is_verified=True,
    )
    assert "Virgin" not in card


def test_matches_capped_to_top_five():
    viewer = {"age": 25, "gender": "Male"}
    prefs = {"age": "Any"}
    candidates = [
        {
            "user_id": f"u{i}",
            "name": f"User {i}",
            "age": 20 + i,
            "gender": "Female",
            "is_verified": i % 2 == 0,
        }
        for i in range(8)
    ]
    top = find_top_matches("viewer", viewer, prefs, candidates, viewer_is_verified=True)
    assert len(top) == 5


def test_explore_excludes_under_18_and_locks_for_unverified():
    candidates = [
        {"user_id": "minor", "age": 16, "photo_url": "https://example.com/a.jpg"},
        {"user_id": "adult", "age": 22, "photo_url": "https://example.com/b.jpg", "sensitive_status": "Virgin"},
    ]
    locked = get_explore_profiles("me", candidates, viewer_is_verified=False, limit=5)
    assert len(locked) == 1
    assert locked[0]["user_id"] == "adult"
    assert locked[0]["photos_locked"] is True
    assert locked[0]["photo_url"] == ""
    assert "sensitive_status" not in locked[0]

    unlocked = get_explore_profiles("me", candidates, viewer_is_verified=True, limit=5)
    assert unlocked[0]["photos_locked"] is False
    assert unlocked[0]["photo_url"] == "https://example.com/b.jpg"


@pytest.mark.asyncio
async def test_optional_sensitive_screen_off_by_default():
    store = SessionStore(":memory:")
    await store.init()
    api = _offline_api(store)
    fsm = _make_fsm(4004)

    sess = await store.get(4004)
    assert sess.preferences["sensitive_enabled"] is False
    await fsm.set_state(FlowStates.pref_religion)

    await cb_pref_sensitive_open(_make_callback("pref:sensitive:open", 4004), fsm, store)
    assert await fsm.get_state() == FlowStates.pref_sensitive

    await cb_pref_sensitive(_make_callback("pref:sensitive:toggle:Virgin", 4004), fsm, store, api)
    await cb_pref_sensitive(_make_callback("pref:sensitive:self:Virgin", 4004), fsm, store, api)
    sess = await store.get(4004)
    assert sess.preferences["sensitive_enabled"] is True
    assert sess.preferences["sensitive"] == ["Virgin"]
    assert sess.profile["sensitive_status"] == "Virgin"

    done_cb = _make_callback("pref:sensitive:done", 4004)
    await cb_pref_sensitive(done_cb, fsm, store, api)
    assert await fsm.get_state() == FlowStates.terms

    await api.close()
    await store.close()
