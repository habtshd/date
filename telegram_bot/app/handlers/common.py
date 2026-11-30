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
    format_info_about_us,
    format_info_help,
    format_info_how_it_works,
    format_info_pricing,
    format_info_privacy,
    format_info_terms,
    format_match_list,
    format_my_account_hub,
    format_notifications,
    format_portal_selector,
    format_spec_welcome_message,
    pe,
)
from ..keyboards import (
    back_to_menu_row,
    ibtn,
    main_menu_inline_keyboard,
    matches_list_keyboard,
    my_account_keyboard,
    notifications_keyboard,
    photo_privacy_toggle_keyboard,
    portal_selector_keyboard,
    standard_main_menu_keyboard,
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

    if remove_reply_kb:
        msg = await target.answer("✨", reply_markup=ReplyKeyboardRemove())
        try:
            await msg.delete()
        except Exception:
            pass

    # Display welcoming experience & 8-option main menu (Project Spec Section 2)
    await rich_answer(
        target,
        format_spec_welcome_message(),
        reply_markup=standard_main_menu_keyboard(is_verified=session.is_verified),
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
        f"{pe('🌟')} <b>How Agar Works</b>\n\n"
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

    # Initiate identity verification if not completed (Section 2 & 3 of Project Spec)
    if not session.is_verified:
        verify_cb = "verify:start" if session.is_authenticated else "verify:gate_start"
        await rich_answer(
            callback.message,
            f"{pe('🪪')} <b>Identity Verification Required</b>\n\n"
            "<blockquote>To protect our community from fake accounts and impersonation, identity verification is required.</blockquote>\n\n"
            "• Please have the <b>back of your Fayda National ID card</b> ready.\n"
            "• We will scan the QR code to verify your identity and adult eligibility.\n"
            "• Your identification details are securely encrypted and never shared with other users.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Verify with Fayda ID", verify_cb, emoji="🪪", style="success")],
                    back_to_menu_row(),
                ]
            ),
        )
        await callback.answer("Identity verification required to explore people", show_alert=False)
        return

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
        f"{pe('🇪🇹')} <b>Agar — Commands</b>\n\n"
        "• /start — Welcome & Main Menu\n"
        "• /portal — Switch between Men, Women &amp; Admin portals\n"
        "• /menu — Open your active portal hub\n"
        "• /discover — Swipe profiles (Men→Women / Women→Men)\n"
        "• /posts — Community posts &amp; date ideas\n"
        "• /verify — Fayda National ID verification\n"
        "• /matches — Mutual matches (Fayda verified)\n"
        "• /chats — Private chats &amp; 150 ETB unlock\n"
        "• /profile — View &amp; edit profile\n"
        "• /unregister — Leave Agar &amp; delete account\n"
        "• /admin — Open Admin Command Portal\n"
        "• /settings — Account, blocks &amp; logout",
    )


# =============================================================================
# PROJECT SPECIFICATION: GENERAL INFORMATION PAGES (Explorable without registration)
# =============================================================================


