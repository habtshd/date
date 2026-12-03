"""Exact demonstration workflow handlers for the Agar dating bot.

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
import logging
from io import BytesIO
from typing import Any, Optional

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api_client import ApiError, BackendApiClient
from ..constants import (
    EFFECT_CONFETTI,
    EFFECT_HEART,
    MAX_AGE,
    MAX_HEIGHT_M,
    MIN_AGE,
    MIN_HEIGHT_M,
    PREF_GOAL_OPTIONS,
    PREF_LOCATION_OPTIONS,
    PREF_PHYSICAL_OPTIONS,
    PREF_RELIGION_OPTIONS,
    PREF_SENSITIVE_OPTIONS,
    PREF_WORK_MONEY_OPTIONS,
    STATE_PROFILE_COMPLETE,
    STATE_VERIFIED,
    TOP_LIMIT,
    WORK_STATUS_HAS_WORK,
    WORK_STATUS_NO_WORK,
    WORK_STATUS_STUDENT,
)
from ..formatters import (
    format_flow_bio_prompt,
    format_flow_congrats,
    format_flow_help,
    format_flow_main_menu,
    format_flow_profile_card,
    format_flow_terms,
    format_flow_verify_prompt,
    format_flow_welcome,
    pe,
)
from ..keyboards import (
    flow_age_keyboard,
    flow_bio_keyboard,
    flow_body_keyboard,
    flow_explore_keyboard,
    flow_gender_keyboard,
    flow_goal_keyboard,
    flow_height_keyboard,
    flow_job_name_keyboard,
    flow_language_keyboard,
    flow_location_keyboard,
    flow_main_menu_keyboard,
    flow_matches_keyboard,
    flow_name_keyboard,
    flow_pref_age_keyboard,
    flow_pref_goal_keyboard,
    flow_pref_location_keyboard,
    flow_pref_physical_keyboard,
    flow_pref_religion_keyboard,
    flow_pref_sensitive_keyboard,
    flow_pref_work_money_keyboard,
    flow_religion_keyboard,
    flow_salary_keyboard,
    flow_skin_keyboard,
    flow_terms_keyboard,
    flow_verify_keyboard,
    flow_work_keyboard,
    ibtn,
)
from ..matching import find_top_matches, sanitize_profile_for_viewer
from ..states import OnboardingStates, VerificationStates
from ..storage import SessionStore, UserSession
from .helpers import (
    _delete_message_best_effort,
    rich_answer,
    send_or_swipe_card,
)

router = Router(name="flow")
logger = logging.getLogger(__name__)


async def _ensure_backend_session(
    event: Message | CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> UserSession:
    """Get or initialize the Telegram user session and authenticate silently with backend."""
    user = event.from_user
    assert user is not None
    session = await store.get(user.id)
    if not session.access_token or not session.user_id:
        try:
            await api.telegram_init(
                session,
                telegram_user_id=user.id,
                username=user.username,
                first_name=user.first_name,
                language=session.language,
            )
        except Exception as exc:
            logger.debug("telegram_init fallback (offline/local session): %s", exc)
    return session


def _build_profile_payload(session: UserSession) -> dict[str, Any]:
    draft = dict(session.profile_draft or {})
    first_name = str(draft.get("name") or draft.get("firstName") or "Member")
    gender_raw = str(draft.get("gender") or "").upper()
    payload: dict[str, Any] = {
        "firstName": first_name,
        "fullName": first_name,
        "name": first_name,
        "age": draft.get("age"),
        "gender": gender_raw if gender_raw in ("MALE", "FEMALE") else draft.get("gender"),
        "religion": draft.get("religion") or "",
        "workStatus": draft.get("work_status") or draft.get("workStatus") or "",
        "work": draft.get("work") or "",
        "jobName": draft.get("work") or "",
        "salary": draft.get("salary"),
        "location": draft.get("location") or "Addis Ababa",
        "city": draft.get("location") or "Addis Ababa",
        "skin": draft.get("skin") or "",
        "height": draft.get("height"),
        "body": draft.get("body") or "",
        "goal": draft.get("goal") or "",
        "relationshipGoal": draft.get("goal") or "Long term",
        "bio": draft.get("bio") or "",
        "language": session.language or "en",
        "termsAccepted": session.terms_accepted,
        "state": session.user_state,
    }
    return {k: v for k, v in payload.items() if v is not None}


def _build_preferences_payload(session: UserSession) -> dict[str, Any]:
    prefs = dict(session.preferences_draft or {})
    return {
        "agePref": prefs.get("age_pref") or "Any",
        "age_pref": prefs.get("age_pref") or "Any",
        "physical": list(prefs.get("physical") or []),
        "workMoney": list(prefs.get("work_money") or []),
        "work_money": list(prefs.get("work_money") or []),
        "locations": list(prefs.get("locations") or []),
        "goals": list(prefs.get("goals") or []),
        "religions": list(prefs.get("religions") or []),
        "sensitiveEnabled": bool(prefs.get("sensitive_enabled", False)),
        "sensitive_enabled": bool(prefs.get("sensitive_enabled", False)),
        "sensitive": list(prefs.get("sensitive") or []),
    }


async def _sync_profile_and_prefs(session: UserSession, api: BackendApiClient) -> None:
    if not session.access_token:
        return
    try:
        await api.save_profile(session, _build_profile_payload(session), is_update=session.has_profile)
    except Exception as exc:
        logger.debug("save_profile sync warning: %s", exc)
    try:
        await api.save_preferences(session, _build_preferences_payload(session))
    except Exception as exc:
        logger.debug("save_preferences sync warning: %s", exc)


async def _fetch_explore_profiles(
    session: UserSession,
    api: BackendApiClient,
    *,
    limit: Optional[int] = None,
) -> list[dict[str, Any]]:
    raw: list[dict[str, Any]] = []
    try:
        raw = await api.get_discovery(session, preview_only=(limit == TOP_LIMIT))
    except Exception as exc:
        logger.debug("discovery fetch warning: %s", exc)
    sanitized = [
        sanitize_profile_for_viewer(p, viewer_is_verified=session.is_verified)
        for p in raw
        if (p.get("age") is None or int(float(p.get("age"))) >= MIN_AGE)
    ]
    if limit is not None:
        return sanitized[:limit]
    return sanitized


async def _send_main_menu(
    target: Message,
    session: UserSession,
    state: FSMContext,
) -> None:
    await state.clear()
    await rich_answer(
        target,
        format_flow_main_menu(
            is_verified=session.is_verified,
            profile=session.profile_draft,
            lang=session.language,
        ),
        reply_markup=flow_main_menu_keyboard(is_verified=session.is_verified),
    )


async def _show_explore_card(
    target: Message,
    session: UserSession,
    store: SessionStore,
    *,
    onboarding_mode: bool = False,
    edit_in_place: bool = False,
) -> None:
    profiles = session.discovery_profiles or []
    if not profiles:
        kb = (
            InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Verify with Photo", "flow:step:verify", emoji="🪪", style="success")],
                    [ibtn("Continue to Profile ⏭️", "flow:skip:verify")],
                ]
            )
            if onboarding_mode
            else InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("Home", "flow:home", emoji="🏠", style="primary")]]
            )
        )
        await rich_answer(
            target,
            f"{pe('🔍')} <b>Explore</b>\n\nNo profiles are available right now.",
            reply_markup=kb,
        )
        return

    idx = session.discovery_index % len(profiles)
    session.discovery_index = idx
    await store.save(session)

    prof = profiles[idx]
    viewer_verified = False if onboarding_mode else session.is_verified
    photo_url = (prof.get("photo_url") or prof.get("photoUrl")) if viewer_verified else None
    text = format_flow_profile_card(
        prof,
        idx,
        len(profiles),
        viewer_is_verified=viewer_verified,
        mode_label="Explore (Top 5 Preview)" if onboarding_mode else "Explore",
    )
    kb = flow_explore_keyboard(
        idx,
        len(profiles),
        onboarding_mode=onboarding_mode,
        viewer_verified=viewer_verified,
        target_user_id=str(prof.get("user_id") or prof.get("userId") or ""),
    )
    await send_or_swipe_card(
        target,
        text,
        photo_url=photo_url,
        reply_markup=kb,
        edit_in_place=edit_in_place,
    )


async def _show_match_card(
    target: Message,
    session: UserSession,
    store: SessionStore,
    *,
    edit_in_place: bool = False,
) -> None:
    matches = session.matches_cache or []
    if not matches:
        await rich_answer(
            target,
            f"{pe('💘')} <b>Matches (Top 5)</b>\n\n"
            "No candidates matched your current filters yet.\n\n"
            "<blockquote>Try relaxing a filter in Edit Profile, or browse Explore!</blockquote>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        ibtn("Explore", "flow:explore", emoji="🔍", style="primary"),
                        ibtn("Edit Profile", "flow:edit_profile", emoji="✏️"),
                    ],
                    [ibtn("Home", "flow:home", emoji="🏠")],
                ]
            ),
        )
        return

    idx = session.matches_index % len(matches)
    session.matches_index = idx
    await store.save(session)

    prof = matches[idx]
    photo_url = (prof.get("photo_url") or prof.get("photoUrl")) if session.is_verified else None
    text = format_flow_profile_card(
        prof,
        idx,
        len(matches),
        viewer_is_verified=session.is_verified,
        mode_label="Top Match",
    )
    kb = flow_matches_keyboard(
        idx,
        len(matches),
        viewer_verified=session.is_verified,
        target_user_id=str(prof.get("user_id") or prof.get("userId") or ""),
    )
    await send_or_swipe_card(
        target,
        text,
        photo_url=photo_url,
        reply_markup=kb,
        edit_in_place=edit_in_place,
    )


# ---------------------------------------------------------------------------
# Step Prompts (Profile Questions & Match Preferences)
# ---------------------------------------------------------------------------

async def _prompt_verify(target: Message, state: FSMContext, *, onboarding_mode: bool) -> None:
    await state.set_state(VerificationStates.waiting_for_photo)
    await state.update_data(verify_onboarding=onboarding_mode)
    await rich_answer(
        target,
        format_flow_verify_prompt(onboarding_mode=onboarding_mode),
        reply_markup=flow_verify_keyboard(onboarding_mode=onboarding_mode),
    )


async def _prompt_name(target: Message, state: FSMContext, tg_first_name: str = "") -> None:
    await state.set_state(OnboardingStates.waiting_for_name)
    await rich_answer(
        target,
        f"{pe('👤')} <b>Profile (1/9) — Name</b>\n\nType your display name or pick a quick option below:",
        reply_markup=flow_name_keyboard(tg_first_name),
    )


async def _prompt_age(target: Message, state: FSMContext) -> None:
    await state.set_state(OnboardingStates.waiting_for_age)
    await rich_answer(
        target,
        f"{pe('🎂')} <b>Profile (2/9) — Age (18+ Only)</b>\n\nSelect or type your age (must be <b>18+</b>):",
        reply_markup=flow_age_keyboard(),
    )


async def _prompt_gender(target: Message, state: FSMContext) -> None:
    await state.set_state(OnboardingStates.waiting_for_gender)
    await rich_answer(
        target,
        f"{pe('⚧️')} <b>Profile (3/9) — Gender</b>\n\nSelect your gender:",
        reply_markup=flow_gender_keyboard(),
    )


async def _prompt_religion(target: Message, state: FSMContext) -> None:
    await state.set_state(OnboardingStates.waiting_for_religion)
    await rich_answer(
        target,
        f"⛪ <b>Profile (4/9) — Religion</b>\n\nSelect your religion:",
        reply_markup=flow_religion_keyboard(),
    )


async def _prompt_work(target: Message, state: FSMContext) -> None:
    await state.set_state(OnboardingStates.waiting_for_work_status)
    await rich_answer(
        target,
        f"💼 <b>Profile (5/9) — Work</b>\n\nSelect your work status:",
        reply_markup=flow_work_keyboard(),
    )


async def _prompt_salary(target: Message, state: FSMContext) -> None:
    await state.set_state(OnboardingStates.waiting_for_salary)
    await rich_answer(
        target,
        f"{pe('💰')} <b>Profile (6/9) — Monthly Salary (ETB)</b>\n\nSelect a range or enter a custom amount:",
        reply_markup=flow_salary_keyboard(),
    )


async def _prompt_location(target: Message, state: FSMContext) -> None:
    await state.set_state(OnboardingStates.waiting_for_location)
    await rich_answer(
        target,
        f"{pe('📍')} <b>Profile (7/9) — Location</b>\n\nWhere are you located?",
        reply_markup=flow_location_keyboard(),
    )


async def _prompt_skin(target: Message, state: FSMContext) -> None:
    await state.set_state(OnboardingStates.waiting_for_skin)
    await rich_answer(
        target,
        f"{pe('✨')} <b>Profile (8/9) — Skin Tone</b>\n\nSelect your skin tone:",
        reply_markup=flow_skin_keyboard(),
    )


async def _prompt_height(target: Message, state: FSMContext) -> None:
    await state.set_state(OnboardingStates.waiting_for_height)
    await rich_answer(
        target,
        f"📏 <b>Profile (9/9) — Height (meters)</b>\n\nSelect your height (1.5m – 2.1m) or enter custom:",
        reply_markup=flow_height_keyboard(),
    )


async def _prompt_body(target: Message, state: FSMContext) -> None:
    await state.set_state(OnboardingStates.waiting_for_body)
    await rich_answer(
        target,
        f"🧍 <b>Profile — Body Type (Optional)</b>\n\nSelect your body type or Skip:",
        reply_markup=flow_body_keyboard(),
    )


async def _prompt_goal(target: Message, state: FSMContext) -> None:
    await state.set_state(OnboardingStates.waiting_for_goal)
    await rich_answer(
        target,
        f"{pe('🎯')} <b>Profile — Relationship Goal</b>\n\nWhat are you looking for?",
        reply_markup=flow_goal_keyboard(),
    )


async def _prompt_pref_age(target: Message, state: FSMContext, session: UserSession) -> None:
    await state.set_state(OnboardingStates.waiting_for_pref_age)
    sel = str((session.preferences_draft or {}).get("age_pref") or "")
    await rich_answer(
        target,
        f"{pe('👤')} <b>Match Preferences (1/6) — Age</b> <i>(pick one)</i>\n\n"
        "• <b>Rule:—</b> Always <b>18+</b>",
        reply_markup=flow_pref_age_keyboard(sel),
    )


async def _prompt_pref_physical(
    target: Message,
    state: FSMContext,
    session: UserSession,
    *,
    edit_in_place: bool = False,
) -> None:
    await state.set_state(OnboardingStates.waiting_for_pref_physical)
    sel = set((session.preferences_draft or {}).get("physical") or [])
    text = (
        f"📏 <b>Match Preferences (2/6) — Physical</b> <i>(pick many)</i>\n\n"
        "Select any options that match (OR within this type):"
    )
    kb = flow_pref_physical_keyboard(sel)
    if edit_in_place:
        await target.edit_text(text, reply_markup=kb)
    else:
        await rich_answer(target, text, reply_markup=kb)


async def _prompt_pref_work_money(
    target: Message,
    state: FSMContext,
    session: UserSession,
    *,
    edit_in_place: bool = False,
) -> None:
    await state.set_state(OnboardingStates.waiting_for_pref_work_money)
    sel = set((session.preferences_draft or {}).get("work_money") or [])
    text = (
        f"💼 <b>Match Preferences (3/6) — Work &amp; Money</b> <i>(pick many)</i>\n\n"
        "Select preferred work or salary options:"
    )
    kb = flow_pref_work_money_keyboard(sel)
    if edit_in_place:
        await target.edit_text(text, reply_markup=kb)
    else:
        await rich_answer(target, text, reply_markup=kb)


async def _prompt_pref_location(
    target: Message,
    state: FSMContext,
    session: UserSession,
    *,
    edit_in_place: bool = False,
) -> None:
    await state.set_state(OnboardingStates.waiting_for_pref_location)
    sel = set((session.preferences_draft or {}).get("locations") or [])
    text = (
        f"{pe('📍')} <b>Match Preferences (4/6) — Location</b> <i>(pick many)</i>\n\n"
        "Select preferred cities or regions:"
    )
    kb = flow_pref_location_keyboard(sel)
    if edit_in_place:
        await target.edit_text(text, reply_markup=kb)
    else:
        await rich_answer(target, text, reply_markup=kb)


async def _prompt_pref_goal(
    target: Message,
    state: FSMContext,
    session: UserSession,
    *,
    edit_in_place: bool = False,
) -> None:
    await state.set_state(OnboardingStates.waiting_for_pref_goal)
    sel = set((session.preferences_draft or {}).get("goals") or [])
    text = (
        f"{pe('💖')} <b>Match Preferences (5/6) — Relationship Goal</b> <i>(pick many)</i>\n\n"
        "Select preferred relationship goals:"
    )
    kb = flow_pref_goal_keyboard(sel)
    if edit_in_place:
        await target.edit_text(text, reply_markup=kb)
    else:
        await rich_answer(target, text, reply_markup=kb)


async def _prompt_pref_religion(
    target: Message,
    state: FSMContext,
    session: UserSession,
    *,
    edit_in_place: bool = False,
) -> None:
    await state.set_state(OnboardingStates.waiting_for_pref_religion)
    sel = set((session.preferences_draft or {}).get("religions") or [])
    text = (
        f"⛪ <b>Match Preferences (6/6) — Religion</b> <i>(pick many)</i>\n\n"
        "Select preferred religions, or tap <b>Done</b>:"
    )
    kb = flow_pref_religion_keyboard(sel)
    if edit_in_place:
        await target.edit_text(text, reply_markup=kb)
    else:
        await rich_answer(target, text, reply_markup=kb)


async def _prompt_pref_sensitive(
    target: Message,
    state: FSMContext,
    session: UserSession,
    *,
    edit_in_place: bool = False,
) -> None:
    await state.set_state(OnboardingStates.waiting_for_pref_sensitive)
    prefs = session.preferences_draft or {}
    enabled = bool(prefs.get("sensitive_enabled", False))
    sel = set(prefs.get("sensitive") or [])
    text = (
        f"{pe('🔒')} <b>7. Sensitive Filter (Optional)</b>\n\n"
        "• <b>Default:—</b> Off by default\n"
        "• <b>Privacy:—</b> Private, <i>never shown on profiles</i>"
    )
    kb = flow_pref_sensitive_keyboard(enabled, sel)
    if edit_in_place:
        await target.edit_text(text, reply_markup=kb)
    else:
        await rich_answer(target, text, reply_markup=kb)


async def _prompt_terms(target: Message, state: FSMContext, session: UserSession) -> None:
    await state.set_state(OnboardingStates.waiting_for_terms)
    await rich_answer(
        target,
        format_flow_terms(is_verified=session.is_verified, lang=session.language),
        reply_markup=flow_terms_keyboard(show_agree=True),
    )


async def _prompt_bio(target: Message, state: FSMContext, session: UserSession) -> None:
    await state.set_state(OnboardingStates.waiting_for_bio)
    has_bio = bool((session.profile_draft or {}).get("bio"))
    await rich_answer(
        target,
        format_flow_bio_prompt(session.language),
        reply_markup=flow_bio_keyboard(has_bio=has_bio),
    )


async def _finish_onboarding_congrats_and_home(
    target: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
) -> None:
    """Save profile, show Congrats (auto-deleted after 3 s), then open Main Menu."""
    session.user_state = STATE_PROFILE_COMPLETE
    session.has_profile = True
    await store.save(session)
    await _sync_profile_and_prefs(session, api)

    congrats_msg = await rich_answer(
        target,
        format_flow_congrats(is_verified=session.is_verified, lang=session.language),
        message_effect_id=EFFECT_CONFETTI,
    )
    await asyncio.sleep(3)
    await _delete_message_best_effort(congrats_msg)
    await _send_main_menu(target, session, state)


# ---------------------------------------------------------------------------
# 5 Commands ONLY (/start, /explore, /verify, /terms, /help)
# ---------------------------------------------------------------------------

@router.message(CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await _ensure_backend_session(message, store, api)
    if session.is_profile_complete:
        await _send_main_menu(message, session, state)
        return
    await state.set_state(OnboardingStates.waiting_for_language)
    await rich_answer(
        message,
        format_flow_welcome(session.language),
        reply_markup=flow_language_keyboard(),
        message_effect_id=EFFECT_HEART,
    )


@router.message(Command("explore"))
async def cmd_explore(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await _ensure_backend_session(message, store, api)
    session.discovery_profiles = await _fetch_explore_profiles(session, api)
    session.discovery_index = 0
    await store.save(session)
    await _show_explore_card(message, session, store, onboarding_mode=False)


@router.message(Command("verify"))
async def cmd_verify(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    await _ensure_backend_session(message, store, api)
    await _prompt_verify(message, state, onboarding_mode=False)


@router.message(Command("terms"))
async def cmd_terms(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await _ensure_backend_session(message, store, api)
    await rich_answer(
        message,
        format_flow_terms(is_verified=session.is_verified, lang=session.language),
        reply_markup=flow_terms_keyboard(show_agree=not session.terms_accepted),
    )


@router.message(Command("help"))
async def cmd_help(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await _ensure_backend_session(message, store, api)
    await rich_answer(
        message,
        format_flow_help(session.language),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[ibtn("Home", "flow:home", emoji="🏠", style="primary")]]
        ),
    )


# ---------------------------------------------------------------------------
# Language -> Onboarding Explore (Top 5 Locked) -> Verify
# ---------------------------------------------------------------------------

@router.callback_query(F.data.startswith("flow:lang:"))
async def cb_select_language(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    lang = callback.data.split(":")[-1]
    session = await _ensure_backend_session(callback, store, api)
    session.language = "am" if lang == "am" else "en"
    returning_home = session.is_profile_complete
    if not returning_home:
        session.discovery_profiles = await _fetch_explore_profiles(session, api, limit=TOP_LIMIT)
        session.discovery_index = 0
    await store.save(session)

    if callback.message:
        if returning_home:
            await _send_main_menu(callback.message, session, state)
        else:
            await state.set_state(OnboardingStates.exploring_preview)
            await _show_explore_card(callback.message, session, store, onboarding_mode=True)
    await callback.answer("Language updated")


@router.callback_query(F.data == "flow:lang_menu")
async def cb_lang_menu(callback: CallbackQuery, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    if callback.message:
        await rich_answer(
            callback.message,
            format_flow_welcome(session.language),
            reply_markup=flow_language_keyboard(),
        )
    await callback.answer()


@router.callback_query(F.data == "flow:explore_onboarding")
async def cb_explore_onboarding(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await _ensure_backend_session(callback, store, api)
    session.discovery_profiles = await _fetch_explore_profiles(session, api, limit=TOP_LIMIT)
    session.discovery_index = 0
    await store.save(session)
    await state.set_state(OnboardingStates.exploring_preview)
    if callback.message:
        await _show_explore_card(callback.message, session, store, onboarding_mode=True)
    await callback.answer()


@router.callback_query(F.data.in_({"flow:exp:prev", "flow:exp:next"}))
async def cb_explore_nav(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    session = await store.get(callback.from_user.id)
    profiles = session.discovery_profiles or []
    if not profiles:
        await callback.answer("No profiles")
        return
    step = -1 if callback.data.endswith("prev") else 1
    session.discovery_index = (session.discovery_index + step) % len(profiles)
    await store.save(session)
    current_state = await state.get_state()
    onboarding_mode = current_state == OnboardingStates.exploring_preview.state
    if callback.message:
        await _show_explore_card(
            callback.message,
            session,
            store,
            onboarding_mode=onboarding_mode,
            edit_in_place=True,
        )
    await callback.answer()


@router.callback_query(F.data == "flow:step:verify")
async def cb_step_verify(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    session = await store.get(callback.from_user.id)
    onboarding_mode = not session.is_profile_complete
    if callback.message:
        await _prompt_verify(callback.message, state, onboarding_mode=onboarding_mode)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:verify")
async def cb_skip_verify(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    session = await store.get(callback.from_user.id)
    tg_name = callback.from_user.first_name or ""
    if callback.message:
        await _prompt_name(callback.message, state, tg_name)
    await callback.answer("Skipped verification")


@router.message(VerificationStates.waiting_for_photo, F.photo)
async def handle_verification_photo(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    bot: Bot,
) -> None:
    session = await _ensure_backend_session(message, store, api)
    photo = message.photo[-1]
    file_id = photo.file_id
    data = await state.get_data()
    onboarding_mode = bool(data.get("verify_onboarding", not session.is_profile_complete))

    # Best-effort upload photo bytes to S3 / Neon via backend
    photo_url = ""
    try:
        tg_file = await bot.get_file(file_id)
        if tg_file.file_path:
            buf = BytesIO()
            await bot.download_file(tg_file.file_path, destination=buf)
            uploaded = await api.upload_photo(session, buf.getvalue(), is_primary=True)
            photo_url = str(uploaded.get("url") or "")
    except Exception as exc:
        logger.debug("Photo S3 upload skipped/fallback: %s", exc)

    try:
        await api.verify_with_photo(session, photo_file_id=file_id, photo_url=photo_url)
    except Exception as exc:
        logger.debug("Backend verify_with_photo fallback: %s", exc)

    session.verification_status = "VERIFIED"
    if not session.is_profile_complete:
        session.user_state = STATE_VERIFIED
    session.photo_file_id = file_id
    if photo_url:
        session.photo_url = photo_url
    await store.save(session)

    await rich_answer(
        message,
        f"{pe('✅')} <b>Verified!</b>\n\nBadge unlocked and profile photos are now clear across Explore &amp; Matches.",
    )
    if onboarding_mode and not session.is_profile_complete:
        await _prompt_name(message, state, message.from_user.first_name or "")
    else:
        await _send_main_menu(message, session, state)


@router.message(VerificationStates.waiting_for_photo)
async def handle_verification_non_photo(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    onboarding_mode = bool(data.get("verify_onboarding", True))
    await rich_answer(
        message,
        f"{pe('📷')} Please upload a <b>photo</b> (or tap Skip) to continue.",
        reply_markup=flow_verify_keyboard(onboarding_mode=onboarding_mode),
    )


# ---------------------------------------------------------------------------
# Profile Questions (Name, Age 18+, Gender, Religion, Work, Salary, Location, Skin, Height, Body, Goal)
# ---------------------------------------------------------------------------

@router.callback_query(F.data == "flow:prof:name_tg")
async def cb_prof_name_tg(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    session.profile_draft["name"] = callback.from_user.first_name or "Member"
    await store.save(session)
    if callback.message:
        await _prompt_age(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:name")
async def cb_skip_name(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await _prompt_age(callback.message, state)
    await callback.answer()


@router.message(OnboardingStates.waiting_for_name)
async def msg_prof_name(message: Message, state: FSMContext, store: SessionStore) -> None:
    name = (message.text or "").strip()
    if len(name) < 2 or len(name) > 50:
        await rich_answer(
            message,
            "Please enter a valid name (2–50 characters), or tap Skip:",
            reply_markup=flow_name_keyboard(message.from_user.first_name or ""),
        )
        return
    session = await store.get(message.from_user.id)
    session.profile_draft["name"] = name
    await store.save(session)
    await _prompt_age(message, state)


@router.callback_query(F.data.startswith("flow:prof:age:"))
async def cb_prof_age(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    age = int(callback.data.split(":")[-1])
    if age < MIN_AGE:
        await callback.answer("18+ only!", show_alert=True)
        return
    session = await store.get(callback.from_user.id)
    session.profile_draft["age"] = age
    await store.save(session)
    if callback.message:
        await _prompt_gender(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:age")
async def cb_skip_age(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await _prompt_gender(callback.message, state)
    await callback.answer()


@router.message(OnboardingStates.waiting_for_age)
async def msg_prof_age(message: Message, state: FSMContext, store: SessionStore) -> None:
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await rich_answer(
            message,
            "Please enter a valid age number (18+) or pick a button:",
            reply_markup=flow_age_keyboard(),
        )
        return
    age = int(raw)
    if age < MIN_AGE:
        await rich_answer(
            message,
            "🔞 <b>18+ Only</b>\n\nYou must be at least <b>18 years old</b> to use Agar.",
            reply_markup=flow_age_keyboard(),
        )
        return
    if age > MAX_AGE:
        await rich_answer(
            message,
            f"Please enter an age between {MIN_AGE} and {MAX_AGE}:",
            reply_markup=flow_age_keyboard(),
        )
        return
    session = await store.get(message.from_user.id)
    session.profile_draft["age"] = age
    await store.save(session)
    await _prompt_gender(message, state)


@router.callback_query(F.data.startswith("flow:prof:gender:"))
async def cb_prof_gender(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    gender = callback.data.split(":")[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["gender"] = gender
    await store.save(session)
    if callback.message:
        await _prompt_religion(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:gender")
async def cb_skip_gender(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await _prompt_religion(callback.message, state)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:religion:"))
async def cb_prof_religion(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    religion = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["religion"] = religion
    await store.save(session)
    if callback.message:
        await _prompt_work(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:religion")
async def cb_skip_religion(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await _prompt_work(callback.message, state)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:work:"))
async def cb_prof_work(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    choice = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["work_status"] = choice
    if choice == WORK_STATUS_STUDENT:
        session.profile_draft["work"] = WORK_STATUS_STUDENT
        await store.save(session)
        if callback.message:
            await _prompt_salary(callback.message, state)
    elif choice == WORK_STATUS_NO_WORK:
        session.profile_draft["work"] = WORK_STATUS_NO_WORK
        await store.save(session)
        if callback.message:
            await _prompt_salary(callback.message, state)
    else:
        session.profile_draft["work_status"] = WORK_STATUS_HAS_WORK
        await store.save(session)
        await state.set_state(OnboardingStates.waiting_for_job_name)
        if callback.message:
            await rich_answer(
                callback.message,
                "💼 <b>Job Name</b>\n\nType your job title or select a preset:",
                reply_markup=flow_job_name_keyboard(),
            )
    await callback.answer()


@router.callback_query(F.data == "flow:skip:work")
async def cb_skip_work(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await _prompt_salary(callback.message, state)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:job:"))
async def cb_prof_job(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    job = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["work_status"] = WORK_STATUS_HAS_WORK
    session.profile_draft["work"] = job
    await store.save(session)
    if callback.message:
        await _prompt_salary(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:job")
async def cb_skip_job(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await _prompt_salary(callback.message, state)
    await callback.answer()


@router.message(OnboardingStates.waiting_for_job_name)
async def msg_prof_job(message: Message, state: FSMContext, store: SessionStore) -> None:
    job = (message.text or "").strip()
    if len(job) < 2:
        await rich_answer(
            message,
            "Please enter your job title or pick a button:",
            reply_markup=flow_job_name_keyboard(),
        )
        return
    session = await store.get(message.from_user.id)
    session.profile_draft["work_status"] = WORK_STATUS_HAS_WORK
    session.profile_draft["work"] = job[:60]
    await store.save(session)
    await _prompt_salary(message, state)


@router.callback_query(F.data == "flow:prof:salary_custom")
async def cb_prof_salary_custom(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(OnboardingStates.waiting_for_salary_custom)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('💰')} Enter your monthly salary in ETB (e.g. <code>15000</code>):",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("Skip ⏭️", "flow:skip:salary")]]
            ),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:salary:"))
async def cb_prof_salary(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    sal = int(callback.data.split(":")[-1])
    session = await store.get(callback.from_user.id)
    session.profile_draft["salary"] = sal
    await store.save(session)
    if callback.message:
        await _prompt_location(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:salary")
async def cb_skip_salary(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await _prompt_location(callback.message, state)
    await callback.answer()


@router.message(OnboardingStates.waiting_for_salary_custom)
async def msg_prof_salary_custom(message: Message, state: FSMContext, store: SessionStore) -> None:
    digits = "".join(ch for ch in (message.text or "") if ch.isdigit())
    if not digits:
        await rich_answer(
            message,
            "Please enter a valid number in ETB (e.g. <code>20000</code>):",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("Skip ⏭️", "flow:skip:salary")]]
            ),
        )
        return
    session = await store.get(message.from_user.id)
    session.profile_draft["salary"] = int(digits)
    await store.save(session)
    await _prompt_location(message, state)


@router.callback_query(F.data.startswith("flow:prof:loc:"))
async def cb_prof_loc(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    loc = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["location"] = loc
    await store.save(session)
    if callback.message:
        await _prompt_skin(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:location")
async def cb_skip_loc(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await _prompt_skin(callback.message, state)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:skin:"))
async def cb_prof_skin(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    skin = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["skin"] = skin
    await store.save(session)
    if callback.message:
        await _prompt_height(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:skin")
async def cb_skip_skin(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await _prompt_height(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "flow:prof:height_custom")
async def cb_prof_height_custom(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(OnboardingStates.waiting_for_height_custom)
    if callback.message:
        await rich_answer(
            callback.message,
            "📏 Enter your height in meters (e.g. <code>1.75</code>):",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("Skip ⏭️", "flow:skip:height")]]
            ),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:height:"))
async def cb_prof_height(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    height = float(callback.data.split(":")[-1])
    session = await store.get(callback.from_user.id)
    session.profile_draft["height"] = height
    await store.save(session)
    if callback.message:
        await _prompt_body(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:height")
async def cb_skip_height(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await _prompt_body(callback.message, state)
    await callback.answer()


@router.message(OnboardingStates.waiting_for_height_custom)
async def msg_prof_height_custom(message: Message, state: FSMContext, store: SessionStore) -> None:
    try:
        h = float((message.text or "").strip().rstrip("m"))
    except ValueError:
        h = -1.0
    if h < MIN_HEIGHT_M or h > MAX_HEIGHT_M:
        await rich_answer(
            message,
            f"Please enter a height between {MIN_HEIGHT_M} and {MAX_HEIGHT_M} meters (e.g. <code>1.72</code>):",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("Skip ⏭️", "flow:skip:height")]]
            ),
        )
        return
    session = await store.get(message.from_user.id)
    session.profile_draft["height"] = round(h, 2)
    await store.save(session)
    await _prompt_body(message, state)


@router.callback_query(F.data.startswith("flow:prof:body:"))
async def cb_prof_body(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    body = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["body"] = body
    await store.save(session)
    if callback.message:
        await _prompt_goal(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:body")
async def cb_skip_body(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await _prompt_goal(callback.message, state)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:goal:"))
async def cb_prof_goal(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    goal = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["goal"] = goal
    await store.save(session)
    if callback.message:
        await _prompt_pref_age(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:goal")
async def cb_skip_goal(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    if callback.message:
        await _prompt_pref_age(callback.message, state, session)
    await callback.answer()


# ---------------------------------------------------------------------------
# Match Preferences (6 Type Screens + Optional 7th Sensitive Off By Default)
# ---------------------------------------------------------------------------

@router.callback_query(F.data.startswith("flow:pref:age:"))
async def cb_pref_age(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    choice = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.preferences_draft["age_pref"] = choice
    await store.save(session)
    if callback.message:
        await _prompt_pref_physical(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:pref_age")
async def cb_skip_pref_age(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    session.preferences_draft["age_pref"] = "Any"
    await store.save(session)
    if callback.message:
        await _prompt_pref_physical(callback.message, state, session)
    await callback.answer()


def _toggle_pref_item(
    session: UserSession,
    key: str,
    options: tuple[str, ...],
    index_str: str,
) -> None:
    idx = int(index_str)
    val = options[idx]
    current = list(session.preferences_draft.get(key) or [])
    if val in current:
        current.remove(val)
    else:
        current.append(val)
    session.preferences_draft[key] = current


@router.callback_query(F.data.startswith("flow:pref:phys:"))
async def cb_pref_phys_toggle(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    _toggle_pref_item(session, "physical", PREF_PHYSICAL_OPTIONS, callback.data.split(":")[-1])
    await store.save(session)
    if callback.message:
        await _prompt_pref_physical(callback.message, state, session, edit_in_place=True)
    await callback.answer()


@router.callback_query(F.data == "flow:pref:phys_next")
async def cb_pref_phys_next(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    if callback.message:
        await _prompt_pref_work_money(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:pref_physical")
async def cb_skip_pref_phys(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    session.preferences_draft["physical"] = []
    await store.save(session)
    if callback.message:
        await _prompt_pref_work_money(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:pref:work:"))
async def cb_pref_work_toggle(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    _toggle_pref_item(session, "work_money", PREF_WORK_MONEY_OPTIONS, callback.data.split(":")[-1])
    await store.save(session)
    if callback.message:
        await _prompt_pref_work_money(callback.message, state, session, edit_in_place=True)
    await callback.answer()


@router.callback_query(F.data == "flow:pref:work_next")
async def cb_pref_work_next(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    if callback.message:
        await _prompt_pref_location(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:pref_work")
async def cb_skip_pref_work(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    session.preferences_draft["work_money"] = []
    await store.save(session)
    if callback.message:
        await _prompt_pref_location(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:pref:loc:"))
async def cb_pref_loc_toggle(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    _toggle_pref_item(session, "locations", PREF_LOCATION_OPTIONS, callback.data.split(":")[-1])
    await store.save(session)
    if callback.message:
        await _prompt_pref_location(callback.message, state, session, edit_in_place=True)
    await callback.answer()


@router.callback_query(F.data == "flow:pref:loc_next")
async def cb_pref_loc_next(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    if callback.message:
        await _prompt_pref_goal(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:pref_loc")
async def cb_skip_pref_loc(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    session.preferences_draft["locations"] = []
    await store.save(session)
    if callback.message:
        await _prompt_pref_goal(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:pref:goal:"))
async def cb_pref_goal_toggle(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    _toggle_pref_item(session, "goals", PREF_GOAL_OPTIONS, callback.data.split(":")[-1])
    await store.save(session)
    if callback.message:
        await _prompt_pref_goal(callback.message, state, session, edit_in_place=True)
    await callback.answer()


@router.callback_query(F.data == "flow:pref:goal_next")
async def cb_pref_goal_next(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    if callback.message:
        await _prompt_pref_religion(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data == "flow:skip:pref_goal")
async def cb_skip_pref_goal(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    session.preferences_draft["goals"] = []
    await store.save(session)
    if callback.message:
        await _prompt_pref_religion(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:pref:rel:"))
async def cb_pref_rel_toggle(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    _toggle_pref_item(session, "religions", PREF_RELIGION_OPTIONS, callback.data.split(":")[-1])
    await store.save(session)
    if callback.message:
        await _prompt_pref_religion(callback.message, state, session, edit_in_place=True)
    await callback.answer()


@router.callback_query(F.data == "flow:pref:open_sens")
async def cb_pref_open_sens(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    if callback.message:
        await _prompt_pref_sensitive(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data == "flow:pref:sens_toggle")
async def cb_pref_sens_toggle(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    cur = bool(session.preferences_draft.get("sensitive_enabled", False))
    session.preferences_draft["sensitive_enabled"] = not cur
    if cur:
        session.preferences_draft["sensitive"] = []
    await store.save(session)
    if callback.message:
        await _prompt_pref_sensitive(callback.message, state, session, edit_in_place=True)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:pref:sens:"))
async def cb_pref_sens_item(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    _toggle_pref_item(session, "sensitive", PREF_SENSITIVE_OPTIONS, callback.data.split(":")[-1])
    await store.save(session)
    if callback.message:
        await _prompt_pref_sensitive(callback.message, state, session, edit_in_place=True)
    await callback.answer()


@router.callback_query(F.data == "flow:pref:done")
async def cb_pref_done(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Image 1 flow: Match preferences done -> Verified? check -> Terms, Bio, Congrats -> Main menu."""
    session = await _ensure_backend_session(callback, store, api)
    await _sync_profile_and_prefs(session, api)
    if callback.message:
        await _prompt_terms(callback.message, state, session)
    await callback.answer("Preferences saved")


