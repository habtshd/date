"""Unit tests verifying Project Specification features and business rules."""

from unittest.mock import AsyncMock, MagicMock
import pytest

from app.api_client import BackendApiClient
from app.formatters import (
    format_info_about_us,
    format_info_help,
    format_info_how_it_works,
    format_info_pricing,
    format_info_privacy,
    format_info_terms,
    format_my_account_hub,
    format_spec_discovery_card,
    format_spec_welcome_message,
)
from app.keyboards import (
    connection_payment_keyboard,
    connection_request_recipient_keyboard,
    my_account_keyboard,
    photo_permission_ask_keyboard,
    photo_permission_respond_keyboard,
    photo_privacy_toggle_keyboard,
    spec_discovery_card_keyboard,
    standard_main_menu_keyboard,
)
from app.storage import SessionStore, UserSession


def test_standard_main_menu_has_8_spec_options() -> None:
    kb = standard_main_menu_keyboard(is_verified=False)
    all_callbacks = [btn.callback_data for row in kb.inline_keyboard for btn in row]
    expected = [
        "nav:discover",
        "info:how_it_works",
        "info:about_us",
        "info:pricing",
        "info:privacy",
        "info:terms",
        "info:help",
        "nav:account",
    ]
    for exp in expected:
        assert exp in all_callbacks, f"Missing {exp} in standard main menu"


def test_my_account_keyboard_has_13_spec_options() -> None:
    kb = my_account_keyboard(is_verified=True, photo_privacy="PUBLIC")
    all_callbacks = [btn.callback_data for row in kb.inline_keyboard for btn in row]
    expected_acc_actions = [
        "acc:view_profile",
        "acc:edit_profile",
        "acc:manage_photos",
        "acc:photo_privacy",
        "acc:preferences",
        "acc:interests",
        "acc:incoming_requests",
        "acc:sent_requests",
        "acc:connections",
        "acc:payments",
        "acc:privacy",
        "settings:blocks",
        "acc:delete_prompt",
    ]
    for action in expected_acc_actions:
        assert action in all_callbacks, f"Missing {action} in My Account keyboard"


def test_spec_welcome_message() -> None:
    msg = format_spec_welcome_message()
    assert "Welcome to Agar" in msg
    assert "A place where genuine connections begin." in msg
    assert "Discover people, express your interest" in msg


def test_spec_discovery_card_formatting_public_and_private() -> None:
    profile = {
        "firstName": "Sarah",
        "age": 24,
        "city": "Addis Ababa",
        "education": "University graduate",
        "profession": "Teacher",
        "religion": "Christian (Orthodox)",
        "interests": ["Reading", "Travelling", "Volunteering"],
        "relationshipGoal": "MARRIAGE",
    }
    public_card = format_spec_discovery_card(profile, index=0, total=5, is_private_photo=False)
    assert "Name:</b> Sarah" in public_card
    assert "Age:</b> 24" in public_card
    assert "Location:</b> Addis Ababa" in public_card
    assert "Education:</b> University graduate" in public_card
    assert "Profession:</b> Teacher" in public_card
    assert "Relationship goal:</b> Marriage" in public_card
    assert "Photos:</b> Public" in public_card

    private_card = format_spec_discovery_card(profile, index=0, total=5, is_private_photo=True)
    assert "🔒 Private Photos" in private_card
    assert "This user has chosen to keep their photographs private." in private_card


def test_spec_discovery_keyboard_actions() -> None:
    kb_pub = spec_discovery_card_keyboard("usr-123", has_private_photos=False)
    cbs_pub = [btn.callback_data for row in kb_pub.inline_keyboard for btn in row]
    assert "conn:req:usr-123" in cbs_pub
    assert "disc:details:usr-123" in cbs_pub
    assert "disc:next" in cbs_pub
    assert "safety:report:usr-123" in cbs_pub
    assert "nav:menu" in cbs_pub

    kb_priv = spec_discovery_card_keyboard("usr-456", has_private_photos=True, has_photo_permission=False)
    cbs_priv = [btn.callback_data for row in kb_priv.inline_keyboard for btn in row]
    assert "photo_perm:req:usr-456" in cbs_priv


def test_info_formatters_content() -> None:
    assert "Fayda Identity Verification" in format_info_how_it_works()
    assert "About Agar" in format_info_about_us()
    assert "150 ETB" in format_info_pricing()
    assert "Telebirr" in format_info_pricing()
    assert "Privacy &amp; Security" in format_info_privacy()
    assert "Terms &amp; Conditions" in format_info_terms()
    assert "Help &amp; Support" in format_info_help()