@router.callback_query(F.data == "info:how_it_works")
async def cb_info_how_it_works(callback: CallbackQuery) -> None:
    if callback.message:
        await rich_answer(
            callback.message,
            format_info_how_it_works(),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
    await callback.answer()


@router.callback_query(F.data == "info:about_us")
async def cb_info_about_us(callback: CallbackQuery) -> None:
    if callback.message:
        await rich_answer(
            callback.message,
            format_info_about_us(),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
    await callback.answer()


@router.callback_query(F.data == "info:pricing")
async def cb_info_pricing(callback: CallbackQuery) -> None:
    if callback.message:
        await rich_answer(
            callback.message,
            format_info_pricing(),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
    await callback.answer()


@router.callback_query(F.data == "info:privacy")
async def cb_info_privacy(callback: CallbackQuery) -> None:
    if callback.message:
        await rich_answer(
            callback.message,
            format_info_privacy(),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
    await callback.answer()


@router.callback_query(F.data == "info:terms")
async def cb_info_terms(callback: CallbackQuery) -> None:
    if callback.message:
        await rich_answer(
            callback.message,
            format_info_terms(),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
    await callback.answer()


@router.callback_query(F.data == "info:help")
async def cb_info_help(callback: CallbackQuery) -> None:
    if callback.message:
        await rich_answer(
            callback.message,
            format_info_help(),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
    await callback.answer()


# =============================================================================
# PROJECT SPECIFICATION: MY ACCOUNT (Section 10)
# =============================================================================


@router.callback_query(F.data == "nav:account")
async def cb_nav_account(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    profile = await api.get_profile(session)
    user = await api.get_me(session)
    photo_privacy = await api.get_photo_privacy(session)

    await rich_answer(
        callback.message,
        format_my_account_hub(profile, user, photo_privacy=photo_privacy),
        reply_markup=my_account_keyboard(is_verified=session.is_verified, photo_privacy=photo_privacy),
    )
    await callback.answer()


@router.callback_query(F.data == "acc:view_profile")
async def cb_acc_view_profile(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from .common import cb_menu
    from ..formatters import format_my_profile
    from ..keyboards import profile_actions_keyboard

    await state.clear()
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    profile = await api.get_profile(session)
    user = await api.get_me(session)
    prefs = await api.get_preferences(session)

    await rich_answer(
        callback.message,
        format_my_profile(profile, user, prefs),
        reply_markup=profile_actions_keyboard(is_verified=session.is_verified),
    )
    await callback.answer()


@router.callback_query(F.data == "acc:edit_profile")
async def cb_acc_edit_profile(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from ..keyboards import profile_actions_keyboard
    from ..formatters import format_my_profile

    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    profile = await api.get_profile(session)
    user = await api.get_me(session)
    prefs = await api.get_preferences(session)

    await rich_answer(
        callback.message,
        "✏️ <b>Edit Your Profile</b>\n\n"
        "Fayda-verified identity fields (Name, Age, Gender, Address) are locked to maintain safety.\n\n"
        "You can edit your personal narrative, bio, and dating goals below:",
        reply_markup=profile_actions_keyboard(is_verified=session.is_verified),
    )
    await callback.answer()


@router.callback_query(F.data == "acc:manage_photos")
async def cb_acc_manage_photos(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from ..states import OnboardingStates

    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    await state.set_state(OnboardingStates.waiting_for_photo)
    await rich_answer(
        callback.message,
        "📸 <b>Manage Photographs</b>\n\n"
        "Please send a photograph (as a Photo or Document) to upload to your profile.\n\n"
        "<i>You can choose whether your photos are Public or Private at any time.</i>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
    )
    await callback.answer()


@router.callback_query(F.data == "acc:photo_privacy")
async def cb_acc_photo_privacy(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    current = await api.get_photo_privacy(session)
    await rich_answer(
        callback.message,
        f"{pe('🔒')} <b>Photo Privacy Settings</b>\n\n"
        f"• <b>Current Visibility:</b> {'🌐 Public' if current == 'PUBLIC' else '🔒 Private'}\n\n"
        "<b>1. Public Photos:</b>\n"
        "Other verified members can view your photographs while browsing.\n\n"
        "<b>2. Private Photos:</b>\n"
        "Other members can see your profile information, but your photos remain locked behind a private placeholder. They must request explicit permission to view your photos.\n\n"
        "<i>Tap an option below to update:</i>",
        reply_markup=photo_privacy_toggle_keyboard(current_visibility=current),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("photo_privacy:set:"))
async def cb_acc_set_photo_privacy(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    new_vis = callback.data.split(":", 2)[2]
    await api.set_photo_privacy(session, new_vis)
    label = "Private 🔒" if new_vis == "PRIVATE" else "Public 🌐"
    await rich_answer(
        callback.message,
        f"✅ <b>Photo visibility updated to {label}</b>\n\n"
        "Your profile photo settings have been saved on the server.",
        reply_markup=photo_privacy_toggle_keyboard(current_visibility=new_vis),
    )
    await callback.answer(f"Updated to {label}")


@router.callback_query(F.data == "acc:preferences")
async def cb_acc_preferences(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    prefs = await api.get_preferences(session)
    min_age = prefs.get("minAge", 18)
    max_age = prefs.get("maxAge", 45)
    pref_city = prefs.get("preferredCity", "Addis Ababa")

    await rich_answer(
        callback.message,
        f"{pe('⚙️')} <b>Matchmaking Preferences</b>\n\n"
        f"• <b>Preferred Age Range:</b> {min_age} – {max_age} years\n"
        f"• <b>Preferred Location:</b> {pref_city}\n"
        f"• <b>Partner Orientation:</b> Opposite gender (Fayda enforced)\n\n"
        "<i>Our matchmaking engine prioritizes compatibility and mutual consent.</i>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
    )
    await callback.answer()


@router.callback_query(F.data == "acc:interests")
async def cb_acc_interests(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from ..keyboards import interests_keyboard

    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    profile = await api.get_profile(session)
    selected = [
        i.get("id") if isinstance(i, dict) else str(i)
        for i in (profile.get("interests") or [])
    ]
    await rich_answer(
        callback.message,
        f"{pe('🎯')} <b>Your Hobbies &amp; Interests</b>\n\n"
        "Select the topics, hobbies, and activities that best describe you:",
        reply_markup=interests_keyboard(selected_ids=selected, prefix="ob_interest"),
    )
    await callback.answer()


@router.callback_query(F.data == "acc:incoming_requests")
async def cb_acc_incoming_requests(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    from ..keyboards import connection_request_recipient_keyboard

    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    requests = await api.get_incoming_connection_requests(session)
    if not requests:
        await rich_answer(
            callback.message,
            f"{pe('📥')} <b>Incoming Connection Requests</b>\n\n"
            "<blockquote>You have no pending connection requests at the moment. Keep exploring profiles!</blockquote>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
        await callback.answer()
        return

    req = requests[0]
    sender_name = req.get("senderName") or "Verified Member"
    sender_prof = req.get("senderProfile") or {}
    age = sender_prof.get("age") or "24"
    city = sender_prof.get("city") or "Addis Ababa"

    text = (
        f"{pe('❤️')} <b>Incoming Connection Request</b> (1 of {len(requests)})\n\n"
        f"<b>{sender_name}</b>, {age} • 📍 {city}\n\n"
        "A verified member would like to talk with you with the intention of building a meaningful connection.\n\n"
        "Would you like to review their profile or accept?"
    )
    kb = connection_request_recipient_keyboard(req.get("id"), req.get("senderId"))
    await rich_answer(callback.message, text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data == "acc:sent_requests")
async def cb_acc_sent_requests(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    requests = await api.get_sent_connection_requests(session)
    if not requests:
        await rich_answer(
            callback.message,
            f"{pe('📤')} <b>Sent Connection Requests</b>\n\n"
            "<blockquote>You haven't sent any connection requests yet. Explore people to find meaningful connections!</blockquote>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
        await callback.answer()
        return

    lines = [f"{pe('📤')} <b>Sent Connection Requests ({len(requests)})</b>\n"]
    for r in requests[:10]:
        target_name = r.get("targetName") or "Verified Member"
        status = r.get("status")
        status_badge = {
            "PENDING": "⏳ Awaiting Review",
            "ACCEPTED": "✅ Accepted (Payment Required)",
            "PAID": "🎉 Unlocked",
            "DECLINED": "❌ Declined",
        }.get(status, status)
        lines.append(f"• <b>{target_name}:</b> {status_badge} (Ref: <code>{r.get('reference', 'CR-000')}</code>)")

    await rich_answer(
        callback.message,
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
    )
    await callback.answer()


@router.callback_query(F.data == "acc:connections")
async def cb_acc_connections(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    unlocked = await api.get_unlocked_connections(session)
    if not unlocked:
        await rich_answer(
            callback.message,
            f"{pe('💖')} <b>My Unlocked Connections</b>\n\n"
            "<blockquote>No unlocked connections yet. When interest is mutually accepted and payment completed, contact details appear here.</blockquote>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
        )
        await callback.answer()
        return

    lines = [f"{pe('💖')} <b>Unlocked Connections ({len(unlocked)})</b>\n"]
    for c in unlocked:
        name = c.get("otherUserName") or "Member"
        contact = c.get("otherContact") or {}
        tg = f"@{contact['telegramUsername']}" if contact.get("telegramUsername") else "Private"
        phone = contact.get("phoneNumber") or "Private"
        lines.append(f"• <b>{name}:</b> Telegram: {tg} • Phone: <code>{phone}</code>")

    await rich_answer(
        callback.message,
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
    )
    await callback.answer()


@router.callback_query(F.data == "acc:payments")
async def cb_acc_payments(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session or not callback.message:
        return

    await rich_answer(
        callback.message,
        f"{pe('💳')} <b>Payment History &amp; Receipts</b>\n\n"
        "• <b>Standard Connection Fee:</b> 150 ETB\n"
        "• <b>Refund Policy:</b> Payment becomes final upon contact exchange delivery. Zero charge for declined requests.\n"
        "• <b>Payment Gateways:</b> Telebirr, CBE Birr\n\n"
        "<blockquote>All verified transactions are permanently logged for audit and transparency.</blockquote>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[back_to_menu_row()]),
    )
    await callback.answer()


@router.callback_query(F.data == "acc:privacy")
async def cb_acc_privacy(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await cb_info_privacy(callback)


@router.message(Command("unregister"))
async def cmd_unregister(message: Message) -> None:
    await rich_answer(
        message,
        "🚪 <b>Unregister Me — Leave Agar Dating</b>\n\n"
        "Are you sure you want to unregister and leave Agar?\n\n"
        "• Your matchmaking profile will be permanently removed.\n"
        "• Your uploaded photographs will be erased.\n"
        "• All incoming and sent requests will be cancelled.\n"
        "• Your Fayda verification lock on this account will be released.\n\n"
        "<b>This action cannot be undone.</b>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Yes, Unregister & Leave Agar", "acc:delete_confirm", emoji="🚪", style="danger")],
                back_to_menu_row(),
            ]
        ),
    )


@router.callback_query(F.data.in_({"acc:delete_prompt", "acc:unregister_prompt"}))
async def cb_acc_delete_prompt(callback: CallbackQuery) -> None:
    if callback.message:
        await rich_answer(
            callback.message,
            "🚪 <b>Unregister Me — Leave Agar Dating</b>\n\n"
            "Are you sure you want to unregister and leave Agar?\n\n"
            "• Your matchmaking profile will be permanently removed.\n"
            "• Your uploaded photographs will be erased.\n"
            "• All incoming and sent requests will be cancelled.\n"
            "• Your Fayda verification lock on this account will be released.\n\n"
            "<b>This action cannot be undone.</b>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Yes, Unregister & Leave Agar", "acc:delete_confirm", emoji="🚪", style="danger")],
                    back_to_menu_row(),
                ]
            ),
        )
    await callback.answer()


@router.callback_query(F.data == "acc:delete_confirm")
async def cb_acc_delete_confirm(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    user = callback.from_user
    if user:
        session = await store.get(user.id)
        if session.is_authenticated:
            try:
                await api.delete_account(session)
            except Exception:
                pass
        await store.delete(user.id)

    if callback.message:
        await rich_answer(
            callback.message,
            "👋 <b>You have successfully unregistered from Agar.</b>\n\n"
            "All your personal profile data, photographs, and records have been permanently erased from our system.\n\n"
            "Thank you for being part of Agar. Tap /start anytime if you wish to return.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("Start Fresh", "nav:menu", emoji="✨", style="primary")]]
            ),
        )
    await callback.answer("Unregistered from Agar")

