"""Discovery swipe mode: open blurred preview for guests, full clear swipe & articles for verified members."""

from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    LinkPreviewOptions,
    Message,
)

from ..api_client import ApiError, BackendApiClient
from ..constants import EFFECT_HEART
from ..formatters import (
    extract_photo_url,
    extract_photo_urls,
    format_discovery_card,
    format_spec_discovery_card,
    pe,
)
from ..keyboards import (
    back_to_menu_row,
    discovery_card_keyboard,
    ibtn,
    match_celebration_keyboard,
    spec_discovery_card_keyboard,
)
from ..storage import SessionStore, UserSession
from ..telegraph import TelegraphService
from .helpers import (
    check_or_require_100_percent_profile,
    ensure_user_ready,
    handle_api_error,
    notify_interest_recipient,
    require_fayda_verified,
    rich_answer,
    send_or_swipe_card,
)

router = Router(name="discovery")


async def show_current_profile(
    target: Message,
    session: UserSession,
    store: SessionStore,
    is_preview: bool,
    *,
    edit_in_place: bool = False,
) -> None:
    profiles = session.discovery_profiles
    idx = session.discovery_index

    if not profiles or idx >= len(profiles):
        await rich_answer(
            target,
            f"{pe('✨')} <b>You're all caught up!</b>\n\n"
            "No more profiles right now. Tap Refresh below to reload your feed.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Refresh Feed", "disc:refresh", emoji="🔄", style="primary")],
                    back_to_menu_row(),
                ]
            ),
        )
        return

    profile = profiles[idx]
    target_user_id = str(profile.get("userId") or profile.get("id") or "")
    has_perm = bool(profile.get("has_photo_permission") or profile.get("hasPhotoPermission"))
    is_private_setting = bool(profile.get("isPrivatePhoto")) or (
        str(profile.get("photoVisibility") or "").upper() == "PRIVATE" and not has_perm
    )
    is_private_photo = is_private_setting and not has_perm
    urls = extract_photo_urls(profile) if not is_private_photo else []
    photo_total = len(urls)
    photo_idx = session.discovery_photo_index % photo_total if photo_total else 0
    photo_url = extract_photo_url(profile, photo_idx) if not is_private_photo else None

    # Format card exactly matching Section 6 of Project Spec
    text = format_spec_discovery_card(
        profile,
        idx,
        len(profiles),
        is_private_photo=is_private_photo,
    )
    kb = spec_discovery_card_keyboard(
        target_user_id,
        has_private_photos=is_private_photo,
        has_photo_permission=not is_private_photo,
    )
    await send_or_swipe_card(
        target,
        text,
        photo_url=photo_url,
        reply_markup=kb,
        edit_in_place=edit_in_place,
        has_spoiler=is_preview,
    )


def _preferred_gender_for_portal(portal: str, fayda_gender: str = "") -> str | None:
    fg = fayda_gender.upper()
    if fg == "MALE":
        return "FEMALE"
    if fg == "FEMALE":
        return "MALE"
    if portal == "MEN":
        return "FEMALE"
    if portal == "WOMEN":
        return "MALE"
    return None


def _strict_filter_profiles(
    profiles: list[dict],
    pref_gender: str | None,
    own_user_id: str = "",
) -> list[dict]:
    filtered: list[dict] = []
    for p in profiles:
        pid = str(p.get("userId") or p.get("id") or "")
        if own_user_id and pid == own_user_id:
            continue
        if pref_gender and str(p.get("gender") or "").upper() != pref_gender:
            continue
        filtered.append(p)
    return filtered


