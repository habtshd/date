"""Unit tests for formatters, rich inline keyboards, multi-photo swipe, and bot wiring."""

from app.api_client import BackendApiClient
from app.bot import create_dispatcher
from app.config import Settings
from app.formatters import (
    calculate_age,
    extract_photo_urls,
    format_admin_metrics,
    format_chat_history,
    format_discovery_card,
    format_hub_message,
    format_match_list,
    format_my_profile,
    format_portal_selector,
    format_post_card,
    normalize_ethiopian_phone,
    pe,
)
from app.handlers.discovery import _preferred_gender_for_portal, _strict_filter_profiles
from app.handlers.helpers import strip_button_custom_emojis, strip_custom_emojis_html
from app.keyboards import (
    admin_dashboard_keyboard,
    discovery_card_keyboard,
    main_menu_inline_keyboard,
    manual_accounts_keyboard,
    portal_selector_keyboard,
    profile_actions_keyboard,
)
from app.storage import SessionStore
from app.ws_listener import WebSocketManager


def test_phone_normalization() -> None:
    assert normalize_ethiopian_phone("0911223344") == "+251911223344"
    assert normalize_ethiopian_phone("911223344") == "+251911223344"
    assert normalize_ethiopian_phone("+251911223344") == "+251911223344"
    assert normalize_ethiopian_phone("abc") is None


def test_age_calculation() -> None:
    assert calculate_age("1998-05-14") >= 25
    assert calculate_age("not-a-date") is None


def test_rich_formatters_and_multi_photo_extraction() -> None:
    emoji_tag = pe("🔥")
    assert '<tg-emoji emoji-id="' in emoji_tag
    assert strip_custom_emojis_html(emoji_tag) == "🔥"

    profile = {
        "firstName": "Sara <script>",
        "age": 24,
        "city": "Addis Ababa",
        "bio": "Coffee & Jazz <3",
        "isVerified": True,
        "interests": [{"name": "☕ Coffee"}],
        "photos": [
            {"url": "https://example.com/2.jpg", "isPrimary": False, "order": 1},
            {"url": "https://example.com/1.jpg", "isPrimary": True, "order": 0},
        ],
    }
    urls = extract_photo_urls(profile)
    assert urls == ["https://example.com/1.jpg", "https://example.com/2.jpg"]

    card = format_discovery_card(
        profile,
        index=0,
        total=5,
        photo_index=1,
        photo_total=2,
    )
    assert "&lt;script&gt;" in card
    assert "<blockquote>Coffee &amp; Jazz &lt;3</blockquote>" in card
    assert "📸 2/2" in card
    assert "Swipe 1 of 5" in card

    guest_hub = format_hub_message("", is_verified=False, is_authenticated=False)
    assert "Guest Explorer" in guest_hub
    assert "Fayda" in guest_hub

    hub = format_hub_message("+251911223344", is_verified=True, is_authenticated=True)
    assert "Fayda Verified" in hub
    assert "Choose an action below" in hub

    matches_text = format_match_list(
        [{"matchedUserName": "Liya", "age": 23, "city": "Hawassa", "isConversationUnlocked": False}]
    )
    assert "Liya, 23" in matches_text
    assert "Locked" in matches_text

    chat_text = format_chat_history(
        {"otherUserName": "Bethlehem"},
        [{"senderId": "me", "content": "Selam!", "createdAt": "2026-01-01T10:00:00Z"}],
        current_user_id="me",
    )
    assert "<b>You</b>: Selam!" in chat_text

    post_text = format_post_card(
        {
            "authorName": "Abel",
            "authorAge": 27,
            "authorCity": "Addis Ababa",
            "category": "Date Idea",
            "content": "Buna at Tomoca?",
            "likesCount": 4,
            "isLiked": True,
        },
        index=0,
        total=1,
    )
    assert "<blockquote>Buna at Tomoca?</blockquote>" in post_text


