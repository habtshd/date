"""Community Posts / Date Ideas feed: open browsing for guests, Fayda-gated likes & posting."""

from __future__ import annotations

import base64

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from ..api_client import ApiError, BackendApiClient
from ..constants import EFFECT_FIRE, PHOTO_PRESETS
from ..formatters import format_post_card, pe
from ..keyboards import (
    home_button_keyboard,
    post_category_keyboard,
    post_category_label,
    post_photo_keyboard,
    posts_keyboard,
)
from ..states import PostStates
from ..storage import SessionStore, UserSession
from .helpers import (
    ensure_user_ready,
    handle_api_error,
    require_fayda_verified,
    rich_answer,
    send_or_swipe_card,
)

router = Router(name="posts")


def _filtered_posts(session: UserSession) -> list[dict]:
    if session.posts_category == "All":
        return session.posts_cache
    return [p for p in session.posts_cache if p.get("category") == session.posts_category]


async def show_post(
    target: Message,
    session: UserSession,
    *,
    edit_in_place: bool = False,
    view_url: str = "",
) -> None:
    items = _filtered_posts(session)
    if not items:
        lang = session.language or "en"
        cat_label = post_category_label(session.posts_category, lang)
        if lang == "am":
            heading = (
                "ገና ምንም ልጥፍ የለም"
                if session.posts_category == "All"
                else f"በ{cat_label} ውስጥ ገና ልጥፍ የለም"
            )
            text = (
                f"{pe('💡')} <b>{heading}</b>\n"
                "<blockquote>ሀሳብ ወይም የቀጠሮ ሀሳብ ለማጋራት የመጀመሪያው ይሁኑ!</blockquote>"
            )
        else:
            text = (
                f"{pe('💡')} <b>No posts in {cat_label}</b>\n"
                "<blockquote>Be the first to share a thought or date idea!</blockquote>"
            )
        await rich_answer(
            target,
            text,
            reply_markup=posts_keyboard("none", False, 0, 0, 1, session.posts_category, lang=lang, view_url=view_url),
        )
        return

    idx = max(0, min(session.posts_index, len(items) - 1))
    post = items[idx]
    post_id = str(post.get("id") or "")
    text = format_post_card(post, idx, len(items))
    kb = posts_keyboard(
        post_id=post_id,
        is_liked=bool(post.get("isLiked")),
        likes_count=int(post.get("likesCount") or 0),
        index=idx,
        total=len(items),
        active_category=session.posts_category,
        lang=session.language or "en",
        view_url=view_url,
    )
    await send_or_swipe_card(
        target,
        text,
        photo_url=post.get("imageUrl"),
        reply_markup=kb,
        edit_in_place=edit_in_place,
    )


async def cmd_posts(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    try:
        session.posts_cache = await api.get_posts(session)
        session.posts_index = 0
        session.posts_category = "All"
        await store.save(session)
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return
    await show_post(message, session, edit_in_place=False)


@router.callback_query(F.data == "post:view")
async def cb_view_posts(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
    telegraph=None,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    try:
        posts = await api.get_posts(session)
        session.posts_cache = posts
        session.posts_index = 0
        session.posts_category = "All"
        await store.save(session)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return

    lang = session.language or "en"
    is_am = lang == "am"
    if not posts:
        if callback.message:
            await show_post(callback.message, session, edit_in_place=False)
        await callback.answer()
        return

    url = None
    if telegraph is not None:
        url = await telegraph.publish_posts_page(str(session.telegram_id), posts, lang=lang)
    if url and callback.message:
        from aiogram.types import InlineKeyboardMarkup
        from ..keyboards import back_to_menu_row, ibtn

        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    ibtn(
                        "ልጥፎችን ክፈት (Instant View)" if is_am else "Open Posts (Instant View)",
                        url=url,
                        emoji="👀",
                        style="primary",
                    )
                ],
                [
                    ibtn(
                        "አዲስ ልጥፍ ፍጠር" if is_am else "Create New Post",
                        "post:create",
                        emoji="➕",
                        style="success",
                    )
                ],
                back_to_menu_row(lang),
            ]
        )
        text = (
            f"{pe('💡')} <b>ልጥፎችና ሀሳቦች ({len(posts)})</b>\n\n"
            "<blockquote>ሁሉንም ልጥፎች በፈጣን እይታ ለማንበብ ከታች ያለውን ቁልፍ ይጫኑ።</blockquote>"
            if is_am
            else f"{pe('💡')} <b>Posts &amp; Ideas ({len(posts)})</b>\n\n"
            "<blockquote>Tap below to read all posts in Telegram Instant View.</blockquote>"
        )
        await rich_answer(callback.message, text, reply_markup=kb)
    elif callback.message:
        await show_post(callback.message, session, edit_in_place=False)
    await callback.answer()


@router.callback_query(F.data.startswith("post:nav:"))
async def cb_post_nav(
    callback: CallbackQuery,
    store: SessionStore,
) -> None:
    if callback.from_user is None:
        return
    session = await store.get(callback.from_user.id)
    session.posts_index = int(callback.data.split(":", 2)[2])
    await store.save(session)
    if callback.message:
        await show_post(callback.message, session, edit_in_place=True)
    await callback.answer()


@router.callback_query(F.data.startswith("post:cat:"))
async def cb_post_category(
    callback: CallbackQuery,
    store: SessionStore,
) -> None:
    if callback.from_user is None:
        return
    session = await store.get(callback.from_user.id)
    session.posts_category = callback.data.split(":", 2)[2]
    session.posts_index = 0
    await store.save(session)
    if callback.message:
        await show_post(callback.message, session, edit_in_place=True)
    await callback.answer(f"Filter: {session.posts_category}")


