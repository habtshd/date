"""Exact flowchart workflow handlers for the Agar dating bot.

Commands (5 only):
  /start, /explore, /verify, /terms, /help

Onboarding flow:
  Start (welcome, language)
    -> Explore (top 5 photos, locked)
    -> Verify (upload photo -> Verified; or Skip -> Unverified)
    -> Profile questions (basic, religion, work, salary, location, skin, height, body, goal)
    -> Match preferences (6 type screens + optional 7th sensitive off by default)
    -> Verified? check (Verified: badge & photos unlocked | Unverified: label & photos locked)
    -> Terms (agree -> Bio, disagree -> Main menu)
    -> Bio (optional, then Next or Skip)
    -> Congrats (text with emojis, auto-deleted after 3 s)
    -> Main menu (home — shows status label)
"""

from __future__ import annotations

import asyncio
import re
from typing import Optional

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from ..api_client import BackendApiClient
from ..config import Settings
from ..constants import (
    LANGUAGES,
    MAX_AGE,
    MAX_HEIGHT_M,
    MIN_AGE,
    MIN_HEIGHT_M,
    PREF_AGE_OPTIONS,
    PREF_GOAL_OPTIONS,
    PREF_LOCATION_OPTIONS,
    PREF_PHYSICAL_OPTIONS,
    PREF_RELIGION_OPTIONS,
    PREF_SENSITIVE_OPTIONS,
    PREF_WORK_MONEY_OPTIONS,
    STATE_PROFILE_COMPLETE,
    TOP_LIMIT,
    WORK_STATUS_HAS_WORK,
    WORK_STATUS_NO_WORK,
    WORK_STATUS_STUDENT,
)
from ..formatters import (
    format_bio_prompt,
    format_congrats,
    format_explore_empty,
    format_help,
    format_main_menu,
    format_matches_empty,
    format_profile_card,
    format_terms,
    format_verify_prompt,
    format_welcome,
)
from ..keyboards import (
    back_home_keyboard,
    bio_keyboard,
    explore_keyboard,
    language_keyboard,
    main_menu_keyboard,
    matches_keyboard,
    pref_age_keyboard,
    pref_goal_keyboard,
    pref_location_keyboard,
    pref_physical_keyboard,
    pref_religion_keyboard,
    pref_sensitive_keyboard,
    pref_work_money_keyboard,
    profile_age_keyboard,
    profile_body_keyboard,
    profile_gender_keyboard,
    profile_goal_keyboard,
    profile_height_custom_keyboard,
    profile_height_keyboard,
    profile_location_keyboard,
    profile_name_keyboard,
    profile_religion_keyboard,
    profile_salary_custom_keyboard,
    profile_salary_keyboard,
    profile_skin_keyboard,
    profile_work_custom_keyboard,
    profile_work_keyboard,
    terms_keyboard,
    verify_keyboard,
)
from ..states import FlowStates
from ..storage import SessionStore, UserSession
from .helpers import delete_message_safe, edit_or_send, send_profile_card

router = Router(name="agar_flow")


# =====================================================================
# Screen navigation helpers
# =====================================================================

async def show_main_menu(
    target: Message,
    state: FSMContext,
    session: UserSession,
) -> Message:
    await state.clear()
    return await target.answer(
        format_main_menu(session),
        reply_markup=main_menu_keyboard(is_verified=session.is_verified),
    )


async def show_explore(
    target: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
    *,
    onboarding: bool,
    refresh: bool = True,
) -> None:
    if onboarding:
        await state.set_state(FlowStates.exploring_onboarding)
        await state.update_data(in_onboarding=True)

    if refresh:
        limit = TOP_LIMIT if onboarding else None
        profiles = await api.get_explore(session, limit=limit)
        # During onboarding Explore, photos are always shown as locked if unverified
        if onboarding and not session.is_verified:
            for p in profiles:
                p["photos_locked"] = True
                p["photo_url"] = ""
                p["photo_file_id"] = ""
        session.explore_profiles = profiles
        session.explore_index = 0
        await store.save(session)

    profiles = session.explore_profiles
    if not profiles:
        await target.answer(
            format_explore_empty(onboarding=onboarding, lang=session.language),
            reply_markup=explore_keyboard(
                index=0,
                total=0,
                onboarding=onboarding,
                is_verified=session.is_verified,
            ),
        )
        return

    idx = max(0, min(session.explore_index, len(profiles) - 1))
    profile = profiles[idx]
    title = "🔍 Explore (Top 5)" if onboarding else "🔍 Explore"
    viewer_unlocked = session.is_verified and not (onboarding and not session.is_verified)
    text = format_profile_card(
        profile,
        index=idx,
        total=len(profiles),
        title=title,
        viewer_is_verified=viewer_unlocked,
        lang=session.language,
    )
    await send_profile_card(
        target,
        text,
        profile,
        explore_keyboard(
            index=idx,
            total=len(profiles),
            onboarding=onboarding,
            is_verified=session.is_verified,
        ),
        viewer_is_verified=viewer_unlocked,
    )


async def show_verify(
    target: Message,
    state: FSMContext,
    session: UserSession,
    *,
    onboarding: bool,
) -> None:
    await state.set_state(FlowStates.verifying_photo)
    await state.update_data(verify_onboarding=onboarding)
    await target.answer(
        format_verify_prompt(onboarding=onboarding, lang=session.language),
        reply_markup=verify_keyboard(onboarding=onboarding),
    )