def test_inline_keyboards_swipe_and_copy_text() -> None:
    guest_menu = main_menu_inline_keyboard(is_verified=False, is_authenticated=False, portal="MEN")
    assert guest_menu.inline_keyboard[0][0].callback_data == "nav:discover"
    assert "Explore Women" in guest_menu.inline_keyboard[0][0].text
    assert guest_menu.inline_keyboard[2][0].callback_data == "verify:gate_start"

    women_menu = main_menu_inline_keyboard(is_verified=True, is_authenticated=True, portal="WOMEN")
    assert "Swipe Men" in women_menu.inline_keyboard[0][0].text
    all_callbacks = [b.callback_data for row in women_menu.inline_keyboard for b in row]
    assert "nav:portals" not in all_callbacks

    unverified_menu = main_menu_inline_keyboard(is_verified=False, is_authenticated=True, portal="MEN")
    unverified_callbacks = [b.callback_data for row in unverified_menu.inline_keyboard for b in row]
    assert "nav:portals" in unverified_callbacks

    non_admin_kb = portal_selector_keyboard(show_admin=False)
    assert len(non_admin_kb.inline_keyboard) == 2
    assert non_admin_kb.inline_keyboard[0][0].callback_data == "portal:select:MEN"
    assert non_admin_kb.inline_keyboard[1][0].callback_data == "portal:select:WOMEN"
    assert "Admin Portal" not in format_portal_selector(show_admin=False)

    portals_kb = portal_selector_keyboard(show_admin=True)
    assert len(portals_kb.inline_keyboard) == 3
    assert portals_kb.inline_keyboard[2][0].callback_data == "portal:select:ADMIN"
    assert "Admin Portal" in format_portal_selector(show_admin=True)

    admin_settings = Settings(
        bot_token="123:TEST",
        admin_telegram_ids="1122213593, 999",
        admin_usernames="habtemariamD, @surafeldelelew",
    )
    assert admin_settings.is_admin_user(1122213593) is True
    assert admin_settings.is_admin_user(12345, "habtemariamD") is True
    assert admin_settings.is_admin_user(12345, "SURAFELDELELEW") is True
    assert admin_settings.is_admin_user(8509901536, "someone_else") is False
    assert "Platform Overview" in format_admin_metrics({"totalUsers": 3, "verifiedUsers": 2})

    admin_kb = admin_dashboard_keyboard()
    assert admin_kb.inline_keyboard[0][1].callback_data == "admin:verifications"

    menu = main_menu_inline_keyboard(is_verified=True, is_authenticated=True)
    first_btn = menu.inline_keyboard[0][0]
    assert first_btn.callback_data == "nav:discover"
    assert first_btn.style == "primary"
    assert first_btn.icon_custom_emoji_id is not None

    disc_kb = discovery_card_keyboard("usr-1", photo_index=0, photo_total=2)
    assert disc_kb.inline_keyboard[0][0].callback_data == "disc:photo:-1"
    assert disc_kb.inline_keyboard[0][1].callback_data == "disc:pack:usr-1"
    assert disc_kb.inline_keyboard[0][2].callback_data == "disc:photo:1"

    stripped = strip_button_custom_emojis(menu)
    assert stripped is not None
    assert stripped.inline_keyboard[0][0].icon_custom_emoji_id is None
    assert stripped.inline_keyboard[0][0].style == "primary"

    manual_kb = manual_accounts_keyboard(
        [{"bank": "CBE", "accountNumber": "1000482910492"}]
    )
    assert manual_kb.inline_keyboard[0][0].copy_text is not None
    assert manual_kb.inline_keyboard[0][0].copy_text.text == "1000482910492"


def test_dispatcher_wires_all_routers() -> None:
    settings = Settings(bot_token="123456:TEST")
    store = SessionStore(":memory:")
    api = BackendApiClient("http://localhost:3000/api/v1", store)
    ws = WebSocketManager("ws://localhost:3000/api/v1/ws", store, enabled=False)
    dp = create_dispatcher(settings, store, api, ws)
    assert len(dp.sub_routers) >= 10


def test_fayda_gender_enforces_opposite_discovery_and_locked_profile() -> None:
    # Even if portal was previously WOMEN, Fayda MALE overrides to FEMALE feed
    assert _preferred_gender_for_portal("WOMEN", fayda_gender="MALE") == "FEMALE"
    assert _preferred_gender_for_portal("MEN", fayda_gender="FEMALE") == "MALE"

    mixed = [
        {"userId": "usr-me", "gender": "FEMALE"},
        {"userId": "usr-man", "gender": "MALE"},
        {"userId": "usr-nogender"},
        {"userId": "usr-woman", "gender": "FEMALE"},
    ]
    filtered = _strict_filter_profiles(mixed, "FEMALE", own_user_id="usr-me")
    assert [p["userId"] for p in filtered] == ["usr-woman"]

    verified_kb = profile_actions_keyboard(is_verified=True)
    assert verified_kb.inline_keyboard[0][0].text == "Edit Bio & Goal"

    my_prof = format_my_profile(
        {
            "fullName": "Abebe Kebede Bikila",
            "firstName": "Abebe",
            "dateOfBirth": "1998-01-01",
            "gender": "MALE",
            "address": "Bole, Addis Ababa",
            "city": "Addis Ababa",
            "isVerified": True,
        },
        {"isVerified": True},
        {},
    )
    assert "Full Name:—</b> Abebe Kebede Bikila" in my_prof
    assert f"Age:—</b> {calculate_age('1998-01-01')}" in my_prof
    assert "Gender:—</b> Man" in my_prof
    assert "Bole, Addis Ababa" in my_prof
    assert "Locked" in my_prof
    assert "Looking For:</b> Women" in my_prof
    assert "Everyone" not in my_prof
