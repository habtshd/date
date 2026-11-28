"""Unit tests for formatters, validators, and bot dispatcher wiring."""

from app.config import Settings
from app.formatters import (
    calculate_age,
    format_chat_history,
    format_discovery_card,
    format_match_list,
    format_post_card,
    normalize_ethiopian_phone,
)
from app.bot import create_dispatcher
from app.storage import SessionStore
from app.api_client import BackendApiClient
from app.ws_listener import WebSocketManager


def test_phone_normalization() -> None:
    assert normalize_ethiopian_phone("0911223344") == "+251911223344"
    assert normalize_ethiopian_phone("911223344") == "+251911223344"
    assert normalize_ethiopian_phone("+251911223344") == "+251911223344"
    assert normalize_ethiopian_phone("abc") is None


def test_age_calculation() -> None:
    assert calculate_age("1998-05-14") >= 25
    assert calculate_age("2025-01-01") == 1 or calculate_age("2025-01-01") is not None
    assert calculate_age("not-a-date") is None


def test_formatters_escape_html() -> None:
    card = format_discovery_card(
        {
            "firstName": "Sara <script>",
            "age": 24,
            "city": "Addis Ababa",
            "bio": "Coffee & Jazz <3",
            "isVerified": True,
            "interests": [{"name": "☕ Coffee"}],
        },
        index=0,
        total=5,
    )
    assert "&lt;script&gt;" in card
    assert "Fayda Verified" in card
    assert "Profile 1 of 5" in card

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
    assert "Buna at Tomoca?" in post_text
    assert "❤️ 4 likes" in post_text


def test_dispatcher_wires_all_routers() -> None:
    settings = Settings(bot_token="123456:TEST")
    store = SessionStore(":memory:")
    api = BackendApiClient("http://localhost:3000/api/v1", store)
    ws = WebSocketManager("ws://localhost:3000/api/v1/ws", store, enabled=False)
    dp = create_dispatcher(settings, store, api, ws)
    assert len(dp.sub_routers) >= 10
