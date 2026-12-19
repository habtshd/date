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
     "photo_url": "https://cdn.example.com/selam.jpg", "isVerified": True, "photoVisibility": "PUBLIC"},
    {"userId": "u3", "firstName": "Hana", "age": 26, "city": "Bahir Dar", "photo_url": "", "photos": []},
]


def test_feed_page_has_everyone_with_interest_links():
    nodes = build_feed_nodes(PROFILES, "AgarBot")
    dump = json.dumps(nodes, ensure_ascii=False)
    assert "Selam, 24" in dump and "Hana, 26" in dump
    assert "https://t.me/AgarBot?start=interest_u2" in dump
    assert "https://t.me/AgarBot?start=interest_u3" in dump
    assert "https://cdn.example.com/selam.jpg" in dump
    assert "Photo is visible in the bot" in dump  # Hana has no viewable photo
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


PAGE = "https://telegra.ph/Explore--Agar-1a2b3c4d-12-19"


def _explore_buttons(markup):
    return [b for row in markup.inline_keyboard for b in row if "Explore" in b.text or "ፈልግ" in b.text]


@pytest.mark.asyncio
async def test_main_menu_explore_button_opens_the_page_directly():
    from app.handlers import flow

    store = SessionStore(":memory:")
    await store.init()
    sess = await _session(store)
    telegraph = MagicMock()
    telegraph.publish_feed_page = AsyncMock(return_value=PAGE)
    flow.configure_explore_services(api=MagicMock(), store=store, telegraph=telegraph)
    msg = _message()
    state = MagicMock()
    state.clear = AsyncMock()
    try:
        with patch.object(flow, "_fetch_explore_profiles", AsyncMock(return_value=list(PROFILES))), patch.object(
            type(sess), "is_profile_complete", property(lambda self: True)
        ):
            await flow._send_main_menu(msg, sess, state)
    finally:
        flow._EXPLORE_SERVICES.clear()

    assert telegraph.publish_feed_page.call_args.kwargs["bot_username"] == "AgarBot"
    (btn,) = _explore_buttons(msg.answer.call_args.kwargs["reply_markup"])
    assert btn.url == PAGE and btn.callback_data is None  # no in-between message
    assert (await store.get(501)).explore_page_url == PAGE  # kept for after a restart
    await store.close()


@pytest.mark.asyncio
async def test_main_menu_falls_back_to_callback_without_page():
    from app.handlers import flow

    store = SessionStore(":memory:")
    await store.init()
    sess = await _session(store)
    msg = _message()
    state = MagicMock()
    state.clear = AsyncMock()
    await flow._send_main_menu(msg, sess, state)  # no services configured
    (btn,) = _explore_buttons(msg.answer.call_args.kwargs["reply_markup"])
    assert btn.callback_data == "flow:explore" and not btn.url
    await store.close()


@pytest.mark.asyncio
async def test_page_is_edited_in_place_after_restart():
    from app.telegraph import TelegraphService
    import httpx

    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={"ok": True, "result": {"url": PAGE, "path": PAGE.rsplit("/", 1)[1]}})

    svc = TelegraphService()
    svc._access_token = "t"
    transport = httpx.MockTransport(handler)
    real = httpx.AsyncClient
    with patch("app.telegraph.httpx.AsyncClient", lambda **kw: real(transport=transport, **kw)):
        url = await svc.publish_feed_page("501", PROFILES, bot_username="AgarBot", existing_url=PAGE)
    assert url == PAGE
    assert calls == ["/editPage/Explore--Agar-1a2b3c4d-12-19"]