def test_connection_and_photo_keyboards() -> None:
    rec_kb = connection_request_recipient_keyboard("cr-1", "sender-1")
    rec_cbs = [b.callback_data for r in rec_kb.inline_keyboard for b in r]
    assert "conn:view:cr-1" in rec_cbs
    assert "conn:accept:cr-1" in rec_cbs
    assert "conn:decline:cr-1" in rec_cbs
    assert "conn:block:sender-1" in rec_cbs

    pay_kb = connection_payment_keyboard("cr-1")
    pay_cbs = [b.callback_data for r in pay_kb.inline_keyboard for b in r]
    assert "conn:pay:cr-1" in pay_cbs
    assert "conn:cancel_pay:cr-1" in pay_cbs

    toggle_kb = photo_privacy_toggle_keyboard("PUBLIC")
    tog_cbs = [b.callback_data for r in toggle_kb.inline_keyboard for b in r]
    assert "photo_privacy:set:PUBLIC" in tog_cbs
    assert "photo_privacy:set:PRIVATE" in tog_cbs


@pytest.mark.asyncio
async def test_backend_client_connection_request_methods() -> None:
    import httpx

    store = SessionStore(":memory:")
    await store.init()
    session = UserSession(telegram_id=1, access_token="token-usr-test", user_id="usr-test")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"success": True, "request": {"id": "cr-1", "status": "PENDING"}})

    transport = httpx.MockTransport(handler)
    client = BackendApiClient("http://localhost:3000/api/v1", store, transport=transport)
    res = await client.create_connection_request(session, "usr-target")
    assert res["success"] is True

    await client.close()
    await store.close()


@pytest.mark.asyncio
async def test_cb_disc_details_renders_correctly() -> None:
    from unittest.mock import AsyncMock, MagicMock
    from aiogram.types import CallbackQuery, User, Message, Chat
    from app.handlers.discovery import cb_disc_details

    store = SessionStore(":memory:")
    await store.init()
    session = UserSession(
        telegram_id=123,
        access_token="token-test",
        user_id="usr-test",
        verification_status="VERIFIED",
        discovery_profiles=[{
            "userId": "usr-target-1",
            "firstName": "Bethlehem",
            "age": 25,
            "city": "Bole, Addis Ababa",
            "education": "Architect",
            "profession": "Designer",
            "religion": "Orthodox",
            "interests": ["Music", "Reading"],
            "bio": "Hello there!",
            "isPrivatePhoto": False,
        }],
    )
    await store.save(session)

    callback = MagicMock(spec=CallbackQuery)
    callback.data = "disc:details:usr-target-1"
    callback.from_user = User(id=123, is_bot=False, first_name="Tester")
    msg = MagicMock(spec=Message)
    msg.chat = Chat(id=123, type="private")
    msg.answer = AsyncMock()
    callback.message = msg
    callback.answer = AsyncMock()

    api = AsyncMock(spec=BackendApiClient)
    api.get_me.return_value = {"id": "usr-test", "phoneNumber": "+251911223344", "isVerified": True}

    await cb_disc_details(callback, store, api)
    callback.answer.assert_called_once()
    msg.answer.assert_called_once()
    sent_text = msg.answer.call_args[0][0]
    assert "DETAILED PROFILE: Bethlehem" in sent_text
    assert "Bole, Addis Ababa" in sent_text
    await store.close()


@pytest.mark.asyncio
async def test_unregister_flow_and_settings_button() -> None:
    from unittest.mock import AsyncMock, MagicMock
    from aiogram.types import CallbackQuery, User, Message, Chat
    from app.handlers.common import cb_acc_delete_confirm, cmd_unregister
    from app.keyboards import settings_keyboard, my_account_keyboard

    # Verify buttons present in keyboards
    sett_cbs = [b.callback_data for r in settings_keyboard().inline_keyboard for b in r]
    assert "acc:delete_prompt" in sett_cbs
    acc_cbs = [b.callback_data for r in my_account_keyboard().inline_keyboard for b in r]
    assert "acc:delete_prompt" in acc_cbs

    # Test /unregister command prompt
    msg = MagicMock(spec=Message)
    msg.answer = AsyncMock()
    await cmd_unregister(msg)
    msg.answer.assert_called_once()
    prompt_text = msg.answer.call_args[0][0]
    assert "Unregister Me — Leave Agar Dating" in prompt_text

    # Test confirm unregister deletes session
    store = SessionStore(":memory:")
    await store.init()
    session = UserSession(telegram_id=999, access_token="token-test", user_id="usr-del", phone_number="+251911223344")
    await store.save(session)

    cb = MagicMock(spec=CallbackQuery)
    cb.from_user = User(id=999, is_bot=False, first_name="Leaver")
    cb_msg = MagicMock(spec=Message)
    cb_msg.answer = AsyncMock()
    cb.message = cb_msg
    cb.answer = AsyncMock()
    api = AsyncMock(spec=BackendApiClient)

    await cb_acc_delete_confirm(cb, store, api)
    api.delete_account.assert_called_once()
    saved = await store.get(999)
    assert not saved.is_authenticated
    assert "successfully unregistered from Agar" in cb_msg.answer.call_args[0][0]
    await store.close()