async def start_profile_questions(
    target: Message,
    state: FSMContext,
    session: UserSession,
    *,
    suggested_name: str = "",
) -> None:
    await state.set_state(FlowStates.profile_name)
    await state.update_data(suggested_name=suggested_name)
    await target.answer(
        "👤 <b>Profile — Name</b>\n\nEnter your name, tap your Telegram name, or tap <b>Skip</b>:",
        reply_markup=profile_name_keyboard(suggested_name),
    )


async def _ask_age(target: Message, state: FSMContext) -> None:
    await state.set_state(FlowStates.profile_age)
    await target.answer(
        "🎂 <b>Profile — Age (18+ only)</b>\n\n"
        "Select your age below or type it as a number.\n"
        "<i>Hard rule: You must be 18 or older to continue.</i>",
        reply_markup=profile_age_keyboard(),
    )


async def _ask_gender(target: Message, state: FSMContext) -> None:
    await state.set_state(FlowStates.profile_gender)
    await target.answer(
        "⚧ <b>Profile — Gender</b>\n\nSelect your gender or tap <b>Skip</b>:",
        reply_markup=profile_gender_keyboard(),
    )


async def _ask_religion(target: Message, state: FSMContext) -> None:
    await state.set_state(FlowStates.profile_religion)
    await target.answer(
        "⛪ <b>Profile — Religion</b>\n\nSelect your religion or tap <b>Skip</b>:",
        reply_markup=profile_religion_keyboard(),
    )


async def _ask_work(target: Message, state: FSMContext) -> None:
    await state.set_state(FlowStates.profile_work)
    await target.answer(
        "💼 <b>Profile — Work</b>\n\nAre you a student, have no work, or type your job name:",
        reply_markup=profile_work_keyboard(),
    )


async def _ask_salary(target: Message, state: FSMContext) -> None:
    await state.set_state(FlowStates.profile_salary)
    await target.answer(
        "💰 <b>Profile — Salary</b>\n\nChoose your monthly salary (1,000+ to 100,000 ETB), enter custom, or tap <b>Skip</b>:",
        reply_markup=profile_salary_keyboard(),
    )


async def _ask_location(target: Message, state: FSMContext) -> None:
    await state.set_state(FlowStates.profile_location)
    await target.answer(
        "📍 <b>Profile — Location</b>\n\nChoose your city, All Ethiopia, Not Ethiopia (abroad), or tap <b>Skip</b>:",
        reply_markup=profile_location_keyboard(),
    )


async def _ask_skin(target: Message, state: FSMContext) -> None:
    await state.set_state(FlowStates.profile_skin)
    await target.answer(
        "✨ <b>Profile — Skin</b>\n\nSelect your skin tone or tap <b>Skip</b>:",
        reply_markup=profile_skin_keyboard(),
    )


async def _ask_height(target: Message, state: FSMContext) -> None:
    await state.set_state(FlowStates.profile_height)
    await target.answer(
        "📏 <b>Profile — Height</b>\n\nChoose your height (1.5 to 2.1 m), enter custom, or tap <b>Skip</b>:",
        reply_markup=profile_height_keyboard(),
    )


async def _ask_body(target: Message, state: FSMContext) -> None:
    await state.set_state(FlowStates.profile_body)
    await target.answer(
        "🏃 <b>Profile — Body (Optional)</b>\n\nSelect your body type or tap <b>Skip</b>:",
        reply_markup=profile_body_keyboard(),
    )


async def _ask_goal(target: Message, state: FSMContext) -> None:
    await state.set_state(FlowStates.profile_goal)
    await target.answer(
        "🎯 <b>Profile — Relationship Goal</b>\n\nWhat are you looking for?",
        reply_markup=profile_goal_keyboard(),
    )


# Match preferences screens (6 types + optional 7th sensitive)
async def _ask_pref_age(
    target: Message, state: FSMContext, session: UserSession, *, prefer_edit: bool = False
) -> None:
    await state.set_state(FlowStates.pref_age)
    await edit_or_send(
        target,
        "⚙️ <b>Match Preferences (1/6) — Age</b> <i>(pick one)</i>\n"
        "Always 18+",
        reply_markup=pref_age_keyboard(str(session.preferences.get("age") or "")),
        prefer_edit=prefer_edit,
    )


async def _ask_pref_physical(
    target: Message, state: FSMContext, session: UserSession, *, prefer_edit: bool = False
) -> None:
    await state.set_state(FlowStates.pref_physical)
    await edit_or_send(
        target,
        "⚙️ <b>Match Preferences (2/6) — Physical</b> <i>(pick many)</i>\n"
        "Select any options (OR within this type), then tap <b>Next</b> or <b>Skip</b>:",
        reply_markup=pref_physical_keyboard(list(session.preferences.get("physical") or [])),
        prefer_edit=prefer_edit,
    )


async def _ask_pref_work_money(
    target: Message, state: FSMContext, session: UserSession, *, prefer_edit: bool = False
) -> None:
    await state.set_state(FlowStates.pref_work_money)
    await edit_or_send(
        target,
        "⚙️ <b>Match Preferences (3/6) — Work and Money</b> <i>(pick many)</i>\n"
        "Select any options, then tap <b>Next</b> or <b>Skip</b>:",
        reply_markup=pref_work_money_keyboard(list(session.preferences.get("work_and_money") or [])),
        prefer_edit=prefer_edit,
    )


async def _ask_pref_location(
    target: Message, state: FSMContext, session: UserSession, *, prefer_edit: bool = False
) -> None:
    await state.set_state(FlowStates.pref_location)
    await edit_or_send(
        target,
        "⚙️ <b>Match Preferences (4/6) — Location</b> <i>(pick many)</i>\n"
        "Select any cities/regions, then tap <b>Next</b> or <b>Skip</b>:",
        reply_markup=pref_location_keyboard(list(session.preferences.get("location") or [])),
        prefer_edit=prefer_edit,
    )