async def load_and_show_feed(
    target: Message,
    session: UserSession,
    store: SessionStore,
    api: BackendApiClient,
    *,
    edit_in_place: bool = False,
) -> None:
    # Ensure profile is 100% fulfilled before entering feed
    sess, ok = await check_or_require_100_percent_profile(
        target, store, api, session=session
    )
    if not ok or not sess:
        return
    session = sess

    is_preview = not (session.is_authenticated and session.is_verified)
    pref_gender = _preferred_gender_for_portal(session.portal, session.fayda_gender)
    profiles = await api.get_discovery(
        session, preview_only=is_preview, preferred_gender=pref_gender
    )
    profiles = _strict_filter_profiles(profiles, pref_gender, session.user_id)
    session.discovery_profiles = profiles
    session.discovery_index = 0
    session.discovery_photo_index = 0
    await store.save(session)
    await show_current_profile(
        target,
        session,
        store,
        is_preview=is_preview,
        edit_in_place=edit_in_place,
    )


async def cmd_discover(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    sess, ok = await check_or_require_100_percent_profile(
        message, store, api, session=session
    )
    if not ok or not sess:
        return
    try:
        await load_and_show_feed(message, sess, store, api, edit_in_place=False)
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)


@router.callback_query(F.data == "verify:preview")
async def cb_preview_feed(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None:
        return
    session = await store.get(callback.from_user.id)
    sess, ok = await check_or_require_100_percent_profile(
        callback, store, api, session=session
    )
    if not ok or not sess:
        return
    try:
        pref_gender = _preferred_gender_for_portal(sess.portal, sess.fayda_gender)
        profiles = await api.get_discovery(
            sess, preview_only=True, preferred_gender=pref_gender
        )
        profiles = _strict_filter_profiles(profiles, pref_gender, sess.user_id)
        sess.discovery_profiles = profiles
        sess.discovery_index = 0
        sess.discovery_photo_index = 0
        await store.save(sess)
        if callback.message:
            await show_current_profile(
                callback.message, sess, store, is_preview=True, edit_in_place=False
            )
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return
    await callback.answer()


@router.callback_query(F.data == "disc:refresh")
async def cb_refresh_feed(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None:
        return
    session = await store.get(callback.from_user.id)
    sess, ok = await check_or_require_100_percent_profile(
        callback, store, api, session=session
    )
    if not ok or not sess:
        return
    try:
        if callback.message:
            await load_and_show_feed(
                callback.message, sess, store, api, edit_in_place=True
            )
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return
    await callback.answer("Refreshed")


@router.callback_query(F.data == "disc:next")
async def cb_next_profile(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None:
        return
    session = await store.get(callback.from_user.id)
    session.discovery_index += 1
    session.discovery_photo_index = 0
    await store.save(session)
    if callback.message:
        await show_current_profile(
            callback.message,
            session,
            store,
            is_preview=not (session.is_authenticated and session.is_verified),
            edit_in_place=False,
        )
    await callback.answer()


@router.callback_query(F.data.startswith("conn:req:"))
async def cb_conn_request(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    if not session.is_verified:
        await require_fayda_verified(callback, store, api, action_label="send interest requests")
        return

    target_user_id = callback.data.split(":", 2)[2]
    try:
        res = await api.create_connection_request(session, target_user_id)
        req = res.get("request") or {}
        ref = req.get("reference", "CR-000")
        target_name = req.get("targetName", "this member")
        if not res.get("alreadyPending") and not res.get("alreadyAccepted"):
            bot_obj = getattr(callback, "bot", None) or (
                getattr(callback.message, "bot", None) if callback.message else None
            )
            cached_prof = next(
                (
                    p
                    for p in session.discovery_profiles
                    if str(p.get("userId") or p.get("id") or "") == target_user_id
                ),
                None,
            )
            sender_display = (
                getattr(callback.from_user, "first_name", "") if callback.from_user else ""
            )
            await notify_interest_recipient(
                bot_obj,
                store,
                session,
                target_user_id,
                request_id=str(req.get("id") or ""),
                reference=str(ref),
                req_obj=req,
                cached_profile=cached_prof,
                sender_display_name=str(sender_display or ""),
            )
        await rich_answer(
            callback.message,
            f"{pe('❤️')} <b>Interest Sent to {target_name}!</b>\n\n"
            f"• <b>Connection Reference:</b> <code>{ref}</code>\n"
            "• A private connection request has been delivered to their Telegram.\n"
            "• If they accept, you will receive a notification to complete the connection unlocking.\n\n"
            "<blockquote>Zero charge for sending interest. Payment (150 ETB) is only requested after the recipient explicitly accepts.</blockquote>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Next Profile", "disc:next", emoji="➡️", style="primary")],
                    back_to_menu_row(),
                ]
            ),
        )
        await callback.answer("Interest sent! ❤️", show_alert=False)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)