@pytest.mark.asyncio
async def test_explore_callback_without_link_swaps_in_the_page_button():
    from app.handlers import flow
    from app.keyboards import flow_main_menu_keyboard

    store = SessionStore(":memory:")
    await store.init()
    sess = await _session(store)
    telegraph = MagicMock()
    telegraph.publish_feed_page = AsyncMock(return_value=PAGE)
    msg = _message()
    msg.reply_markup = flow_main_menu_keyboard()
    msg.edit_reply_markup = AsyncMock()
    cb = MagicMock()
    cb.message = msg
    cb.answer = AsyncMock()
    state = MagicMock()
    state.clear = AsyncMock()
    with patch.object(flow, "_ensure_backend_session", AsyncMock(return_value=sess)), patch.object(
        flow, "_fetch_explore_profiles", AsyncMock(return_value=list(PROFILES))
    ), patch.object(type(sess), "is_profile_complete", property(lambda self: True)), patch.object(
        flow, "_show_explore_card", AsyncMock()
    ), patch.object(flow, "_SYNCED_THIS_RUN", {sess.telegram_id}):
        await flow.cb_home_explore(cb, state, store, MagicMock(), telegraph)
    msg.answer.assert_not_called()  # no extra message
    (btn,) = _explore_buttons(msg.edit_reply_markup.call_args.kwargs["reply_markup"])
    assert btn.url == PAGE
    await store.close()


@pytest.mark.asyncio
async def test_explore_falls_back_to_cards_without_page():
    from app.handlers import flow

    store = SessionStore(":memory:")
    await store.init()
    sess = await _session(store)
    telegraph = MagicMock()
    telegraph.publish_feed_page = AsyncMock(return_value=None)
    with patch.object(flow, "_show_explore_card", AsyncMock()) as show_card, patch.object(
        flow, "_fetch_explore_profiles", AsyncMock(return_value=list(PROFILES))
    ), patch.object(type(sess), "is_profile_complete", property(lambda self: True)):
        url = await flow._open_explore_page(_message(), sess, store, MagicMock(), telegraph)
    assert url is None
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


def test_main_menu_has_connections_button():
    from app.keyboards import flow_main_menu_keyboard

    for lang, label in (("en", "Connections"), ("am", "ግንኙነቶቼ")):
        buttons = [b for row in flow_main_menu_keyboard(lang=lang).inline_keyboard for b in row]
        assert any(b.callback_data == "nav:chats" and label in b.text for b in buttons)


def test_private_or_shared_photos_never_go_on_the_public_page():
    shared = {"userId": "u5", "firstName": "Liya", "photoVisibility": "PRIVATE", "hasPhotoPermission": True,
              "photo_url": "https://cdn.example.com/liya-private.jpg"}
    no_flag = {"userId": "u6", "firstName": "Meron", "photo_url": "https://cdn.example.com/meron.jpg"}
    dump = json.dumps(build_feed_nodes([shared, no_flag], "AgarBot"))
    assert "liya-private" not in dump and "meron.jpg" not in dump


@pytest.mark.asyncio
async def test_old_guessable_page_is_replaced_with_a_new_one():
    from app.telegraph import TelegraphService, _UNGUESSABLE_PATH
    import httpx

    calls, titles = [], []

    def handler(request):
        calls.append(request.url.path)
        titles.append(json.loads(request.content)["title"])
        return httpx.Response(200, json={"ok": True, "result": {"url": PAGE, "path": "x"}})

    svc = TelegraphService()
    svc._access_token = "t"
    transport = httpx.MockTransport(handler)
    real = httpx.AsyncClient
    with patch("app.telegraph.httpx.AsyncClient", lambda **kw: real(transport=transport, **kw)):
        await svc.publish_feed_page("501", PROFILES, bot_username="AgarBot",
                                    existing_url="https://telegra.ph/Explore-Agar-12-19-2")
    assert calls == ["/createPage"]
    assert _UNGUESSABLE_PATH.search("Explore--Agar-" + titles[0].rsplit(" ", 1)[1] + "-12-19")
    assert _UNGUESSABLE_PATH.search("1a2b3c4d-12-19-3")  # Amharic titles lose the words


@pytest.mark.asyncio
async def test_main_menu_shows_saved_page_at_once_and_refreshes_in_background():
    import asyncio

    from app.handlers import flow

    store = SessionStore(":memory:")
    await store.init()
    sess = await _session(store)
    sess.explore_page_url = PAGE
    await store.save(sess)
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_publish(*args, **kwargs):
        started.set()
        await release.wait()
        return PAGE

    telegraph = MagicMock()
    telegraph.publish_feed_page = slow_publish
    flow.configure_explore_services(api=MagicMock(), store=store, telegraph=telegraph)
    msg = _message()
    state = MagicMock()
    state.clear = AsyncMock()
    try:
        with patch.object(flow, "_fetch_explore_profiles", AsyncMock(return_value=list(PROFILES))), patch.object(
            type(sess), "is_profile_complete", property(lambda self: True)
        ):
            await asyncio.wait_for(flow._send_main_menu(msg, sess, state), 1.0)
            # The menu is already shown with the page link while the page is still updating.
            (btn,) = _explore_buttons(msg.answer.call_args.kwargs["reply_markup"])
            assert btn.url == PAGE
            await asyncio.wait_for(started.wait(), 1.0)
            release.set()
            await asyncio.gather(*list(flow._BACKGROUND_REFRESHES))
    finally:
        flow._EXPLORE_SERVICES.clear()
    assert (await store.get(501)).explore_page_url == PAGE
    await store.close()