async def _ask_pref_goal(
    target: Message, state: FSMContext, session: UserSession, *, prefer_edit: bool = False
) -> None:
    await state.set_state(FlowStates.pref_goal)
    await edit_or_send(
        target,
        "⚙️ <b>Match Preferences (5/6) — Relationship Goal</b> <i>(pick many)</i>\n"
        "Select any goals, then tap <b>Next</b> or <b>Skip</b>:",
        reply_markup=pref_goal_keyboard(list(session.preferences.get("relationship_goal") or [])),
        prefer_edit=prefer_edit,
    )


async def _ask_pref_religion(
    target: Message, state: FSMContext, session: UserSession, *, prefer_edit: bool = False
) -> None:
    await state.set_state(FlowStates.pref_religion)
    await edit_or_send(
        target,
        "⚙️ <b>Match Preferences (6/6) — Religion</b> <i>(pick many)</i>\n"
        "Select any religions, optionally open the private Sensitive filter, then tap <b>Done</b> or <b>Skip</b>:",
        reply_markup=pref_religion_keyboard(
            list(session.preferences.get("religion") or []),
            sensitive_enabled=bool(session.preferences.get("sensitive_enabled", False)),
        ),
        prefer_edit=prefer_edit,
    )


async def _ask_pref_sensitive(
    target: Message, state: FSMContext, session: UserSession, *, prefer_edit: bool = False
) -> None:
    await state.set_state(FlowStates.pref_sensitive)
    await edit_or_send(
        target,
        "🔒 <b>7. Sensitive (Optional — off by default)</b>\n"
        "<i>Private, never shown on profiles.</i>",
        reply_markup=pref_sensitive_keyboard(
            enabled=bool(session.preferences.get("sensitive_enabled", False)),
            selected=list(session.preferences.get("sensitive") or []),
            self_status=str(session.profile.get("sensitive_status") or ""),
        ),
        prefer_edit=prefer_edit,
    )


async def _after_preferences_done(
    target: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
) -> None:
    """Flowchart branch: Match preferences done -> Verified? -> Terms, bio, congrats -> Main menu."""
    await store.save(session)
    await api.save_profile(session)
    await api.save_preferences(session)

    # Verified? check:
    # - Verified -> Badge, photos unlocked
    # - Unverified -> Label, photos locked
    # Same next steps for both: Terms -> Bio -> Congrats -> Main menu
    await state.set_state(FlowStates.terms)
    await target.answer(
        format_terms(is_verified=session.is_verified, in_flow=True, lang=session.language),
        reply_markup=terms_keyboard(in_flow=True),
    )


async def _finish_bio_with_congrats(
    target: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
    settings: Settings,
) -> None:
    """Congrats (text with emojis, auto-deleted after 3 s) -> Main menu (home)."""
    session.mark_profile_complete()
    await store.save(session)
    await api.sync_user(session)
    await api.save_profile(session)
    await api.save_preferences(session)

    await state.clear()
    congrats_msg = await target.answer(format_congrats(session.language))
    delay = max(0.0, float(settings.congrats_delete_seconds))
    if delay > 0:
        await asyncio.sleep(delay)
    await delete_message_safe(congrats_msg)
    await show_main_menu(target, state, session)


async def show_matches(
    target: Message,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
    *,
    refresh: bool = True,
) -> None:
    if refresh:
        matches = await api.get_matches(session, limit=TOP_LIMIT)
        session.matches_profiles = matches[:TOP_LIMIT]
        session.matches_index = 0
        await store.save(session)

    matches = session.matches_profiles
    if not matches:
        await target.answer(
            format_matches_empty(session.language),
            reply_markup=back_home_keyboard(),
        )
        return

    idx = max(0, min(session.matches_index, len(matches) - 1))
    profile = matches[idx]
    text = format_profile_card(
        profile,
        index=idx,
        total=len(matches),
        title="💖 Matches (Top 5)",
        viewer_is_verified=session.is_verified,
        lang=session.language,
    )
    await send_profile_card(
        target,
        text,
        profile,
        matches_keyboard(
            index=idx,
            total=len(matches),
            is_verified=session.is_verified,
        ),
        viewer_is_verified=session.is_verified,
    )


# =====================================================================
# 1. COMMANDS (5 ONLY: /start, /explore, /verify, /terms, /help)
# =====================================================================