@router.callback_query(F.data.startswith("disc:details:"))
async def cb_disc_details(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    target_user_id = callback.data.split(":", 2)[2]
    profile = next(
        (p for p in session.discovery_profiles if str(p.get("userId") or p.get("id")) == target_user_id),
        None,
    )
    if not profile:
        await callback.answer("Profile details not found", show_alert=True)
        return

    name = escape(str(profile.get("firstName") or profile.get("displayName") or "Member"))
    age = profile.get("age") or "24"
    city = escape(str(profile.get("city") or profile.get("location") or "Addis Ababa"))
    education = escape(str(profile.get("education") or profile.get("educationalBackground") or "University Graduate"))
    profession = escape(str(profile.get("profession") or profile.get("occupation") or "Professional"))
    religion = escape(str(profile.get("religion") or profile.get("religiousAffiliation") or "Christian (Orthodox)"))
    lifestyle = escape(str(profile.get("lifestyle") or "Active & Balanced"))
    bio = escape(str(profile.get("bio") or "Looking for a genuine, lasting connection."))

    raw_interests = profile.get("interests") or []
    interests_str = ", ".join(
        escape(str(i.get("name") if isinstance(i, dict) else i)) for i in raw_interests
    ) or "Reading, Travelling, Family"

    is_private = bool(profile.get("isPrivatePhoto") or str(profile.get("photoVisibility") or "").upper() == "PRIVATE")
    photo_line = "🔒 Private Photos (Consent required to view)" if is_private else "🌐 Public Photos"

    details_text = (
        "━━━━━━━━━━━━━━━━\n"
        f"{pe('👤')} <b>DETAILED PROFILE: {name}</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"• <b>Age:</b> {age}\n"
        f"• <b>Location:</b> {city}\n"
        f"• <b>Education:</b> {education}\n"
        f"• <b>Profession:</b> {profession}\n"
        f"• <b>Religion:</b> {religion}\n"
        f"• <b>Lifestyle:</b> {lifestyle}\n"
        f"• <b>Interests:</b> {interests_str}\n"
        f"• <b>Photo Visibility:</b> {photo_line}\n\n"
        f"<b>About {name}:</b>\n"
        f"<blockquote>{bio}</blockquote>\n"
        "━━━━━━━━━━━━━━━━"
    )
    kb = spec_discovery_card_keyboard(
        target_user_id,
        has_private_photos=is_private,
        has_photo_permission=not is_private,
    )
    await rich_answer(callback.message, details_text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("disc:photo:"))
async def cb_swipe_photo(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await require_fayda_verified(
        callback, store, api, action_label="explore full profile photos"
    )
    if not session:
        return
    profiles = session.discovery_profiles
    if not profiles or session.discovery_index >= len(profiles):
        await callback.answer("Profile unavailable")
        return

    profile = profiles[session.discovery_index]
    urls = extract_photo_urls(profile)
    if not urls:
        await callback.answer("No photos")
        return

    new_idx = int(callback.data.split(":", 2)[2]) % len(urls)
    session.discovery_photo_index = new_idx
    await store.save(session)

    if callback.message:
        await show_current_profile(
            callback.message,
            session,
            store,
            is_preview=False,
            edit_in_place=True,
        )
    await callback.answer(f"Photo {new_idx + 1}/{len(urls)}")


@router.callback_query(F.data.startswith("disc:pack:"))
async def cb_profile_article_pack(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
    telegraph: TelegraphService,
) -> None:
    """Send full swipeable Telegram photo album + Instant View Telegraph article (Fayda verified)."""
    session = await require_fayda_verified(
        callback, store, api, action_label="explore full profile images"
    )
    if not session or not callback.message:
        return
    target_user_id = callback.data.split(":", 2)[2]
    profile = next(
        (p for p in session.discovery_profiles if str(p.get("userId") or p.get("id")) == target_user_id),
        None,
    )
    if not profile:
        await callback.answer("Profile not found")
        return

    name = escape(str(profile.get("firstName") or "Member"))
    urls = [
        u
        for u in extract_photo_urls(profile)
        if u.startswith(("http://", "https://")) and "localhost" not in u and "127.0.0.1" not in u
    ]

    if len(urls) > 1:
        try:
            media = [
                InputMediaPhoto(
                    media=u,
                    caption=f"{name} • Photo {i + 1}/{len(urls)}" if i == 0 else None,
                    has_spoiler=False,
                )
                for i, u in enumerate(urls[:10])
            ]
            await callback.message.answer_media_group(media=media)
        except Exception:
            pass

    article_url = await telegraph.create_profile_article(profile)
    if article_url:
        await rich_answer(
            callback.message,
            f"{pe('🌟')} <b>{name}'s Full Profile Article</b>\n"
            f"Tap <i>Instant View</i> to swipe through all photos &amp; story:\n"
            f"<a href=\"{article_url}\">Open Profile Gallery Article</a>",
            link_preview_options=LinkPreviewOptions(
                url=article_url,
                show_above_text=True,
                prefer_large_media=True,
            ),
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Open Instant View", url=article_url, emoji="🌟", style="primary")],
                    [ibtn("Like", f"disc:like:{target_user_id}", emoji="❤️", style="success")],
                ]
            ),
        )
    elif not urls:
        await callback.message.answer(f"No additional photos for {name}.")

    await callback.answer("Gallery loaded")