# ---------------------------------------------------------------------------
# Terms -> Bio -> Congrats (3s auto-delete) -> Main Menu (Home)
# ---------------------------------------------------------------------------

@router.callback_query(F.data == "flow:terms:agree")
async def cb_terms_agree(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    session.terms_accepted = True
    await store.save(session)
    if callback.message:
        await _prompt_bio(callback.message, state, session)
    await callback.answer("Terms accepted")


@router.callback_query(F.data == "flow:terms:disagree")
async def cb_terms_disagree(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    """Rule: Terms disagree goes home."""
    session = await store.get(callback.from_user.id)
    session.terms_accepted = False
    await store.save(session)
    if callback.message:
        await _send_main_menu(callback.message, session, state)
    await callback.answer("Returned to Main Menu")


@router.message(OnboardingStates.waiting_for_bio)
async def msg_bio(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    bio = (message.text or "").strip()[:500]
    session = await store.get(message.from_user.id)
    session.profile_draft["bio"] = bio
    await store.save(session)
    await _finish_onboarding_congrats_and_home(message, state, store, api, session)


@router.callback_query(F.data.in_({"flow:bio:next", "flow:skip:bio"}))
async def cb_bio_finish(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await _ensure_backend_session(callback, store, api)
    if callback.message:
        await _finish_onboarding_congrats_and_home(callback.message, state, store, api, session)
    await callback.answer()


# ---------------------------------------------------------------------------
# Main Menu (Home) Actions
# ---------------------------------------------------------------------------

@router.callback_query(F.data == "flow:home")
async def cb_home(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await _ensure_backend_session(callback, store, api)
    if callback.message:
        await _send_main_menu(callback.message, session, state)
    await callback.answer()


@router.callback_query(F.data == "flow:explore")
async def cb_home_explore(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await _ensure_backend_session(callback, store, api)
    session.discovery_profiles = await _fetch_explore_profiles(session, api)
    session.discovery_index = 0
    await store.save(session)
    if callback.message:
        await _show_explore_card(callback.message, session, store, onboarding_mode=False)
    await callback.answer()


@router.callback_query(F.data == "flow:matches")
async def cb_home_matches(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await _ensure_backend_session(callback, store, api)
    matches: list[dict[str, Any]] = []
    try:
        matches = await api.get_top5_matches(session)
    except Exception:
        candidates = await _fetch_explore_profiles(session, api)
        matches = find_top_matches(
            _build_profile_payload(session),
            _build_preferences_payload(session),
            candidates,
            viewer_is_verified=session.is_verified,
            limit=TOP_LIMIT,
        )
    session.matches_cache = [
        sanitize_profile_for_viewer(m, viewer_is_verified=session.is_verified)
        for m in matches[:TOP_LIMIT]
    ]
    session.matches_index = 0
    await store.save(session)
    if callback.message:
        await _show_match_card(callback.message, session, store)
    await callback.answer()


@router.callback_query(F.data.in_({"flow:match:prev", "flow:match:next"}))
async def cb_match_nav(callback: CallbackQuery, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    matches = session.matches_cache or []
    if not matches:
        await callback.answer("No matches")
        return
    step = -1 if callback.data.endswith("prev") else 1
    session.matches_index = (session.matches_index + step) % len(matches)
    await store.save(session)
    if callback.message:
        await _show_match_card(callback.message, session, store, edit_in_place=True)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:like:"))
async def cb_flow_like(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    target_id = callback.data.split(":", 2)[-1]
    session = await _ensure_backend_session(callback, store, api)
    if not session.is_verified:
        await callback.answer("Verify with a photo first to send interest!", show_alert=True)
        return
    try:
        await api.like_user(session, target_id)
        await callback.answer("Interest sent 💖")
    except ApiError as exc:
        await callback.answer(exc.message[:180], show_alert=True)
    except Exception:
        await callback.answer("Interest recorded 💖")


@router.callback_query(F.data == "flow:edit_profile")
async def cb_edit_profile(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    await store.get(callback.from_user.id)
    if callback.message:
        await _prompt_name(callback.message, state, callback.from_user.first_name or "")
    await callback.answer()


@router.callback_query(F.data == "flow:help")
async def cb_home_help(callback: CallbackQuery, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    if callback.message:
        await rich_answer(
            callback.message,
            format_flow_help(session.language),
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn("Home", "flow:home", emoji="🏠", style="primary")]]
            ),
        )
    await callback.answer()


@router.callback_query(F.data == "flow:terms_view")
async def cb_home_terms(callback: CallbackQuery, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    if callback.message:
        await rich_answer(
            callback.message,
            format_flow_terms(is_verified=session.is_verified, lang=session.language),
            reply_markup=flow_terms_keyboard(show_agree=not session.terms_accepted),
        )
    await callback.answer()


@router.callback_query(F.data == "flow:noop")
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer()
