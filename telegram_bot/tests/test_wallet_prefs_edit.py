"""Wallet coins, partner preferences with Skip, and single-field Edit Profile."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from app.api_client import ApiError, BackendApiClient
from app.handlers import flow
from app.handlers import wallet as wallet_mod
from app.keyboards import flow_main_menu_keyboard
from app.matching import find_top_matches
from app.receipt_verify import ReceiptDetails, VerificationResult, check_details
from app.states import OnboardingStates, PaymentStates
from app.storage import SessionStore

UID = 700


def _state() -> FSMContext:
    return FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=UID, user_id=UID))


def _msg(text: str = "") -> MagicMock:
    m = MagicMock()
    m.from_user = SimpleNamespace(id=UID, username="tester", first_name="Abebe")
    m.chat = SimpleNamespace(id=UID)
    m.text = text
    m.photo = None
    m.answer = AsyncMock(return_value=m)
    m.edit_text = AsyncMock(return_value=m)
    m.delete = AsyncMock()
    m.bot = MagicMock()
    return m


def _cb(data: str) -> MagicMock:
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=UID, username="tester", first_name="Abebe")
    cb.data = data
    cb.message = _msg()
    cb.answer = AsyncMock()
    return cb


def _texts(m: MagicMock) -> str:
    return "\n".join(str(c.args[0]) for c in m.answer.call_args_list if c.args)


def _cbs(m: MagicMock) -> list[str]:
    kb = m.answer.call_args.kwargs.get("reply_markup")
    return [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]


async def _store(**draft) -> SessionStore:
    store = SessionStore(":memory:")
    await store.init()
    s = await store.get(UID)
    s.language = "en"
    s.access_token = ""
    s.profile_draft.update({"name": "Abebe", "age": 27, "gender": "Male", "location": "Addis Ababa", **draft})
    await store.save(s)
    return store


# ── Edit profile ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_edit_profile_shows_field_menu_not_the_whole_form():
    store, state = await _store(), _state()
    cb = _cb("flow:edit_profile")
    await flow.cb_edit_profile(cb, state, store)
    cbs = _cbs(cb.message)
    for want in ("flow:ed:photo", "flow:ed:bio", "flow:ed:age", "flow:ed:city", "flow:ed:prefs"):
        assert want in cbs
    assert await state.get_state() is None  # the photo step is not started
    await store.close()


@pytest.mark.asyncio
async def test_edit_city_saves_only_city_and_returns_to_menu():
    store, state = await _store(religion="Orthodox"), _state()
    await flow.cb_edit_one_field(_cb("flow:ed:city"), state, store)
    assert await state.get_state() == OnboardingStates.waiting_for_location.state
    cb = _cb("flow:prof:loc:Adama")
    await flow.cb_prof_loc(cb, state, store, None)
    s = await store.get(UID)
    assert s.profile_draft["location"] == "Adama"
    assert s.profile_draft["religion"] == "Orthodox"
    assert await state.get_state() is None
    assert "Saved" in _texts(cb.message)
    assert "flow:ed:city" in _cbs(cb.message)  # back on the edit menu, not the skin question
    await store.close()


@pytest.mark.asyncio
async def test_edit_age_saves_and_returns_and_locked_age_is_refused():
    store, state = await _store(), _state()
    await flow.cb_edit_one_field(_cb("flow:ed:age"), state, store)
    cb = _cb("flow:prof:age:31")
    await flow.cb_prof_age(cb, state, store, None)
    assert (await store.get(UID)).profile_draft["age"] == 31
    assert "flow:ed:age" in _cbs(cb.message)

    with patch.object(flow, "_fayda_locked", return_value=True):
        locked = _cb("flow:ed:age")
        await flow.cb_edit_one_field(locked, state, store)
    assert locked.answer.call_args.kwargs.get("show_alert") is True
    assert await state.get_state() is None
    await store.close()


@pytest.mark.asyncio
async def test_edit_bio_returns_to_menu_without_congrats():
    store, state = await _store(bio="old"), _state()
    await flow.cb_edit_one_field(_cb("flow:ed:bio"), state, store)
    assert await state.get_state() == OnboardingStates.waiting_for_bio.state
    msg = _msg("I love coffee and hiking")
    api = MagicMock(spec=BackendApiClient)
    await flow.msg_bio(msg, state, store, api)
    assert (await store.get(UID)).profile_draft["bio"] == "I love coffee and hiking"
    assert "Saved" in _texts(msg)
    assert "Congratulations" not in _texts(msg)
    await store.close()


@pytest.mark.asyncio
async def test_edit_one_preference_from_submenu():
    store, state = await _store(), _state()
    menu = _cb("flow:ed:prefs")
    await flow.cb_edit_prefs_menu(menu, state, store)
    assert "flow:ed:pref:goal" in _cbs(menu.message)
    await flow.cb_edit_one_pref(_cb("flow:ed:pref:goal"), state, store)
    assert await state.get_state() == OnboardingStates.waiting_for_pref_goal.state
    await flow.cb_pref_toggle(_cb("flow:pref:goal:0"), state, store)
    nxt = _cb("flow:pref:goal_next")
    await flow.cb_pref_next(nxt, state, store, None)
    assert (await store.get(UID)).preferences_draft["goals"] == ["Marriage"]
    assert await state.get_state() is None
    assert "flow:ed:pref:goal" in _cbs(nxt.message)  # back on the preferences menu
    await store.close()


# ── Preferences after registration ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_preferences_one_per_screen_each_skippable_then_terms():
    store, state = await _store(), _state()
    start = _cb("flow:pref:start")
    await flow.cb_pref_start(start, state, store)
    order = [
        ("age", OnboardingStates.waiting_for_pref_location),
        ("location", OnboardingStates.waiting_for_pref_religion),
        ("religion", OnboardingStates.waiting_for_pref_goal),
        ("goal", OnboardingStates.waiting_for_pref_education),
    ]
    assert await state.get_state() == OnboardingStates.waiting_for_pref_age.state
    for step, next_state in order:
        cb = _cb(f"flow:pref:skip:{step}")
        await flow.cb_pref_skip(cb, state, store, None)
        assert await state.get_state() == next_state.state, step
        assert f"flow:pref:skip:{next_state.state.split('_')[-1]}" in _cbs(cb.message) or step == "goal"
    done = _cb("flow:pref:skip:education")
    await flow.cb_pref_skip(done, state, store, None)
    assert await state.get_state() == OnboardingStates.waiting_for_terms.state
    prefs = (await store.get(UID)).preferences_draft
    assert prefs["age_pref"] == "Any" and prefs["religions"] == [] and prefs["educations"] == []
    await store.close()


@pytest.mark.asyncio
async def test_age_range_pick_and_education_saved_in_payload():
    store, state = await _store(), _state()
    await flow.cb_pref_start(_cb("flow:pref:start"), state, store)
    await flow.cb_pref_age(_cb("flow:pref:age:25-30"), state, store, None)
    s = await store.get(UID)
    assert s.preferences_draft["age_pref"] == "25-30"
    s.preferences_draft["educations"] = ["Degree"]
    s.profile_draft["education"] = "Diploma"
    assert flow._build_preferences_payload(s)["educations"] == ["Degree"]
    assert flow._build_profile_payload(s)["education"] == "Diploma"
    await store.close()


@pytest.mark.asyncio
async def test_own_education_step_after_goal():
    store, state = await _store(), _state()
    await state.set_state(OnboardingStates.waiting_for_goal)
    goal = _cb("flow:prof:goal:Marriage")
    await flow.cb_prof_goal(goal, state, store)
    assert await state.get_state() == OnboardingStates.waiting_for_education.state
    edu = _cb("flow:prof:edu:2")
    await flow.cb_prof_education(edu, state, store, None)
    assert (await store.get(UID)).profile_draft["education"] == "Degree"
    assert "flow:pref:start" in _cbs(edu.message)
    await store.close()


def test_matching_uses_age_range_goal_and_education():
    viewer = {"age": 28, "gender": "Male"}
    cands = [
        {"user_id": "a", "age": 26, "gender": "Female", "goal": "Long term", "education": "Degree"},
        {"user_id": "b", "age": 40, "gender": "Female", "goal": "Marriage", "education": "Degree"},
        {"user_id": "c", "age": 27, "gender": "Female", "goal": "Friends", "education": "Degree"},
        {"user_id": "d", "age": 29, "gender": "Female", "goal": "Marriage", "education": "High school"},
        {"user_id": "e", "age": 30, "gender": "Female", "goal": "Marriage"},  # no education yet
    ]
    prefs = {"age_pref": "25-30", "goals": ["Marriage"], "educations": ["Degree"]}
    got = {str(p.get("user_id") or p.get("userId") or p.get("id")) for p in find_top_matches(viewer, prefs, cands, viewer_is_verified=True)}
    assert got == {"a", "e"}


# ── Wallet ───────────────────────────────────────────────────────────────────


def test_main_menu_has_wallet_button():
    cbs = [b.callback_data for row in flow_main_menu_keyboard(is_verified=True).inline_keyboard for b in row]
    assert "wallet:open" in cbs


def test_receipt_amount_must_match_topup_package():
    d = ReceiptDetails(source="telebirr", reference="FT1", receiver_account="0901779055", amount=50.0)
    assert check_details(d, expected_amount=50).verified
    assert not check_details(d).verified  # 150 ETB connection fee by default
    assert not check_details(d, expected_amount=100).verified


@pytest.mark.asyncio
async def test_topup_flow_verifies_exact_amount_then_adds_coins():
    store, state = await _store(), _state()
    tap = _cb("wallet:topup:50")
    await wallet_mod.cb_wallet_topup(tap, state, store)
    assert await state.get_state() == PaymentStates.waiting_for_topup_receipt.state
    assert "50 ETB" in _texts(tap.message)

    api = MagicMock(spec=BackendApiClient)

    async def fake_topup(session, *, amount_etb, reference, receipt_bank=None):
        session.coins = 100
        return {"added": 100, "wallet": {"balance": 100}}

    api.topup_wallet = AsyncMock(side_effect=fake_topup)
    ok = VerificationResult(True, "ok", ReceiptDetails("telebirr", "FT9", "0901779055", 50.0), {"bank": "Telebirr"})
    msg = _msg("FT9")
    with patch.object(wallet_mod, "verify_receipt", AsyncMock(return_value=ok)) as vr:
        session = await store.get(UID)
        await wallet_mod._verify_then_credit(msg, state, store, api, session, None, typed_reference="FT9")
    assert vr.call_args.kwargs["expected_amount"] == 50
    api.topup_wallet.assert_awaited_once()
    assert api.topup_wallet.call_args.kwargs["amount_etb"] == 50
    assert "100 coins added" in _texts(msg)
    assert await state.get_state() is None
    await store.close()


@pytest.mark.asyncio
async def test_topup_receipt_not_verified_adds_nothing():
    store, state = await _store(), _state()
    await wallet_mod.cb_wallet_topup(_cb("wallet:topup:100"), state, store)
    api = MagicMock(spec=BackendApiClient)
    api.topup_wallet = AsyncMock()
    bad = VerificationResult(False, "The amount paid is 50.00 ETB, but the fee is exactly 100 ETB.")
    msg = _msg("FT8")
    with patch.object(wallet_mod, "verify_receipt", AsyncMock(return_value=bad)):
        await wallet_mod._verify_then_credit(msg, state, store, api, await store.get(UID), None, typed_reference="FT8")
    api.topup_wallet.assert_not_awaited()
    assert "Not Verified" in _texts(msg)
    await store.close()


@pytest.mark.asyncio
async def test_interest_with_too_few_coins_offers_topup_and_game():
    store = await _store()
    s = await store.get(UID)
    s.verification_status = "VERIFIED"
    s.access_token = "tok"
    await store.save(s)
    api = MagicMock(spec=BackendApiClient)
    api.create_connection_request = AsyncMock(
        side_effect=ApiError("costs 10", status_code=402, code="INSUFFICIENT_COINS", payload={"balance": 3, "needed": 10})
    )
    cb = _cb("flow:like:u2")
    settings = SimpleNamespace(game_webapp_url="https://example.test/game")
    with patch.object(flow, "_ensure_backend_session", AsyncMock(return_value=s)), patch.object(
        flow, "_SYNCED_THIS_RUN", {UID}
    ), patch("app.config.get_settings", return_value=settings):
        await flow.send_interest(cb, store, api, "u2")
    text = _texts(cb.message)
    assert "Not enough coins" in text and "you have <b>3</b>" in text
    kb = cb.message.answer.call_args.kwargs["reply_markup"]
    cbs = [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]
    assert "wallet:topup:50" in cbs and "wallet:topup:100" in cbs
    assert any(b.web_app for row in kb.inline_keyboard for b in row)
    await store.close()


def test_wallet_text_shows_balance_cap_and_no_cashout():
    text = wallet_mod.format_wallet({"balance": 42, "gameCoinsToday": 4, "dailyGameCap": 10, "interestCost": 10}, "en")
    assert "42" in text and "4/10" in text and "can't be cashed out" in text
    am = wallet_mod.format_wallet({"balance": 5}, "am")
    assert "ቦርሳ" in am


def test_game_url_defaults_to_backend_game_page(monkeypatch):
    from app.config import Settings

    monkeypatch.delenv("GAME_WEBAPP_URL", raising=False)
    s = Settings(_env_file=None, api_base_url="https://api.example.test/api/v1", game_webapp_url="")
    assert s.game_webapp_url == "https://api.example.test/game"
    assert Settings(_env_file=None, api_base_url="http://localhost:3000/api/v1", game_webapp_url="").game_webapp_url == ""
    assert Settings(_env_file=None, game_webapp_url="https://other.test/x").game_webapp_url == "https://other.test/x"