def _jpeg(size=(400, 600)):
    import io

    from PIL import Image

    img = Image.new("RGB", size)
    # A sharp checkerboard: lots of detail that blurring must remove.
    for x in range(0, size[0], 20):
        for y in range(0, size[1], 20):
            if (x // 20 + y // 20) % 2:
                img.paste((255, 255, 255), (x, y, x + 20, y + 20))
    out = io.BytesIO()
    img.save(out, format="JPEG")
    return out.getvalue()


def test_private_photo_copy_is_blurred_beyond_recognition():
    import io

    from PIL import Image, ImageStat

    from app.feed_photos import make_copy

    clear = Image.open(io.BytesIO(make_copy(_jpeg(), "public"))).convert("L")
    blurred = Image.open(io.BytesIO(make_copy(_jpeg(), "blurred"))).convert("L")
    assert clear.size == blurred.size == (400, 600)
    assert ImageStat.Stat(clear).stddev[0] > 100      # sharp black/white squares
    assert ImageStat.Stat(blurred).stddev[0] < 15     # just a soft grey


def test_feed_page_shows_public_photo_and_blurred_private_photo():
    profiles = [
        {"userId": "u1", "firstName": "Selam", "feedPhotoUrl": "https://api.example.com/api/v1/feed-photos/a.jpg",
         "feedPhotoBlurred": False},
        {"userId": "u2", "firstName": "Hana", "photoVisibility": "PRIVATE",
         "feedPhotoUrl": "https://api.example.com/api/v1/feed-photos/b.jpg", "feedPhotoBlurred": True},
    ]
    dump = json.dumps(build_feed_nodes(profiles, "AgarBot"), ensure_ascii=False)
    assert "feed-photos/a.jpg" in dump and "feed-photos/b.jpg" in dump
    assert dump.count("Private photo") == 1


@pytest.mark.asyncio
async def test_photo_copies_are_made_once_and_reused():
    from app import feed_photos

    feed_photos._cache.clear()
    stored = {}

    async def fake_feed_photo(key, kind, *, owner_id="", image_base64=None):
        if image_base64:
            stored[key] = (kind, image_base64)
            return f"https://api.example.com/api/v1/feed-photos/{len(stored):032x}.jpg"
        return ""

    api = MagicMock()
    api.feed_photo = fake_feed_photo
    bot = MagicMock()

    async def fake_download(file_id, destination):
        destination.write(_jpeg())

    bot.download = AsyncMock(side_effect=fake_download)
    profiles = [
        {"userId": "u1", "photoFileId": "file-public", "photoVisibility": "PUBLIC"},
        {"userId": "u2", "photoFileId": "file-private", "photoVisibility": "PRIVATE"},
        {"userId": "u3"},  # no photo
    ]
    await feed_photos.add_feed_photos(bot, api, profiles, wait=5)
    assert profiles[0]["feedPhotoBlurred"] is False and profiles[0]["feedPhotoUrl"].startswith("https://")
    assert profiles[1]["feedPhotoBlurred"] is True
    assert "feedPhotoUrl" not in profiles[2]
    assert sorted(kind for kind, _ in stored.values()) == ["blurred", "public"]

    again = [{"userId": "u1", "photoFileId": "file-public", "photoVisibility": "PUBLIC"}]
    await feed_photos.add_feed_photos(bot, api, again, wait=5)
    assert bot.download.await_count == 2  # not downloaded again
    assert again[0]["feedPhotoUrl"] == profiles[0]["feedPhotoUrl"]
    feed_photos._cache.clear()
