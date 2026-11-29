"""Common navigation commands, 3-portal switching, and in-text inline hub routing."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, ReplyKeyboardRemove

from ..api_client import ApiError, BackendApiClient
from ..config import Settings
from ..constants import EFFECT_HEART
from ..formatters import (
    format_hub_message,
    format_match_list,
    format_notifications,
    format_portal_selector,
    pe,
)
from ..keyboards import (
    back_to_menu_row,
    ibtn,
    main_menu_inline_keyboard,
    matches_list_keyboard,
    notifications_keyboard,
    portal_selector_keyboard,
)
from ..storage import SessionStore
from .helpers import ensure_user_ready, require_fayda_verified, rich_answer

router = Router(name="common")


async def send_portal_selector(
    target: Message,
    *,
    user_id: int | None = None,
    username: str | None = None,
    settings: Settings | None = None,
    remove_reply_kb: bool = False,
    with_effect: bool = False,
) -> None:
    if remove_reply_kb:
        msg = await target.answer("✨", reply_markup=ReplyKeyboardRemove())
        try:
            await msg.delete()
        except Exception:
            pass
    uid = user_id if user_id is not None else (target.from_user.id if target.from_user else None)
    uname = username if username is not None else (target.from_user.username if target.from_user else None)
    show_admin = settings.is_admin_user(uid, uname) if settings else False
    await rich_answer(
        target,
        format_portal_selector(show_admin=show_admin),
        reply_markup=portal_selector_keyboard(show_admin=show_admin),
        message_effect_id=EFFECT_HEART if with_effect else None,
    )


async def send_main_hub(
    target: Message,
    store: SessionStore,
    user_id: int,
    *,
    username: str | None = None,
    settings: Settings | None = None,
    remove_reply_kb: bool = False,
    with_effect: bool = False,
) -> None:
    session = await store.get(user_id)
    if not session.portal:
        await send_portal_selector(
            target,
            user_id=user_id,
            username=username,
            settings=settings,
            remove_reply_kb=remove_reply_kb,
            with_effect=with_effect,
        )
        return

    if remove_reply_kb:
        msg = await target.answer("✨", reply_markup=ReplyKeyboardRemove())
        try:
            await msg.delete()
        except Exception:
            pass
    await rich_answer(
        target,
        format_hub_message(
            phone=session.phone_number,
            is_verified=session.is_verified,
            is_authenticated=session.is_authenticated,
            portal=session.portal,
        ),
        reply_markup=main_menu_inline_keyboard(
            is_verified=session.is_verified,
            is_authenticated=session.is_authenticated,
            portal=session.portal,
        ),
        message_effect_id=EFFECT_HEART if with_effect else None,
    )


@router.message(Command("myid"))
async def cmd_myid(message: Message, settings: Settings) -> None:
    if message.from_user is None:
        return
    uid = message.from_user.id
    uname = message.from_user.username
    role = "Admin ✅" if settings.is_admin_user(uid, uname) else "Member"
    await rich_answer(
        message,
        f"{pe('🪪')} <b>Your Telegram ID</b>\n\n"
        f"• <b>ID:—</b> <code>{uid}</code>\n"
        f"• <b>Username:—</b> @{uname or 'none'}\n"
        f"• <b>Portal Role:—</b> {role}",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[ibtn("Copy My ID", copy_text=str(uid), emoji="🪪", style="primary")]]
        ),
    )


@router.message(Command("portal"))
async def cmd_portal(
    message: Message, state: FSMContext, store: SessionStore, settings: Settings
) -> None:
    await state.clear()
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    is_admin = settings.is_admin_user(message.from_user.id, message.from_user.username)
    if session.is_verified and session.portal in ("MEN", "WOMEN") and not is_admin:
        await rich_answer(
            message,
            f"{pe('🔒')} <b>Portal Locked by Fayda ID</b>\n\n"
            "<blockquote>Your profile and portal are verified by Fayda National ID and cannot be changed.</blockquote>",
            reply_markup=main_menu_inline_keyboard(
                is_verified=True, is_authenticated=True, portal=session.portal
            ),
        )
        return
    await send_portal_selector(
        message,
        user_id=message.from_user.id,
        username=message.from_user.username,
        settings=settings,
        remove_reply_kb=True,
    )


@router.callback_query(F.data == "nav:portals")
async def cb_portals(
    callback: CallbackQuery, state: FSMContext, store: SessionStore, settings: Settings
) -> None:
    await state.clear()
    if callback.from_user and callback.message:
        session = await store.get(callback.from_user.id)
        is_admin = settings.is_admin_user(callback.from_user.id, callback.from_user.username)
        if session.is_verified and session.portal in ("MEN", "WOMEN") and not is_admin:
            await callback.answer(
                "Portal & gender are locked by Fayda verification.", show_alert=True
            )
            return
        await send_portal_selector(
            callback.message,
            user_id=callback.from_user.id,
            username=callback.from_user.username,
            settings=settings,
        )
    await callback.answer()


@router.callback_query(F.data.startswith("portal:select:"))
async def cb_select_portal(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    portal = callback.data.split(":", 2)[2]
    session = await store.get(callback.from_user.id)
    is_admin = settings.is_admin_user(callback.from_user.id, callback.from_user.username)

    if session.is_verified and session.portal in ("MEN", "WOMEN") and portal != session.portal and not is_admin:
        await callback.answer(
            "Portal & gender are locked by Fayda verification.", show_alert=True
        )
        return

    if portal == "ADMIN":
        if not settings.is_admin_user(callback.from_user.id, callback.from_user.username):
            await callback.answer("Admin access is restricted.", show_alert=True)
            return
        from .admin import open_admin_portal_prompt

        await open_admin_portal_prompt(
            callback.message,
            state,
            store,
            api,
            session,
            settings,
            username=callback.from_user.username,
        )
        await callback.answer("Admin Portal")
        return

    session.portal = portal
    session.discovery_profiles = []
    session.discovery_index = 0
    session.discovery_photo_index = 0
    await store.save(session)

    # Sync preferredGender when user is already authenticated
    if session.is_authenticated:
        try:
            await api.save_preferences(
                session,
                {"preferredGender": "FEMALE" if portal == "MEN" else "MALE"},
            )
        except ApiError:
            pass

    await send_main_hub(callback.message, store, callback.from_user.id, with_effect=True)
    await callback.answer(
        "Men's Portal" if portal == "MEN" else "Women's Portal"
    )


@router.message(Command("cancel"))
async def cmd_cancel(
    message: Message, state: FSMContext, store: SessionStore, settings: Settings
) -> None:
    await state.clear()
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    session.active_conversation_id = None
    await store.save(session)
    await send_main_hub(
        message, store, message.from_user.id, settings=settings, remove_reply_kb=True
    )


@router.callback_query(F.data == "nav:cancel")
async def cb_cancel(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    settings: Settings,
) -> None:
    await state.clear()
    if callback.from_user and callback.message:
        await send_main_hub(
            callback.message, store, callback.from_user.id, settings=settings
        )
    await callback.answer("Cancelled")


@router.message(Command("menu"))
async def cmd_menu(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    await state.clear()
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    if session.portal == "ADMIN":
        if not settings.is_admin_user(message.from_user.id, message.from_user.username):
            session.portal = ""
            await store.save(session)
            await send_portal_selector(
                message,
                user_id=message.from_user.id,
                username=message.from_user.username,
                settings=settings,
                remove_reply_kb=True,
            )
            return
        from .admin import open_admin_portal_prompt

        await open_admin_portal_prompt(
            message, state, store, api, session, settings, username=message.from_user.username
        )
        return
    await send_main_hub(
        message,
        store,
        message.from_user.id,
        username=message.from_user.username,
        settings=settings,
        remove_reply_kb=True,
        with_effect=True,
    )


@router.callback_query(F.data == "nav:menu")
async def cb_menu(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    await state.clear()
    if callback.from_user and callback.message:
        session = await store.get(callback.from_user.id)
        if session.portal == "ADMIN" and settings.is_admin_user(
            callback.from_user.id, callback.from_user.username
        ):
            from .admin import open_admin_portal_prompt

            await open_admin_portal_prompt(
                callback.message,
                state,
                store,
                api,
                session,
                settings,
                username=callback.from_user.username,
            )
        else:
            if session.portal == "ADMIN":
                session.portal = ""
                await store.save(session)
            await send_main_hub(
                callback.message,
                store,
                callback.from_user.id,
                username=callback.from_user.username,
                settings=settings,
            )
    await callback.answer()


@router.callback_query(F.data == "nav:features")
async def cb_features(callback: CallbackQuery, store: SessionStore) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    verify_cb = "verify:start" if session.is_authenticated else "verify:gate_start"
    await rich_answer(
        callback.message,
        f"{pe('🌟')} <b>How Sovereign Date Works</b>\n\n"
        f"• {pe('🌐')} <b>3 Dedicated Portals:—</b> Men looking for Women, Women looking for Men, and Admin Command Desk.\n"
        f"• {pe('🔍')} <b>1. Explore &amp; Get Inspired:—</b> Preview profiles &amp; read Ethiopian community posts right away.\n"
        f"• {pe('🪪')} <b>2. Verify with Fayda ID:—</b> Confirm your Ethiopian National ID to unblur photos, like profiles, and prove you're real.\n"
        f"• {pe('💖')} <b>3. Match &amp; Unlock Chat:—</b> When you both like each other, unlock private chat once (150 ETB via Chapa, Telebirr, or Bank) and talk freely.\n\n"
        f"{pe('✨')} <i>Ready to explore or verify?</i>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    ibtn("Preview Profiles", "nav:discover", emoji="🔍", style="primary"),
                    ibtn("Read Posts", "nav:posts", emoji="💡", style="primary"),
                ],
                [
                    ibtn(
                        "Fayda Verified" if session.is_verified else "Verify with Fayda ID",
                        "verify:status" if session.is_verified else verify_cb,
                        emoji="✅" if session.is_verified else "🪪",
                        style="success",
                    )
                ],
                back_to_menu_row(),
            ]
        ),
    )
    await callback.answer()


@router.callback_query(F.data == "nav:discover")
async def cb_nav_discover(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from .discovery import load_and_show_feed

    await state.clear()
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if session.is_authenticated:
        try:
            await api.get_me(session)
        except ApiError:
            pass
    await load_and_show_feed(callback.message, session, store, api, edit_in_place=False)
    await callback.answer()


@router.callback_query(F.data == "nav:posts")
async def cb_nav_posts(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from .posts import show_post

    await state.clear()
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    session.posts_cache = await api.get_posts(session)
    session.posts_index = 0
    session.posts_category = "All"
    await store.save(session)
    await show_post(callback.message, session, edit_in_place=False)
    await callback.answer()


@router.callback_query(F.data == "nav:matches")
async def cb_nav_matches(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await require_fayda_verified(
        callback, store, api, action_label="view your matches"
    )
    if not session or not callback.message:
        return
    matches = await api.get_matches(session)
    await rich_answer(
        callback.message,
        format_match_list(matches),
        reply_markup=matches_list_keyboard(matches),
    )
    await callback.answer()


@router.callback_query(F.data == "nav:chats")
async def cb_nav_chats(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from .chat import show_chats_list

    await state.clear()
    session = await require_fayda_verified(
        callback, store, api, action_label="start chatting with matches"
    )
    if not session or not callback.message:
        return
    await show_chats_list(callback.message, store, api, session)
    await callback.answer()


@router.callback_query(F.data == "nav:profile")
async def cb_nav_profile(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from .onboarding import render_my_profile

    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    await render_my_profile(callback.message, state, store, api, session)
    await callback.answer()


@router.callback_query(F.data == "nav:notifications")
async def cb_nav_notifications(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    items = await api.get_notifications(session)
    has_unread = any(not item.get("readAt") for item in items)
    await rich_answer(
        callback.message,
        format_notifications(items),
        reply_markup=notifications_keyboard(has_unread),
    )
    await callback.answer()


@router.callback_query(F.data == "nav:settings")
async def cb_nav_settings(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from .settings import render_settings

    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return
    await render_settings(callback.message, store, api, session)
    await callback.answer()


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await rich_answer(
        message,
        f"{pe('🇪🇹')} <b>Sovereign Date — Commands</b>\n\n"
        "• /start — Choose Portal (Men, Women, Admin)\n"
        "• /portal — Switch between Men, Women &amp; Admin portals\n"
        "• /menu — Open your active portal hub\n"
        "• /discover — Swipe profiles (Men→Women / Women→Men)\n"
        "• /posts — Community posts &amp; date ideas\n"
        "• /verify — Fayda National ID verification\n"
        "• /matches — Mutual matches (Fayda verified)\n"
        "• /chats — Private chats &amp; 150 ETB unlock\n"
        "• /profile — View &amp; edit profile\n"
        "• /admin — Open Admin Command Portal\n"
        "• /settings — Account, blocks &amp; logout",
    )