@router.message(CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if message.from_user is None:
        return
    await state.clear()
    session = await store.get(message.from_user.id)
    await store.save(session)
    await api.sync_user(session)
    await state.set_state(FlowStates.choosing_language)
    await message.answer(
        format_welcome(session.language),
        reply_markup=language_keyboard(),
    )


@router.message(Command("explore"))
async def cmd_explore(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if message.from_user is None:
        return
    await state.clear()
    session = await store.get(message.from_user.id)
    await show_explore(
        message,
        state,
        store,
        api,
        session,
        onboarding=(session.state != STATE_PROFILE_COMPLETE),
        refresh=True,
    )


@router.message(Command("verify"))
async def cmd_verify(
    message: Message,
    state: FSMContext,
    store: SessionStore,
) -> None:
    if message.from_user is None:
        return
    await state.clear()
    session = await store.get(message.from_user.id)
    await show_verify(
        message,
        state,
        session,
        onboarding=(session.state != STATE_PROFILE_COMPLETE),
    )


@router.message(Command("terms"))
async def cmd_terms(
    message: Message,
    state: FSMContext,
    store: SessionStore,
) -> None:
    if message.from_user is None:
        return
    await state.clear()
    session = await store.get(message.from_user.id)
    await message.answer(
        format_terms(is_verified=session.is_verified, in_flow=False, lang=session.language),
        reply_markup=terms_keyboard(in_flow=False),
    )


@router.message(Command("help"))
async def cmd_help(
    message: Message,
    state: FSMContext,
    store: SessionStore,
) -> None:
    if message.from_user is None:
        return
    await state.clear()
    session = await store.get(message.from_user.id)
    await message.answer(
        format_help(session.language),
        reply_markup=back_home_keyboard(),
    )


# =====================================================================
# 2. START -> LANGUAGE -> EXPLORE (or MAIN MENU if already complete)
# =====================================================================

@router.callback_query(F.data.startswith("lang:"))
async def cb_choose_language(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    lang = callback.data.split(":", 1)[1]
    if lang not in LANGUAGES:
        lang = "en"
    session = await store.get(callback.from_user.id)
    session.language = lang
    await store.save(session)
    await api.sync_user(session)
    await callback.answer()

    if session.state == STATE_PROFILE_COMPLETE:
        await show_main_menu(callback.message, state, session)
    else:
        await show_explore(
            callback.message,
            state,
            store,
            api,
            session,
            onboarding=True,
            refresh=True,
        )


# =====================================================================
# 3. EXPLORE NAVIGATION & TRANSITION TO VERIFY
# =====================================================================

@router.callback_query(F.data.startswith("explore:nav:"))
async def cb_explore_nav(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    parts = callback.data.split(":")
    mode = parts[2]
    idx = int(parts[3])
    session = await store.get(callback.from_user.id)
    session.explore_index = max(0, idx)
    await store.save(session)
    await callback.answer()
    await show_explore(
        callback.message,
        state,
        store,
        api,
        session,
        onboarding=(mode == "ob"),
        refresh=False,
    )


@router.callback_query(F.data.in_({"flow:verify", "flow:skip_explore"}))
async def cb_explore_to_verify(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    await callback.answer()
    await show_verify(callback.message, state, session, onboarding=True)


# =====================================================================
# 4. VERIFY (UPLOAD PHOTO -> VERIFIED, OR SKIP)
# =====================================================================

@router.callback_query(F.data == "verify:skip")
async def cb_verify_skip(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    await callback.answer("Continuing as Unverified")
    await start_profile_questions(
        callback.message,
        state,
        session,
        suggested_name=callback.from_user.first_name or "",
    )


async def _handle_verify_photo_bytes(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    image_bytes: bytes,
    file_id: str,
    mime_type: str = "image/jpeg",
) -> None:
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    await api.upload_verification_photo(session, image_bytes, file_id=file_id, mime_type=mime_type)
    await api.sync_user(session)

    data = await state.get_data()
    in_onboarding = bool(data.get("verify_onboarding", session.state != STATE_PROFILE_COMPLETE))

    await message.answer("✅ <b>Verified!</b> Your badge is active and photos are now unlocked.")
    if in_onboarding:
        await start_profile_questions(
            message,
            state,
            session,
            suggested_name=message.from_user.first_name or "",
        )
    else:
        await show_main_menu(message, state, session)


@router.message(FlowStates.verifying_photo, F.photo)
async def msg_verify_photo(
    message: Message,
    state: FSMContext,
    bot: Bot,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if not message.photo:
        return
    photo = message.photo[-1]
    image_bytes = b""
    try:
        file = await bot.get_file(photo.file_id)
        if file.file_path:
            buf = await bot.download_file(file.file_path)
            if buf is not None:
                image_bytes = buf.read()
    except Exception:
        image_bytes = b""
    await _handle_verify_photo_bytes(
        message, state, store, api, image_bytes, file_id=photo.file_id, mime_type="image/jpeg"
    )


@router.message(FlowStates.verifying_photo, F.document)
async def msg_verify_document(
    message: Message,
    state: FSMContext,
    bot: Bot,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if not message.document:
        return
    mime = (message.document.mime_type or "").lower()
    if not mime.startswith("image/"):
        await message.answer("⚠️ Please upload an image photo (JPG or PNG).")
        return
    image_bytes = b""
    try:
        file = await bot.get_file(message.document.file_id)
        if file.file_path:
            buf = await bot.download_file(file.file_path)
            if buf is not None:
                image_bytes = buf.read()
    except Exception:
        image_bytes = b""
    await _handle_verify_photo_bytes(
        message, state, store, api, image_bytes, file_id=message.document.file_id, mime_type=mime
    )


@router.message(FlowStates.verifying_photo)
async def msg_verify_non_photo(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    in_onboarding = bool(data.get("verify_onboarding", True))
    await message.answer(
        "📸 Please send a photo to get <b>Verified</b>.",
        reply_markup=verify_keyboard(onboarding=in_onboarding),
    )


# =====================================================================
# 5. PROFILE QUESTIONS
#    Basic (Name, Age 18+, Gender) -> Religion -> Work -> Salary
#    -> Location -> Skin -> Height -> Body -> Goal
# =====================================================================

@router.callback_query(FlowStates.profile_name, F.data == "prof:name:use_tg")
async def cb_prof_name_use_tg(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    session.profile["name"] = callback.from_user.first_name or "Member"
    await store.save(session)
    await callback.answer()
    await _ask_age(callback.message, state)


@router.callback_query(FlowStates.profile_name, F.data == "prof:name:skip")
async def cb_prof_name_skip(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message is None:
        return
    await callback.answer("Skipped")
    await _ask_age(callback.message, state)


@router.message(FlowStates.profile_name, F.text)
async def msg_prof_name(message: Message, state: FSMContext, store: SessionStore) -> None:
    if message.from_user is None:
        return
    name = (message.text or "").strip()
    if len(name) < 1 or len(name) > 60:
        await message.answer("⚠️ Please enter a valid name (1–60 characters).")
        return
    session = await store.get(message.from_user.id)
    session.profile["name"] = name
    await store.save(session)
    await _ask_age(message, state)


# Age — HARD 18+ check
def _parse_age(raw: str) -> Optional[int]:
    cleaned = raw.strip()
    if not cleaned.isdigit():
        return None
    return int(cleaned)


@router.callback_query(FlowStates.profile_age, F.data.startswith("prof:age:"))
async def cb_prof_age(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    age = _parse_age(callback.data.split(":", 2)[2])
    if age is None or age < MIN_AGE or age > MAX_AGE:
        await callback.answer("🔞 18+ only! You must be at least 18.", show_alert=True)
        return
    session = await store.get(callback.from_user.id)
    session.profile["age"] = age
    await store.save(session)
    await callback.answer()
    await _ask_gender(callback.message, state)


@router.message(FlowStates.profile_age, F.text)
async def msg_prof_age(message: Message, state: FSMContext, store: SessionStore) -> None:
    if message.from_user is None:
        return
    age = _parse_age(message.text or "")
    if age is None:
        await message.answer("⚠️ Please enter a valid age number (18–99) or tap a button.")
        return
    if age < MIN_AGE:
        await message.answer(
            "🔞 <b>18+ Only</b>\n\nSorry, Agar is strictly for adults aged <b>18 and older</b>. "
            "You cannot continue if you are under 18."
        )
        return
    if age > MAX_AGE:
        await message.answer("⚠️ Please enter a valid age between 18 and 99.")
        return
    session = await store.get(message.from_user.id)
    session.profile["age"] = age
    await store.save(session)
    await _ask_gender(message, state)


# Gender
@router.callback_query(FlowStates.profile_gender, F.data.startswith("prof:gender:"))
async def cb_prof_gender(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    val = callback.data.split(":", 2)[2]
    if val != "skip":
        session = await store.get(callback.from_user.id)
        session.profile["gender"] = val
        await store.save(session)
    await callback.answer()
    await _ask_religion(callback.message, state)


# Religion
@router.callback_query(FlowStates.profile_religion, F.data.startswith("prof:religion:"))
async def cb_prof_religion(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    val = callback.data.split(":", 2)[2]
    if val != "skip":
        session = await store.get(callback.from_user.id)
        session.profile["religion"] = val
        await store.save(session)
    await callback.answer()
    await _ask_work(callback.message, state)


# Work (Student, No work, or job name)
@router.callback_query(FlowStates.profile_work, F.data.startswith("prof:work:"))
async def cb_prof_work(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    val = callback.data.split(":", 2)[2]
    if val == "custom":
        await state.set_state(FlowStates.profile_work_custom)
        await callback.answer()
        await callback.message.answer(
            "💼 Type your <b>job name</b> (e.g. Engineer, Doctor, Designer):",
            reply_markup=profile_work_custom_keyboard(),
        )
        return
    if val != "skip":
        session = await store.get(callback.from_user.id)
        if val == WORK_STATUS_STUDENT:
            session.profile["work_status"] = WORK_STATUS_STUDENT
            session.profile["work"] = WORK_STATUS_STUDENT
        elif val == WORK_STATUS_NO_WORK:
            session.profile["work_status"] = WORK_STATUS_NO_WORK
            session.profile["work"] = WORK_STATUS_NO_WORK
        await store.save(session)
    await callback.answer()
    await _ask_salary(callback.message, state)


@router.callback_query(FlowStates.profile_work_custom, F.data == "prof:work:skip")
async def cb_prof_work_custom_skip(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message is None:
        return
    await callback.answer("Skipped")
    await _ask_salary(callback.message, state)


@router.message(FlowStates.profile_work, F.text)
@router.message(FlowStates.profile_work_custom, F.text)
async def msg_prof_work(message: Message, state: FSMContext, store: SessionStore) -> None:
    if message.from_user is None:
        return
    job = (message.text or "").strip()
    if not job or len(job) > 80:
        await message.answer("⚠️ Please enter a valid job name (1–80 characters).")
        return
    session = await store.get(message.from_user.id)
    low = job.lower()
    if low == "student":
        session.profile["work_status"] = WORK_STATUS_STUDENT
        session.profile["work"] = WORK_STATUS_STUDENT
    elif low in ("no work", "none", "unemployed"):
        session.profile["work_status"] = WORK_STATUS_NO_WORK
        session.profile["work"] = WORK_STATUS_NO_WORK
    else:
        session.profile["work_status"] = WORK_STATUS_HAS_WORK
        session.profile["work"] = job
    await store.save(session)
    await _ask_salary(message, state)


# Salary (1,000+ up to 100,000, or custom)
@router.callback_query(FlowStates.profile_salary, F.data.startswith("prof:salary:"))
async def cb_prof_salary(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    val = callback.data.split(":", 2)[2]
    if val == "custom":
        await state.set_state(FlowStates.profile_salary_custom)
        await callback.answer()
        await callback.message.answer(
            "💰 Type your monthly salary in ETB (e.g. <code>15000</code>):",
            reply_markup=profile_salary_custom_keyboard(),
        )
        return
    if val != "skip" and val.isdigit():
        session = await store.get(callback.from_user.id)
        session.profile["salary"] = int(val)
        await store.save(session)
    await callback.answer()
    await _ask_location(callback.message, state)


@router.callback_query(FlowStates.profile_salary_custom, F.data == "prof:salary:skip")
async def cb_prof_salary_custom_skip(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message is None:
        return
    await callback.answer("Skipped")
    await _ask_location(callback.message, state)


@router.message(FlowStates.profile_salary, F.text)
@router.message(FlowStates.profile_salary_custom, F.text)
async def msg_prof_salary(message: Message, state: FSMContext, store: SessionStore) -> None:
    if message.from_user is None:
        return
    digits = re.sub(r"[^\d]", "", message.text or "")
    if not digits:
        await message.answer("⚠️ Please enter a numeric salary (e.g. <code>15000</code>).")
        return
    salary = int(digits)
    if salary < 0 or salary > 100_000_000:
        await message.answer("⚠️ Please enter a realistic salary amount.")
        return
    session = await store.get(message.from_user.id)
    session.profile["salary"] = salary
    await store.save(session)
    await _ask_location(message, state)


# Location
@router.callback_query(FlowStates.profile_location, F.data.startswith("prof:location:"))
async def cb_prof_location(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    val = callback.data.split(":", 2)[2]
    if val != "skip":
        session = await store.get(callback.from_user.id)
        session.profile["location"] = val
        await store.save(session)
    await callback.answer()
    await _ask_skin(callback.message, state)


# Skin
@router.callback_query(FlowStates.profile_skin, F.data.startswith("prof:skin:"))
async def cb_prof_skin(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    val = callback.data.split(":", 2)[2]
    if val != "skip":
        session = await store.get(callback.from_user.id)
        session.profile["skin"] = val
        await store.save(session)
    await callback.answer()
    await _ask_height(callback.message, state)


# Height (1.5 to 2.1 m, or custom)
@router.callback_query(FlowStates.profile_height, F.data.startswith("prof:height:"))
async def cb_prof_height(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    val = callback.data.split(":", 2)[2]
    if val == "custom":
        await state.set_state(FlowStates.profile_height_custom)
        await callback.answer()
        await callback.message.answer(
            "📏 Type your height in meters (e.g. <code>1.75</code>):",
            reply_markup=profile_height_custom_keyboard(),
        )
        return
    if val != "skip":
        try:
            h = float(val)
            session = await store.get(callback.from_user.id)
            session.profile["height"] = round(h, 2)
            await store.save(session)
        except ValueError:
            pass
    await callback.answer()
    await _ask_body(callback.message, state)


@router.callback_query(FlowStates.profile_height_custom, F.data == "prof:height:skip")
async def cb_prof_height_custom_skip(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message is None:
        return
    await callback.answer("Skipped")
    await _ask_body(callback.message, state)


@router.message(FlowStates.profile_height, F.text)
@router.message(FlowStates.profile_height_custom, F.text)
async def msg_prof_height(message: Message, state: FSMContext, store: SessionStore) -> None:
    if message.from_user is None:
        return
    raw = (message.text or "").strip().lower().replace("m", "").replace("cm", "").strip()
    try:
        h = float(raw)
        if h > 10:  # Allow cm input like 175 -> 1.75 m
            h = h / 100.0
    except ValueError:
        await message.answer("⚠️ Please enter height in meters (e.g. <code>1.75</code>).")
        return
    if h < MIN_HEIGHT_M or h > MAX_HEIGHT_M:
        await message.answer(
            f"⚠️ Please enter height between <code>{MIN_HEIGHT_M:.1f}</code> and <code>{MAX_HEIGHT_M:.1f}</code> m."
        )
        return
    session = await store.get(message.from_user.id)
    session.profile["height"] = round(h, 2)
    await store.save(session)
    await _ask_body(message, state)


# Body
@router.callback_query(FlowStates.profile_body, F.data.startswith("prof:body:"))
async def cb_prof_body(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    val = callback.data.split(":", 2)[2]
    if val != "skip":
        session = await store.get(callback.from_user.id)
        session.profile["body"] = val
        await store.save(session)
    await callback.answer()
    await _ask_goal(callback.message, state)


# Goal -> enters Match Preferences (Screen 1: Age)
@router.callback_query(FlowStates.profile_goal, F.data.startswith("prof:goal:"))
async def cb_prof_goal(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    val = callback.data.split(":", 2)[2]
    session = await store.get(callback.from_user.id)
    if val != "skip":
        session.profile["goal"] = val
        await store.save(session)
    await api.save_profile(session)
    await callback.answer()
    await _ask_pref_age(callback.message, state, session)


# =====================================================================
# 6. MATCH PREFERENCES (6 TYPE SCREENS + OPTIONAL 7TH SENSITIVE)
# =====================================================================

def _toggle_list_option(current: list[str], value: str, allowed: tuple[str, ...]) -> list[str]:
    if value not in allowed:
        return current
    items = list(current)
    if value in items:
        items.remove(value)
    else:
        items.append(value)
    return items


# Screen 1: Age (pick one)
@router.callback_query(FlowStates.pref_age, F.data.startswith("pref:age:"))
async def cb_pref_age(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    parts = callback.data.split(":", 3)
    action = parts[2]
    session = await store.get(callback.from_user.id)

    if action == "pick" and len(parts) == 4 and parts[3] in PREF_AGE_OPTIONS:
        session.preferences["age"] = parts[3]
        await store.save(session)
        await callback.answer(parts[3])
        await _ask_pref_age(callback.message, state, session, prefer_edit=True)
        return

    if action == "skip":
        session.preferences["age"] = ""
        await store.save(session)

    await callback.answer()
    await _ask_pref_physical(callback.message, state, session)


# Screen 2: Physical (pick many)
@router.callback_query(FlowStates.pref_physical, F.data.startswith("pref:physical:"))
async def cb_pref_physical(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    parts = callback.data.split(":", 3)
    action = parts[2]
    session = await store.get(callback.from_user.id)

    if action == "toggle" and len(parts) == 4:
        session.preferences["physical"] = _toggle_list_option(
            list(session.preferences.get("physical") or []),
            parts[3],
            PREF_PHYSICAL_OPTIONS,
        )
        await store.save(session)
        await callback.answer()
        await _ask_pref_physical(callback.message, state, session, prefer_edit=True)
        return

    if action == "skip":
        session.preferences["physical"] = []
        await store.save(session)

    await callback.answer()
    await _ask_pref_work_money(callback.message, state, session)


# Screen 3: Work and money (pick many)
@router.callback_query(FlowStates.pref_work_money, F.data.startswith("pref:work:"))
async def cb_pref_work_money(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    parts = callback.data.split(":", 3)
    action = parts[2]
    session = await store.get(callback.from_user.id)

    if action == "toggle" and len(parts) == 4:
        session.preferences["work_and_money"] = _toggle_list_option(
            list(session.preferences.get("work_and_money") or []),
            parts[3],
            PREF_WORK_MONEY_OPTIONS,
        )
        await store.save(session)
        await callback.answer()
        await _ask_pref_work_money(callback.message, state, session, prefer_edit=True)
        return

    if action == "skip":
        session.preferences["work_and_money"] = []
        await store.save(session)

    await callback.answer()
    await _ask_pref_location(callback.message, state, session)


# Screen 4: Location (pick many)
@router.callback_query(FlowStates.pref_location, F.data.startswith("pref:location:"))
async def cb_pref_location(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    parts = callback.data.split(":", 3)
    action = parts[2]
    session = await store.get(callback.from_user.id)

    if action == "toggle" and len(parts) == 4:
        session.preferences["location"] = _toggle_list_option(
            list(session.preferences.get("location") or []),
            parts[3],
            PREF_LOCATION_OPTIONS,
        )
        await store.save(session)
        await callback.answer()
        await _ask_pref_location(callback.message, state, session, prefer_edit=True)
        return

    if action == "skip":
        session.preferences["location"] = []
        await store.save(session)

    await callback.answer()
    await _ask_pref_goal(callback.message, state, session)


# Screen 5: Relationship goal (pick many)
@router.callback_query(FlowStates.pref_goal, F.data.startswith("pref:goal:"))
async def cb_pref_goal(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    parts = callback.data.split(":", 3)
    action = parts[2]
    session = await store.get(callback.from_user.id)

    if action == "toggle" and len(parts) == 4:
        session.preferences["relationship_goal"] = _toggle_list_option(
            list(session.preferences.get("relationship_goal") or []),
            parts[3],
            PREF_GOAL_OPTIONS,
        )
        await store.save(session)
        await callback.answer()
        await _ask_pref_goal(callback.message, state, session, prefer_edit=True)
        return

    if action == "skip":
        session.preferences["relationship_goal"] = []
        await store.save(session)

    await callback.answer()
    await _ask_pref_religion(callback.message, state, session)


# Screen 6: Religion (pick many — last type screen: Done -> Verified? -> Terms)
@router.callback_query(FlowStates.pref_religion, F.data.startswith("pref:religion:"))
async def cb_pref_religion(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    parts = callback.data.split(":", 3)
    action = parts[2]
    session = await store.get(callback.from_user.id)

    if action == "toggle" and len(parts) == 4:
        session.preferences["religion"] = _toggle_list_option(
            list(session.preferences.get("religion") or []),
            parts[3],
            PREF_RELIGION_OPTIONS,
        )
        await store.save(session)
        await callback.answer()
        await _ask_pref_religion(callback.message, state, session, prefer_edit=True)
        return

    if action == "skip":
        session.preferences["religion"] = []
        await store.save(session)

    await callback.answer()
    await _after_preferences_done(callback.message, state, store, api, session)


# Optional Screen 7: Sensitive (off by default, private)
@router.callback_query(FlowStates.pref_religion, F.data == "pref:sensitive:open")
async def cb_pref_sensitive_open(
    callback: CallbackQuery, state: FSMContext, store: SessionStore
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    await callback.answer()
    await _ask_pref_sensitive(callback.message, state, session)


@router.callback_query(FlowStates.pref_sensitive, F.data.startswith("pref:sensitive:"))
async def cb_pref_sensitive(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    parts = callback.data.split(":", 3)
    action = parts[2]
    session = await store.get(callback.from_user.id)

    if action == "toggle_enable":
        new_enabled = not bool(session.preferences.get("sensitive_enabled", False))
        session.preferences["sensitive_enabled"] = new_enabled
        if not new_enabled:
            session.preferences["sensitive"] = []
        await store.save(session)
        await callback.answer()
        await _ask_pref_sensitive(callback.message, state, session, prefer_edit=True)
        return

    if action == "toggle" and len(parts) == 4:
        session.preferences["sensitive_enabled"] = True
        session.preferences["sensitive"] = _toggle_list_option(
            list(session.preferences.get("sensitive") or []),
            parts[3],
            PREF_SENSITIVE_OPTIONS,
        )
        await store.save(session)
        await callback.answer()
        await _ask_pref_sensitive(callback.message, state, session, prefer_edit=True)
        return

    if action == "self" and len(parts) == 4 and parts[3] in PREF_SENSITIVE_OPTIONS:
        session.profile["sensitive_status"] = parts[3]
        await store.save(session)
        await callback.answer("Saved privately")
        await _ask_pref_sensitive(callback.message, state, session, prefer_edit=True)
        return

    if action == "skip":
        session.preferences["sensitive_enabled"] = False
        session.preferences["sensitive"] = []
        await store.save(session)

    await callback.answer()
    await _after_preferences_done(callback.message, state, store, api, session)


# =====================================================================
# 7. TERMS (Agree continues -> Bio; Disagree goes home)
# =====================================================================

@router.callback_query(F.data == "terms:agree")
async def cb_terms_agree(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    await api.accept_terms(session)
    await callback.answer("Terms accepted")
    await state.set_state(FlowStates.bio)
    await callback.message.answer(
        format_bio_prompt(str(session.profile.get("bio") or ""), lang=session.language),
        reply_markup=bio_keyboard(),
    )


@router.callback_query(F.data == "terms:disagree")
async def cb_terms_disagree(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    await callback.answer("Returned to Main Menu")
    await show_main_menu(callback.message, state, session)


@router.callback_query(F.data == "terms:agree_standalone")
async def cb_terms_agree_standalone(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    await api.accept_terms(session)
    await callback.answer("Terms accepted")
    await show_main_menu(callback.message, state, session)


# =====================================================================
# 8. BIO (optional, then Next or Skip) -> CONGRATS (3s auto-delete) -> HOME
# =====================================================================

@router.message(FlowStates.bio, F.text)
async def msg_bio_text(
    message: Message,
    state: FSMContext,
    store: SessionStore,
) -> None:
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    if not session.terms_accepted:
        await state.set_state(FlowStates.terms)
        await message.answer(
            format_terms(is_verified=session.is_verified, in_flow=True, lang=session.language),
            reply_markup=terms_keyboard(in_flow=True),
        )
        return
    bio = (message.text or "").strip()
    if len(bio) > 500:
        await message.answer("⚠️ Please keep your bio under 500 characters.")
        return
    session.profile["bio"] = bio
    await store.save(session)
    await message.answer(
        format_bio_prompt(bio, lang=session.language),
        reply_markup=bio_keyboard(),
    )


@router.callback_query(FlowStates.bio, F.data == "bio:next")
async def cb_bio_next(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if not session.terms_accepted:
        await state.set_state(FlowStates.terms)
        await callback.answer("Please accept Terms first", show_alert=True)
        await callback.message.answer(
            format_terms(is_verified=session.is_verified, in_flow=True, lang=session.language),
            reply_markup=terms_keyboard(in_flow=True),
        )
        return
    await callback.answer()
    await _finish_bio_with_congrats(
        callback.message, state, store, api, session, settings
    )


@router.callback_query(FlowStates.bio, F.data == "bio:skip")
async def cb_bio_skip(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    settings: Settings,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    if not session.terms_accepted:
        await state.set_state(FlowStates.terms)
        await callback.answer("Please accept Terms first", show_alert=True)
        await callback.message.answer(
            format_terms(is_verified=session.is_verified, in_flow=True, lang=session.language),
            reply_markup=terms_keyboard(in_flow=True),
        )
        return
    session.profile["bio"] = ""
    await store.save(session)
    await callback.answer("Skipped")
    await _finish_bio_with_congrats(
        callback.message, state, store, api, session, settings
    )


# =====================================================================
# 9. MAIN MENU (HOME) ACTIONS
#    Matches (top 5), Explore, Verify, Edit profile, Help, Terms
# =====================================================================

@router.callback_query(F.data == "menu:home")
async def cb_menu_home(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    session = await store.get(callback.from_user.id)
    await callback.answer()
    await show_main_menu(callback.message, state, session)


@router.callback_query(F.data == "menu:matches")
async def cb_menu_matches(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    await state.clear()
    session = await store.get(callback.from_user.id)
    await callback.answer()
    await show_matches(callback.message, store, api, session, refresh=True)


@router.callback_query(F.data.startswith("matches:nav:"))
async def cb_matches_nav(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None or callback.data is None:
        return
    idx = int(callback.data.split(":", 2)[2])
    session = await store.get(callback.from_user.id)
    session.matches_index = max(0, idx)
    await store.save(session)
    await callback.answer()
    await show_matches(callback.message, store, api, session, refresh=False)


@router.callback_query(F.data == "menu:explore")
async def cb_menu_explore(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    await state.clear()
    session = await store.get(callback.from_user.id)
    await callback.answer()
    await show_explore(
        callback.message,
        state,
        store,
        api,
        session,
        onboarding=False,
        refresh=True,
    )


@router.callback_query(F.data == "menu:verify")
async def cb_menu_verify(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    await state.clear()
    session = await store.get(callback.from_user.id)
    await callback.answer()
    await show_verify(callback.message, state, session, onboarding=False)


@router.callback_query(F.data == "menu:edit_profile")
async def cb_menu_edit_profile(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    """Main menu -> Edit profile: restarts the profile & preference screens."""
    if callback.from_user is None or callback.message is None:
        return
    await state.clear()
    session = await store.get(callback.from_user.id)
    await callback.answer()
    await start_profile_questions(
        callback.message,
        state,
        session,
        suggested_name=callback.from_user.first_name or "",
    )


@router.callback_query(F.data == "menu:help")
async def cb_menu_help(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    await state.clear()
    session = await store.get(callback.from_user.id)
    await callback.answer()
    await callback.message.answer(
        format_help(session.language),
        reply_markup=back_home_keyboard(),
    )


@router.callback_query(F.data == "menu:terms")
async def cb_menu_terms(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    if callback.from_user is None or callback.message is None:
        return
    await state.clear()
    session = await store.get(callback.from_user.id)
    await callback.answer()
    await callback.message.answer(
        format_terms(is_verified=session.is_verified, in_flow=False, lang=session.language),
        reply_markup=terms_keyboard(in_flow=False),
    )