@router.callback_query(F.data.startswith("disc:like:"))
async def cb_like_profile(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await require_fayda_verified(
        callback, store, api, action_label="like profiles and start chatting"
    )
    if not session:
        return

    target_user_id = callback.data.split(":", 2)[2]
    current_profile = (
        session.discovery_profiles[session.discovery_index]
        if session.discovery_index < len(session.discovery_profiles)
        else {}
    )
    target_name = escape(str(current_profile.get("firstName") or "your match"))

    try:
        res = await api.like_user(session, target_user_id)
    except ApiError as exc:
        await handle_api_error(callback, exc, store)
        return

    session.discovery_index += 1
    session.discovery_photo_index = 0
    await store.save(session)

    if callback.message:
        if res.get("matched"):
            conv_id = str(res.get("conversationId") or "")
            await rich_answer(
                callback.message,
                f"{pe('💖')} <b>It's a Match!</b>\n\n"
                f"You and <b>{target_name}</b> liked each other! "
                f"Unlock your private conversation to start chatting.",
                reply_markup=match_celebration_keyboard(conv_id),
                message_effect_id=EFFECT_HEART,
            )
            await callback.answer("It's a Match! 💖")
            return

        await show_current_profile(
            callback.message,
            session,
            store,
            is_preview=False,
            edit_in_place=True,
        )
    await callback.answer("Liked ❤️")


@router.callback_query(F.data.startswith("disc:pass:"))
async def cb_pass_profile(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None:
        return
    session = await store.get(callback.from_user.id)

    target_user_id = callback.data.split(":", 2)[2]
    if session.is_authenticated and session.is_verified:
        try:
            await api.pass_user(session, target_user_id)
        except ApiError:
            pass

    session.discovery_index += 1
    session.discovery_photo_index = 0
    await store.save(session)

    if callback.message:
        await show_current_profile(
            callback.message,
            session,
            store,
            is_preview=not (session.is_authenticated and session.is_verified),
            edit_in_place=True,
        )
    await callback.answer("Next")