@router.callback_query(F.data.startswith("post:like:"))
async def cb_like_post(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await require_fayda_verified(
        callback, store, api, action_label="like community posts"
    )
    if not session:
        return
    _, _, post_id, idx_str = callback.data.split(":", 3)
    if post_id == "none":
        await callback.answer()
        return
    try:
        res = await api.like_post(session, post_id)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return

    for p in session.posts_cache:
        if str(p.get("id")) == post_id:
            p["isLiked"] = res.get("isLiked", not p.get("isLiked"))
            p["likesCount"] = res.get("likesCount", p.get("likesCount", 0))
            break
    session.posts_index = int(idx_str)
    await store.save(session)
    if callback.message:
        await show_post(callback.message, session, edit_in_place=True)
    await callback.answer("❤️" if res.get("isLiked") else "Unliked")


@router.callback_query(F.data == "post:create")
async def cb_create_post_start(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await require_fayda_verified(
        callback, store, api, action_label="publish a community post"
    )
    if not session:
        return
    await state.set_state(PostStates.choosing_category)
    lang = session.language or "en"
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('➕')} <b>አዲስ ልጥፍ ፍጠር</b>\n\nምድብ ይምረጡ:" if lang == "am" else f"{pe('➕')} <b>Create New Post</b>\n\nChoose a category:",
            reply_markup=post_category_keyboard(lang=lang),
        )
    await callback.answer()


@router.callback_query(PostStates.choosing_category, F.data.startswith("post_new:cat:"))
async def cb_new_post_cat(callback: CallbackQuery, state: FSMContext, store: SessionStore | None = None) -> None:
    lang = "en"
    if store is not None and callback.from_user is not None:
        lang = (await store.get(callback.from_user.id)).language or "en"
    cat = callback.data.split(":", 2)[2]
    await state.update_data(post_category=cat)
    await state.set_state(PostStates.waiting_for_content)
    if callback.message:
        cat_label = post_category_label(cat, lang)
        await rich_answer(
            callback.message,
            (
                f"{pe('✏️')} ምድብ: <b>{cat_label}</b>\n\nሀሳብዎን ወይም ጥያቄዎን ይጻፉ:"
                if lang == "am"
                else f"{pe('✏️')} Category: <b>{cat_label}</b>\n\nType your idea, thought, or question:"
            ),
        )
    await callback.answer()


@router.message(PostStates.waiting_for_content, F.text)
async def step_new_post_content(message: Message, state: FSMContext, store: SessionStore | None = None) -> None:
    lang = "en"
    if store is not None and message.from_user is not None:
        lang = (await store.get(message.from_user.id)).language or "en"
    content = (message.text or "").strip()
    if len(content) < 3:
        await message.answer("⚠️ እባክዎ ትንሽ ረዘም ያለ ጽሁፍ ይጻፉ።" if lang == "am" else "⚠️ Please write a bit more before posting.")
        return
    await state.update_data(post_content=content)
    await state.set_state(PostStates.waiting_for_photo)
    await rich_answer(
        message,
        (
            "📸 ፎቶ ይላኩ፣ ከታች ዳራ ይምረጡ ወይም ያለ ፎቶ ይለጥፉ:"
            if lang == "am"
            else "📸 Send a photo to attach, pick an Ethiopian backdrop preset, or publish without a photo:"
        ),
        reply_markup=post_photo_keyboard(lang=lang),
    )


@router.message(PostStates.waiting_for_photo, F.photo)
async def step_new_post_uploaded_photo(
    message: Message,
    state: FSMContext,
    bot: Bot,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session or not message.photo:
        return
    file = await bot.get_file(message.photo[-1].file_id)
    buf = await bot.download_file(file.file_path)
    data_uri = "data:image/jpeg;base64," + base64.b64encode(buf.read()).decode("ascii")
    await _publish_post(message, state, store, api, session, image_url=data_uri)


@router.callback_query(PostStates.waiting_for_photo, F.data.startswith("post_new:preset:"))
async def cb_new_post_preset(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    preset_id = callback.data.split(":", 2)[2]
    url = next((p["url"] for p in PHOTO_PRESETS if p["id"] == preset_id), None)
    if callback.message:
        await _publish_post(callback.message, state, store, api, session, image_url=url)
    await callback.answer()


@router.callback_query(PostStates.waiting_for_photo, F.data == "post_new:publish")
async def cb_new_post_no_photo(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    if callback.message:
        await _publish_post(callback.message, state, store, api, session, image_url=None)
    await callback.answer()


async def _publish_post(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
    image_url: str | None,
) -> None:
    data = await state.get_data()
    try:
        await api.create_post(
            session,
            content=str(data.get("post_content") or ""),
            category=str(data.get("post_category") or "Date Idea"),
            image_url=image_url,
        )
        session.posts_cache = await api.get_posts(session)
        session.posts_index = 0
        await store.save(session)
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return
    await state.clear()
    await rich_answer(
        message,
        f"{pe('🔥')} <b>ልጥፉ ተለጥፏል!</b>" if session.language == "am" else f"{pe('🔥')} <b>Post published!</b>",
        reply_markup=home_button_keyboard(session.language),
        message_effect_id=EFFECT_FIRE,
    )
    await show_post(message, session, edit_in_place=False)
