"""Tests for 100% profile fulfillment requirement to explore girls/profiles."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
import pytest

from app.api_client import BackendApiClient
from app.formatters import (
    calculate_profile_completeness,
    format_my_profile,
    format_profile_incomplete_message,
)
from app.handlers.helpers import check_or_require_100_percent_profile
from app.keyboards import profile_incomplete_keyboard
from app.storage import SessionStore, UserSession


def test_calculate_profile_completeness_empty() -> None:
    res = calculate_profile_completeness({}, {})
    assert res["percentage"] == 0
    assert res["is_complete"] is False
    assert len(res["missing"]) == 5
    assert len(res["completed"]) == 0
    assert "[░░░░░░░░░░] 0%" in res["progress_bar"]


def test_calculate_profile_completeness_stages() -> None:
    # 1. Only Fayda verified -> 40%
    prof = {"isVerified": True}
    res = calculate_profile_completeness(prof)
    assert res["percentage"] == 40
    assert res["is_complete"] is False
    assert "[████░░░░░░] 40%" in res["progress_bar"]

    # 2. Fayda + Goal -> 55%
    prof["relationshipGoal"] = "MARRIAGE"
    res = calculate_profile_completeness(prof)
    assert res["percentage"] == 55
    assert res["is_complete"] is False
    assert "[██████░░░░] 55%" in res["progress_bar"]

    # 3. Fayda + Goal + Bio -> 70%
    prof["bio"] = "Living in Addis, love books and art."
    res = calculate_profile_completeness(prof)
    assert res["percentage"] == 70
    assert res["is_complete"] is False
    assert "[███████░░░] 70%" in res["progress_bar"]

    # 4. Fayda + Goal + Bio + Interests -> 85%
    prof["interests"] = ["Music", "Coffee", "Art"]
    res = calculate_profile_completeness(prof)
    assert res["percentage"] == 85
    assert res["is_complete"] is False
    assert "[████████░░] 85%" in res["progress_bar"]

    # 5. Fayda + Goal + Bio + Interests + Photo -> 100%
    prof["photos"] = [{"id": "p1", "url": "https://example.com/me.jpg"}]
    res = calculate_profile_completeness(prof)
    assert res["percentage"] == 100
    assert res["is_complete"] is True
    assert len(res["missing"]) == 0
    assert len(res["completed"]) == 5
    assert "[██████████] 100%" in res["progress_bar"]


def test_format_profile_incomplete_message() -> None:
    completeness = {
        "percentage": 70,
        "is_complete": False,
        "progress_bar": "[███████░░░] 70%",
        "completed": [{"name": "Fayda National ID", "weight": 40}],
        "missing": [
            {"name": "Dating Photo", "weight": 15, "hint": "Clear photo", "action_cb": "ob:edit_photo", "action_label": "Upload Photo 📸"},
            {"name": "Passions & Interests", "weight": 15, "hint": "Pick interests", "action_cb": "ob:edit_interests", "action_label": "Choose Interests ✨"},
        ],
    }
    msg = format_profile_incomplete_message(completeness, action_label="explore girls")
    assert "100% Profile Completion Required" in msg
    assert "explore girls" in msg
    assert "[███████░░░] 70%" in msg
    assert "Dating Photo" in msg
    assert "Passions & Interests" in msg


def test_profile_incomplete_keyboard() -> None:
    completeness = {
        "percentage": 70,
        "missing": [
            {"action_cb": "ob:edit_photo", "action_label": "Upload Photo 📸"},
            {"action_cb": "ob:edit_interests", "action_label": "Choose Interests ✨"},
        ],
    }
    kb = profile_incomplete_keyboard(completeness)
    cbs = [btn.callback_data for row in kb.inline_keyboard for btn in row]
    assert "ob:edit_photo" in cbs
    assert "ob:edit_interests" in cbs
    assert "nav:profile" in cbs
    assert "nav:menu" in cbs


def test_format_my_profile_displays_completion() -> None:
    complete_prof = {
        "firstName": "Abebe",
        "dateOfBirth": "1996-01-01",
        "gender": "MALE",
        "city": "Addis Ababa",
        "bio": "Software developer who loves Ethiopian coffee.",
        "relationshipGoal": "MARRIAGE",
        "isVerified": True,
        "interests": ["Tech", "Coffee"],
        "photos": [{"url": "https://example.com/photo.jpg"}],
    }
    user = {"isVerified": True, "verificationStatus": "VERIFIED"}
    prefs = {"minAge": 18, "maxAge": 30, "preferredCity": "Addis Ababa"}
    rendered = format_my_profile(complete_prof, user, prefs)
    assert "Completeness:—" in rendered
    assert "[██████████] 100%" in rendered
    assert "100% Fulfilled" in rendered


@pytest.mark.asyncio
async def test_check_or_require_100_percent_profile_blocks_incomplete() -> None:
    store = SessionStore(":memory:")
    await store.init()
    session = UserSession(
        telegram_id=999,
        access_token="tok-999",
        portal="MEN",
        fayda_gender="MALE",
        verification_status="VERIFIED",
    )
    await store.save(session)

    api = AsyncMock(spec=BackendApiClient)
    api.get_me.return_value = {"id": "usr-999", "isVerified": True}
    # Incomplete profile (missing bio and photo)
    api.get_profile.return_value = {
        "firstName": "Dawit",
        "gender": "MALE",
        "city": "Addis Ababa",
        "relationshipGoal": "MARRIAGE",
        "isVerified": True,
        "interests": ["Sports"],
        "photos": [],
        "bio": "",
    }

    message = MagicMock()
    message.from_user.id = 999
    message.answer = AsyncMock()

    sess, ok = await check_or_require_100_percent_profile(
        message, store, api, session=session
    )
    assert ok is False
    message.answer.assert_called_once()
    sent_text = message.answer.call_args[0][0]
    assert "100% Profile Completion Required" in sent_text
    assert "explore girls" in sent_text

    await store.close()


@pytest.mark.asyncio
async def test_check_or_require_100_percent_profile_allows_100_percent() -> None:
    store = SessionStore(":memory:")
    await store.init()
    session = UserSession(
        telegram_id=888,
        access_token="tok-888",
        portal="MEN",
        fayda_gender="MALE",
        verification_status="VERIFIED",
    )
    await store.save(session)

    api = AsyncMock(spec=BackendApiClient)
    api.get_me.return_value = {"id": "usr-888", "isVerified": True}
    # 100% complete profile
    api.get_profile.return_value = {
        "firstName": "Dawit",
        "gender": "MALE",
        "city": "Addis Ababa",
        "relationshipGoal": "MARRIAGE",
        "isVerified": True,
        "interests": ["Sports", "Music"],
        "photos": [{"id": "p-1", "url": "https://example.com/me.jpg"}],
        "bio": "Hey there, ready to meet someone wonderful!",
    }

    message = MagicMock()
    message.from_user.id = 888
    message.answer = AsyncMock()

    sess, ok = await check_or_require_100_percent_profile(
        message, store, api, session=session
    )
    assert ok is True
    assert sess is not None
    # No incomplete message was answered
    message.answer.assert_not_called()

    await store.close()


def test_onboarding_photo_keyboard_has_no_skip() -> None:
    from app.keyboards import onboarding_photo_keyboard

    kb = onboarding_photo_keyboard()
    all_cbs = [btn.callback_data for row in kb.inline_keyboard for btn in row]
    assert "ob_photo:done" not in all_cbs


@pytest.mark.asyncio
async def test_skip_profile_photo_rejects_skip() -> None:
    from app.handlers.onboarding import skip_profile_photo

    cb = MagicMock()
    cb.answer = AsyncMock()

    await skip_profile_photo(cb)
    cb.answer.assert_called_once()
    args, kwargs = cb.answer.call_args
    assert "mandatory" in args[0].lower()
    assert kwargs.get("show_alert") is True


@pytest.mark.asyncio
async def test_non_photo_in_photo_step_shows_mandatory_warning() -> None:
    from app.handlers.onboarding import non_photo_in_photo_step

    msg = MagicMock()
    msg.text = "skip"
    msg.answer = AsyncMock()

    await non_photo_in_photo_step(msg)
    msg.answer.assert_called_once()
    sent_text = msg.answer.call_args[0][0]
    assert "Personal Photo Required" in sent_text
    assert "mandatory" in sent_text.lower()

