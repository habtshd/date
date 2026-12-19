"""አጋር ፈልግ as one Instant View page."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.storage import SessionStore
from app.telegraph import build_feed_nodes


PROFILES = [
    {"userId": "u2", "firstName": "Selam", "age": 24, "city": "Addis Ababa", "bio": "Coffee lover",
     "photo_url": "https://cdn.example.com/selam.jpg", "isVerified": True},
    {"userId": "u3", "firstName": "Hana", "age": 26, "city": "Bahir Dar", "photo_url": "", "photos": []},
]


def test_feed_page_has_everyone_with_interest_links():
    nodes = build_feed_nodes(PROFILES, "AgarBot")
    dump = json.dumps(nodes, ensure_ascii=False)
    assert "Selam, 24" in dump and "Hana, 26" in dump
    assert "https://t.me/AgarBot?start=interest_u2" in dump
    assert "https://t.me/AgarBot?start=interest_u3" in dump
    assert "https://cdn.example.com/selam.jpg" in dump
    assert "Photo is private" in dump  # Hana has no viewable photo
    assert "phone" not in dump.lower() and "telegram_id" not in dump


def test_feed_page_never_shows_local_photo_urls():
    nodes = build_feed_nodes([{"userId": "u9", "firstName": "X", "photo_url": "http://localhost:3001/p.jpg"}], "AgarBot")
    assert "localhost" not in json.dumps(nodes)


def test_feed_page_caps_size():
    many = [{"userId": f"u{i}", "firstName": f"P{i}"} for i in range(100)]
    dump = json.dumps(build_feed_nodes(many, "AgarBot"))
    assert "interest_u29" in dump and "interest_u30" not in dump


async def _session(store):
    sess = await store.get(501)
    sess.access_token = "tok"
    sess.discovery_profiles = list(PROFILES)
    return sess


def _message():
    msg = MagicMock()
    msg.answer = AsyncMock(return_value=msg)
    msg.bot = MagicMock()
    msg.bot.me = AsyncMock(return_value=SimpleNamespace(username="AgarBot"))
    return msg


@pytest.mark.asyncio
async def test_explore_sends_one_instant_view_page():
    from app.handlers.flow import _send_explore_instant_view

    store = SessionStore(":memory:")
    await store.init()
    sess = await _session(store)
    telegraph = MagicMock()
    telegraph.publish_feed_page = AsyncMock(return_value="https://telegra.ph/Explore-Agar-12-19")
    msg = _message()
    await _send_explore_instant_view(msg, sess, store, telegraph)

    telegraph.publish_feed_page.assert_awaited_once()
    assert telegraph.publish_feed_page.call_args.kwargs["bot_username"] == "AgarBot"
    kwargs = msg.answer.call_args.kwargs
    assert kwargs["link_preview_options"].url == "https://telegra.ph/Explore-Agar-12-19"
    urls = [b.url for row in kwargs["reply_markup"].inline_keyboard for b in row]
    assert "https://telegra.ph/Explore-Agar-12-19" in urls
    assert "2 people" in msg.answer.call_args[0][0]
    await store.close()


@pytest.mark.asyncio
async def test_explore_falls_back_to_cards_without_page():
    from app.handlers import flow

    store = SessionStore(":memory:")
    await store.init()
    sess = await _session(store)
    telegraph = MagicMock()
    telegraph.publish_feed_page = AsyncMock(return_value=None)
    with patch.object(flow, "_show_explore_card", AsyncMock()) as show_card:
        await flow._send_explore_instant_view(_message(), sess, store, telegraph)
    show_card.assert_awaited_once()
    await store.close()


@pytest.mark.asyncio
async def test_send_interest_link_opens_that_persons_card():
    from app.handlers import flow

    store = SessionStore(":memory:")
    await store.init()
    sess = await _session(store)
    sess.user_state = "profile_complete"
    await store.save(sess)
    msg = _message()
    msg.chat = SimpleNamespace(id=501)
    with patch.object(flow, "_ensure_backend_session", AsyncMock(return_value=sess)), patch.object(
        flow, "_show_explore_card", AsyncMock()
    ) as show_card, patch.object(type(sess), "is_profile_complete", property(lambda self: True)):
        state = MagicMock()
        state.clear = AsyncMock()
        await flow.cmd_start(msg, state, store, MagicMock(), SimpleNamespace(args="interest_u3"))
    show_card.assert_awaited_once()
    assert sess.discovery_index == 1
    await store.close()
