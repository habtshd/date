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
import copy
import logging
from html import escape
from io import BytesIO
from typing import Any, Awaitable, Optional

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, LinkPreviewOptions, Message, ReplyKeyboardRemove

from ..api_client import ApiError, BackendApiClient
from ..config import Settings
from ..formatters import fayda_already_used_text, fayda_review_text
from ..constants import SUPPORT_CONTACTS
from ..constants import (
    EFFECT_CONFETTI,
    EFFECT_HEART,
    MAX_AGE,
    MAX_HEIGHT_M,
    MIN_AGE,
    MIN_HEIGHT_M,
    PREF_GOAL_OPTIONS,
    PREF_EDUCATION_OPTIONS,
    EDUCATION_LEVELS,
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
    tr_label,
)
from ..fayda_qr import (
    FaydaQrError,
    decode_fayda_qr_from_image,
    format_fayda_extraction_table,
)
from ..formatters import (
    calculate_age,
    format_flow_bio_prompt,
    format_flow_congrats,
    format_flow_prefs_preview,
    format_flow_profile_preview,
    format_flow_help,
    format_flow_main_menu,
    format_flow_profile_card,
    format_flow_terms,
    format_flow_upload_photo_prompt,
    format_flow_verify_prompt,
    format_flow_welcome,
    normalize_ethiopian_phone,
    pe,
)
from ..keyboards import (
    CONTACT_SKIP_LABELS,
    flow_share_contact_keyboard,
    flow_age_keyboard,
    flow_bio_keyboard,
    flow_body_keyboard,
    flow_delete_confirm_keyboard,
    flow_explore_keyboard,
    flow_gender_keyboard,
    flow_goal_keyboard,
    flow_height_keyboard,
    flow_job_name_keyboard,
    flow_language_keyboard,
    flow_location_keyboard,
    flow_main_menu_keyboard,
    flow_settings_keyboard,
    flow_matches_keyboard,
    flow_name_keyboard,
    flow_photo_privacy_keyboard,
    flow_pref_age_keyboard,
    flow_pref_education_keyboard,
    flow_education_keyboard,
    edit_profile_menu_keyboard,
    edit_prefs_menu_keyboard,
    flow_pref_goal_keyboard,
    flow_pref_location_keyboard,
    flow_pref_physical_keyboard,
    flow_pref_religion_keyboard,
    flow_pref_sensitive_keyboard,
    flow_pref_work_money_keyboard,
    flow_profile_photo_keyboard,
    flow_religion_keyboard,
    flow_salary_keyboard,
    flow_skin_keyboard,
    flow_terms_keyboard,
    flow_verify_keyboard,
    flow_work_keyboard,
    ibtn,
    back_button,
)
from ..matching import find_top_matches, sanitize_profile_for_viewer
from ..states import OnboardingStates, VerificationStates
from ..connections import connected_user_ids, is_connected_with
from ..feed_photos import add_feed_photos
from ..telegraph import _UNGUESSABLE_PATH, TelegraphService
from ..storage import SessionStore, UserSession
from .helpers import (
    _delete_message_best_effort,
    _is_valid_remote_photo,
    _schedule_background,
    get_private_spoiler_photo,
    notify_interest_recipient,
    notify_photo_permission_request,
    register_chat_commands,
    resolve_target_telegram_id,
    rich_answer,
    send_bot_photo_or_message,
    send_or_swipe_card,
)

router = Router(name="flow")
logger = logging.getLogger(__name__)
_SYNCED_THIS_RUN: set[int] = set()


async def _ensure_backend_session(
    event: Message | CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> UserSession:
    """Get or initialize the Telegram user session and keep backend DB synced."""
    user = event.from_user
    assert user is not None
    session = await store.get(user.id)
    had_token = bool(session.access_token and session.user_id)
    if not had_token:
        try:
            init_data = await api.telegram_init(
                session,
                telegram_user_id=user.id,
                username=user.username,
                first_name=user.first_name,
                language=session.language,
            )
            # If user had completed onboarding locally before backend existed, push to DB now
            if session.is_profile_complete and isinstance(init_data, dict) and not init_data.get("profile"):
                _schedule_background(_sync_profile_and_prefs(session, api))
        except Exception as exc:
            logger.debug("telegram_init fallback (offline/local session): %s", exc)
    return session


def _build_profile_payload(session: UserSession) -> dict[str, Any]:
    draft = dict(session.profile_draft or {})
    first_name = str(draft.get("name") or draft.get("firstName") or "Member")
    gender_raw = str(draft.get("gender") or "").upper()
    payload: dict[str, Any] = {
        "telegramId": str(session.telegram_id),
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
        "education": draft.get("education") or "",
        "bio": draft.get("bio") or "",
        "photoFileId": session.photo_file_id or "",
        "photoUrl": session.photo_url or "",
        "photoVisibility": session.photo_visibility or "PUBLIC",
        "faydaLocked": bool(draft.get("fayda_locked", False)),
        "isVerified": session.is_verified,
        "language": session.language or "en",
        "termsAccepted": session.terms_accepted,
        "state": session.user_state,
    }
    return {k: v for k, v in payload.items() if v is not None}


def _build_preferences_payload(session: UserSession) -> dict[str, Any]:
    prefs = dict(session.preferences_draft or {})
    sens_list = list(prefs.get("sensitive") or [])
    sens_enabled = bool(prefs.get("sensitive_enabled", bool(sens_list)))
    return {
        "agePref": prefs.get("age_pref") or "Any",
        "age_pref": prefs.get("age_pref") or "Any",
        "physical": list(prefs.get("physical") or []),
        "workMoney": list(prefs.get("work_money") or []),
        "work_money": list(prefs.get("work_money") or []),
        "locations": list(prefs.get("locations") or []),
        "goals": list(prefs.get("goals") or []),
        "religions": list(prefs.get("religions") or []),
        "educations": list(prefs.get("educations") or []),
        "sensitiveEnabled": sens_enabled,
        "sensitive_enabled": sens_enabled,
        "sensitive": sens_list,
    }


async def _sync_profile_and_prefs(session: UserSession, api: BackendApiClient) -> None:
    if not session.access_token:
        return
    coros: list[Awaitable[Any]] = [
        api.save_profile(session, _build_profile_payload(session), is_update=session.has_profile),
        api.save_preferences(session, _build_preferences_payload(session)),
    ]
    if session.photo_visibility in ("PUBLIC", "PRIVATE"):
        coros.append(api.set_photo_privacy(session, session.photo_visibility))
    results = await asyncio.gather(*coros, return_exceptions=True)
    if not isinstance(results[0], Exception):
        _SYNCED_THIS_RUN.add(session.telegram_id)
    for idx, res in enumerate(results):
        if isinstance(res, Exception):
            label = ("save_profile", "save_preferences", "photo_privacy")[idx]
            logger.warning("%s sync warning: %s", label, res)


_LAST_SYNCED: dict[int, str] = {}


def _sync_fingerprint(session: UserSession) -> str:
    import json

    return json.dumps(
        [_build_profile_payload(session), _build_preferences_payload(session), session.photo_visibility],
        sort_keys=True,
        default=str,
    )


# Step buttons only work while the user is on that step; older buttons get a notice.
_STEP_BUTTON_STATES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("flow:prof:name_tg", ("waiting_for_name",)),
    ("flow:prof:age:", ("waiting_for_age",)),
    ("flow:prof:gender:", ("waiting_for_gender",)),
    ("flow:prof:religion:", ("waiting_for_religion",)),
    ("flow:prof:work:", ("waiting_for_work_status",)),
    ("flow:prof:job", ("waiting_for_job_name",)),
    ("flow:prof:salary", ("waiting_for_salary", "waiting_for_salary_custom")),
    ("flow:prof:loc:", ("waiting_for_location",)),
    ("flow:prof:skin:", ("waiting_for_skin",)),
    ("flow:prof:height", ("waiting_for_height", "waiting_for_height_custom")),
    ("flow:prof:body:", ("waiting_for_body",)),
    ("flow:prof:goal:", ("waiting_for_goal",)),
    ("flow:prof:edu:", ("waiting_for_education",)),
    ("flow:pref:skip:age", ("waiting_for_pref_age",)),
    ("flow:pref:skip:location", ("waiting_for_pref_location",)),
    ("flow:pref:skip:religion", ("waiting_for_pref_religion",)),
    ("flow:pref:skip:goal", ("waiting_for_pref_goal",)),
    ("flow:pref:skip:education", ("waiting_for_pref_education",)),
    ("flow:pref:skip:physical", ("waiting_for_pref_physical",)),
    ("flow:pref:skip:work", ("waiting_for_pref_work_money",)),
    ("flow:pref:skip:sensitive", ("waiting_for_pref_sensitive",)),
    ("flow:pref:age:", ("waiting_for_pref_age",)),
    ("flow:pref:phys", ("waiting_for_pref_physical",)),
    ("flow:pref:work", ("waiting_for_pref_work_money",)),
    ("flow:pref:loc", ("waiting_for_pref_location",)),
    ("flow:pref:rel", ("waiting_for_pref_religion",)),
    ("flow:pref:goal", ("waiting_for_pref_goal",)),
    ("flow:pref:edu", ("waiting_for_pref_education",)),
    ("flow:pref:sens", ("waiting_for_pref_sensitive",)),
    ("flow:pref:done", ("waiting_for_pref_education",)),
    ("flow:terms:agree", ("waiting_for_terms",)),
)


async def stale_button_middleware(handler, event, data):
    """Ignore taps on step buttons from messages the user has already moved past."""
    cb_data = getattr(event, "data", None) or ""
    state: FSMContext | None = data.get("state")
    if state is not None and cb_data.startswith("flow:"):
        allowed = next((states for prefix, states in _STEP_BUTTON_STATES if cb_data.startswith(prefix)), None)
        if allowed is not None:
            current = (await state.get_state()) or ""
            if current.split(":")[-1] not in allowed:
                try:
                    await event.answer("This button is from an earlier step. / ይህ ቁልፍ ያለፈ ነው።", show_alert=False)
                except Exception:
                    pass
                return None
    return await handler(event, data)


async def step_sync_middleware(handler, event, data):
    """Save onboarding answers to the backend (Neon) after a step, only when they changed."""
    result = await handler(event, data)
    store = data.get("store")
    api = data.get("api")
    user = getattr(event, "from_user", None)
    if store is None or api is None or user is None:
        return result
    try:
        session = await store.get(user.id)
        if session.access_token and (session.profile_draft or session.preferences_draft):
            fp = _sync_fingerprint(session)
            if _LAST_SYNCED.get(user.id) != fp:
                await _sync_profile_and_prefs(session, api)
                _LAST_SYNCED[user.id] = fp
    except Exception as exc:  # never break the bot flow over a sync problem
        logger.warning("step sync failed for %s: %s", getattr(user, "id", "?"), exc)
    return result


async def _ensure_synced_to_backend(session: UserSession, api: BackendApiClient) -> bool:
    """Re-hydrate backend DB from a completed UserSession (e.g. after backend restart)."""
    if session.telegram_id in _SYNCED_THIS_RUN:
        return True
    if not (session.is_profile_complete or session.has_profile):
        return False
    if not session.access_token or not session.user_id:
        try:
            draft = session.profile_draft or {}
            await api.telegram_init(
                session,
                telegram_user_id=session.telegram_id,
                first_name=str(draft.get("name") or "") or None,
                language=session.language,
            )
        except Exception as exc:
            logger.debug("telegram_init sync warning for %s: %s", session.telegram_id, exc)
            return False
    if not session.access_token:
        return False

    try:
        sync_coros: list[Awaitable[Any]] = [
            api.save_profile(session, _build_profile_payload(session), is_update=False),
            api.save_preferences(session, _build_preferences_payload(session)),
        ]
        if session.photo_visibility in ("PUBLIC", "PRIVATE"):
            sync_coros.append(api.set_photo_privacy(session, session.photo_visibility))
        sync_res = await asyncio.gather(*sync_coros, return_exceptions=True)
        if any(isinstance(r, Exception) for r in sync_res[:2]):
            raise next(r for r in sync_res[:2] if isinstance(r, Exception))
        _SYNCED_THIS_RUN.add(session.telegram_id)
        return True
    except Exception as exc:
        logger.debug("profile re-sync warning for %s: %s", session.telegram_id, exc)
        return False


async def sync_all_sessions_to_backend(store: SessionStore, api: BackendApiClient) -> int:
    """Push all completed SQLite user sessions to the backend DB at startup."""
    synced = 0
    sessions = await store.list_all()
    for sess in sessions:
        if sess.is_profile_complete or sess.has_profile:
            if await _ensure_synced_to_backend(sess, api):
                synced += 1
    if synced:
        logger.info("Synced %d completed user session(s) from SQLite to backend DB", synced)
    return synced


def _viewer_has_local_photo_permission(owner_sess: UserSession, viewer: UserSession) -> bool:
    """Return True if owner has locally granted this viewer access to their private photo."""
    if owner_sess.telegram_id == viewer.telegram_id:
        return True
    if viewer.telegram_id in (owner_sess.photo_allowed_tg_ids or []):
        return True
    if viewer.user_id and viewer.user_id in (owner_sess.photo_allowed_user_ids or []):
        return True
    return False


async def _merge_local_session_photo_state(
    viewer: UserSession,
    candidates: list[dict[str, Any]],
    store: Optional[SessionStore],
) -> list[dict[str, Any]]:
    """Preserve SQLite-stored photo permissions & media refs on backend discovery/match results."""
    if not candidates or store is None:
        return candidates
    all_sessions = await store.list_all()
    by_tg: dict[str, UserSession] = {str(s.telegram_id): s for s in all_sessions}
    by_uid: dict[str, UserSession] = {s.user_id: s for s in all_sessions if s.user_id}

    merged: list[dict[str, Any]] = []
    for raw in candidates:
        item = dict(raw)
        tg_key = str(item.get("telegram_id") or item.get("telegramId") or "").strip()
        uid_key = str(item.get("user_id") or item.get("userId") or "").strip()
        owner_sess = by_tg.get(tg_key) or by_uid.get(uid_key)
        if owner_sess is None and uid_key.startswith("usr-tg-"):
            owner_sess = by_tg.get(uid_key[7:])
        if owner_sess is not None:
            if not tg_key:
                item["telegramId"] = str(owner_sess.telegram_id)
            if _viewer_has_local_photo_permission(owner_sess, viewer):
                item["hasPhotoPermission"] = True
                item["has_photo_permission"] = True
                item["isPrivatePhoto"] = False
                item["is_private_photo"] = False
                item["photosLocked"] = False
                item["photos_locked"] = False
            if owner_sess.photo_file_id and not (item.get("photo_file_id") or item.get("photoFileId")):
                item["photoFileId"] = owner_sess.photo_file_id
            if owner_sess.photo_url and not (item.get("photo_url") or item.get("photoUrl")):
                item["photoUrl"] = owner_sess.photo_url
        merged.append(item)
    return merged


async def _sessions_to_candidate_profiles(
    viewer: UserSession,
    store: SessionStore,
) -> list[dict[str, Any]]:
    """Build sanitized candidate dicts directly from real SQLite sessions as DB fallback."""
    viewer_gender = str(
        (viewer.profile_draft or {}).get("gender") or viewer.fayda_gender or ""
    ).strip().upper()
    target_gender = "FEMALE" if viewer_gender == "MALE" else "MALE" if viewer_gender == "FEMALE" else ""
    out: list[dict[str, Any]] = []
    for cand in await store.list_all():
        if cand.telegram_id == viewer.telegram_id:
            continue
        if not (cand.is_profile_complete or cand.has_profile):
            continue
        draft = cand.profile_draft or {}
        age = draft.get("age")
        if age is not None:
            try:
                if int(float(age)) < MIN_AGE:
                    continue
            except (TypeError, ValueError):
                continue
        cand_gender = str(draft.get("gender") or cand.fayda_gender or "").strip().upper()
        if target_gender and cand_gender and cand_gender != target_gender:
            continue
        is_private_vis = (cand.photo_visibility or "PUBLIC").upper() == "PRIVATE"
        has_perm = (not is_private_vis) or _viewer_has_local_photo_permission(cand, viewer)
        out.append(
            {
                "userId": cand.user_id or f"usr-tg-{cand.telegram_id}",
                "telegramId": str(cand.telegram_id),
                "firstName": draft.get("name") or "Member",
                "name": draft.get("name") or "Member",
                "age": age,
                "gender": cand_gender or draft.get("gender") or "",
                "religion": draft.get("religion") or "",
                "workStatus": draft.get("work_status") or "",
                "work": draft.get("work") or "",
                "salary": draft.get("salary"),
                "location": draft.get("location") or "Addis Ababa",
                "city": draft.get("location") or "Addis Ababa",
                "skin": draft.get("skin") or "",
                "height": draft.get("height"),
                "body": draft.get("body") or "",
                "goal": draft.get("goal") or "",
                "relationshipGoal": draft.get("goal") or "",
                "bio": draft.get("bio") or "",
                "isVerified": cand.is_verified,
                "photoFileId": cand.photo_file_id or "",
                "photoUrl": cand.photo_url or "",
                "photoVisibility": "PRIVATE" if is_private_vis else "PUBLIC",
                "hasPhotoPermission": has_perm,
                "has_photo_permission": has_perm,
                "isPrivatePhoto": is_private_vis and not has_perm,
            }
        )
    return out


async def _fetch_explore_profiles(
    session: UserSession,
    api: BackendApiClient,
    *,
    limit: Optional[int] = None,
    store: Optional[SessionStore] = None,
) -> list[dict[str, Any]]:
    raw: list[dict[str, Any]] = []
    try:
        raw = await api.get_discovery(session, preview_only=(limit == TOP_LIMIT))
    except Exception as exc:
        logger.debug("discovery fetch warning: %s", exc)
    if raw and store is not None:
        try:
            raw = await _merge_local_session_photo_state(session, raw, store)
        except Exception as exc:
            logger.debug("local photo state merge warning: %s", exc)
    if not raw and store is not None:
        try:
            raw = await _sessions_to_candidate_profiles(session, store)
        except Exception as exc:
            logger.debug("SQLite discovery fallback warning: %s", exc)
    # People you're connected with don't show up in Explore until one of you disconnects.
    connected = connected_user_ids(session)
    sanitized = [
        sanitize_profile_for_viewer(p, viewer_is_verified=session.is_verified)
        for p in raw
        if (p.get("age") is None or int(float(p.get("age"))) >= MIN_AGE)
        and str(p.get("user_id") or p.get("userId") or "") not in connected
    ]
    if limit is not None:
        return sanitized[:limit]
    return sanitized


# Shared services for building the Explore page from places that only get a session
# (the main menu is sent from many handlers). Set once in create_dispatcher().
_EXPLORE_SERVICES: dict[str, Any] = {}


def configure_explore_services(
    *,
    api: BackendApiClient,
    store: SessionStore,
    telegraph: Optional[TelegraphService],
    game_url: str = "",
) -> None:
    _EXPLORE_SERVICES.update(api=api, store=store, telegraph=telegraph, game_url=game_url.strip())


def _configured_game_url() -> str:
    return str(_EXPLORE_SERVICES.get("game_url") or "").strip()


async def _refresh_explore_page(
    target: Message,
    session: UserSession,
    *,
    api: Optional[BackendApiClient] = None,
    store: Optional[SessionStore] = None,
    telegraph: Optional[TelegraphService] = None,
    background: bool = False,
) -> str:
    """Rebuild this user's አጋር ፈልግ Instant View page; returns its URL ('' if unavailable).

    ``background``: running beside other handlers, so only the page URL is saved (and only
    if it changed), on a freshly loaded session, never overwriting newer changes.

    The page is edited in place, so the URL saved in the session stays valid.
    """
    api = api or _EXPLORE_SERVICES.get("api")
    store = store or _EXPLORE_SERVICES.get("store")
    telegraph = telegraph or _EXPLORE_SERVICES.get("telegraph")
    bot_obj = getattr(target, "bot", None)
    if api is None or telegraph is None or bot_obj is None or not session.is_profile_complete:
        return session.explore_page_url or ""
    try:
        profiles = await _fetch_explore_profiles(session, api, store=store)
        session.discovery_profiles = profiles
        session.discovery_index = 0
        if not profiles:
            return ""
        # Clear copies of public photos, blurred copies of private ones.
        await add_feed_photos(bot_obj, api, profiles, wait=12.0 if background else 3.5)
        me = await bot_obj.me()
        url = await telegraph.publish_feed_page(
            str(session.telegram_id),
            profiles,
            bot_username=me.username or "",
            lang=session.language,
            existing_url=session.explore_page_url or None,
        )
    except Exception as exc:
        logger.debug("Explore page refresh failed: %s", exc)
        return session.explore_page_url or ""
    if url:
        changed = url != session.explore_page_url
        session.explore_page_url = url
        if store is not None and background:
            if changed:
                fresh = await store.get(session.telegram_id)
                fresh.explore_page_url = url
                await store.save(fresh)
        elif store is not None:
            await store.save(session)
    return url or session.explore_page_url or ""


def _reusable_explore_url(session: UserSession) -> str:
    """The saved Explore page URL if it can be edited in place (so it stays the same)."""
    url = session.explore_page_url or ""
    prefix = "https://telegra.ph/"
    if url.startswith(prefix) and _UNGUESSABLE_PATH.search(url[len(prefix):].strip("/")):
        return url
    return ""


_BACKGROUND_REFRESHES: set[asyncio.Task] = set()


def _refresh_explore_page_later(target: Message, session: UserSession) -> None:
    async def run() -> None:
        try:
            await asyncio.wait_for(_refresh_explore_page(target, copy.copy(session), background=True), 20.0)
        except Exception as exc:
            logger.debug("Background Explore refresh failed: %s", exc)

    task = asyncio.create_task(run())
    _BACKGROUND_REFRESHES.add(task)
    task.add_done_callback(_BACKGROUND_REFRESHES.discard)


async def _send_main_menu(
    target: Message,
    session: UserSession,
    state: FSMContext,
) -> None:
    await state.clear()
    explore_url = _reusable_explore_url(session)
    if explore_url:
        # The page already exists and keeps its address: show the menu now and
        # refresh the page's profiles in the background.
        _refresh_explore_page_later(target, session)
    else:
        try:
            explore_url = await asyncio.wait_for(_refresh_explore_page(target, session), timeout=6.0)
        except Exception:
            explore_url = session.explore_page_url or ""
        if _reusable_explore_url(session):
            # Photos that weren't ready in time are added to the page shortly after.
            _refresh_explore_page_later(target, session)
    await rich_answer(
        target,
        format_flow_main_menu(
            is_verified=session.is_verified,
            profile=session.profile_draft,
            lang=session.language,
        ),
        reply_markup=flow_main_menu_keyboard(
            is_verified=session.is_verified,
            lang=session.language,
            explore_url=explore_url,
            game_url=_configured_game_url(),
        ),
    )


def _is_private_photo_locked(profile: dict[str, Any]) -> bool:
    return bool(
        profile.get("isPrivatePhoto")
        or profile.get("is_private_photo")
        or (
            str(profile.get("photoVisibility") or "").upper() == "PRIVATE"
            and not profile.get("has_photo_permission")
            and not profile.get("hasPhotoPermission")
        )
    )


def _pick_profile_photo_media(prof: dict[str, Any]) -> Any:
    """Return remote photo URL if publicly fetchable, else Telegram photo_file_id."""
    raw_url = str(prof.get("photo_url") or prof.get("photoUrl") or "").strip()
    if _is_valid_remote_photo(raw_url):
        return raw_url
    file_id = str(prof.get("photo_file_id") or prof.get("photoFileId") or "").strip()
    return file_id or None


def _resolve_card_media(
    prof: dict[str, Any],
    *,
    viewer_verified: bool,
) -> tuple[Any, bool, bool]:
    """Return (photo_payload, has_spoiler, is_private_locked) for Explore and Match cards."""
    is_private_locked = viewer_verified and _is_private_photo_locked(prof)
    if not viewer_verified or is_private_locked:
        return get_private_spoiler_photo(), True, is_private_locked
    return _pick_profile_photo_media(prof), False, False


async def _show_explore_card(
    target: Message,
    session: UserSession,
    store: SessionStore,
    *,
    onboarding_mode: bool = False,
    edit_in_place: bool = False,
) -> None:
    lang = session.language
    profiles = session.discovery_profiles or []
    if not profiles:
        await store.save(session)
        kb = (
            InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn(tr_label("Verify with Fayda", lang), "flow:step:verify", emoji="🪪", style="success")],
                    [ibtn(tr_label("Continue Unverified", lang), "flow:skip:verify")],
                ]
            )
            if onboarding_mode
            else InlineKeyboardMarkup(
                inline_keyboard=[[ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary")]]
            )
        )
        empty_msg = (
            f"{pe('🔍')} <b>አጋር ፈልግ</b>\n\nበአሁኑ ጊዜ ምንም መገለጫ አልተገኘም።"
            if lang == "am"
            else f"{pe('🔍')} <b>Explore</b>\n\nNo profiles are available right now."
        )
        await rich_answer(
            target,
            empty_msg,
            reply_markup=kb,
        )
        return

    idx = session.discovery_index % len(profiles)
    session.discovery_index = idx
    await store.save(session)

    prof = profiles[idx]
    viewer_verified = False if onboarding_mode else session.is_verified
    photo_payload, has_spoiler, is_private_locked = _resolve_card_media(
        prof,
        viewer_verified=viewer_verified,
    )
    text = format_flow_profile_card(
        prof,
        idx,
        len(profiles),
        viewer_is_verified=viewer_verified,
        mode_label="Explore (Top 5 Preview)" if onboarding_mode else "Explore",
        lang=lang,
    )
    kb = flow_explore_keyboard(
        idx,
        len(profiles),
        onboarding_mode=onboarding_mode,
        viewer_verified=viewer_verified,
        target_user_id=str(prof.get("user_id") or prof.get("userId") or ""),
        is_private_locked=is_private_locked,
        lang=lang,
    )
    await send_or_swipe_card(
        target,
        text,
        photo_url=photo_payload,
        reply_markup=kb,
        edit_in_place=edit_in_place,
        has_spoiler=has_spoiler,
    )


async def _show_match_card(
    target: Message,
    session: UserSession,
    store: SessionStore,
    *,
    edit_in_place: bool = False,
) -> None:
    lang = session.language
    matches = session.matches_cache or []
    if not matches:
        await store.save(session)
        no_match_text = (
            f"{pe('💘')} <b>የተመረጡ</b>\n\n"
            "እስካሁን ከምርጫዎ ጋር የሚመሳሰል ሰው አልተገኘም።\n\n"
            "<blockquote>በአካውንት ያስተካክሉ ውስጥ ምርጫዎን ያስተካክሉ ወይም አጋር ፈልግን ይመልከቱ!</blockquote>"
            if lang == "am"
            else f"{pe('💘')} <b>Matches (Top 5)</b>\n\n"
            "No candidates matched your current filters yet.\n\n"
            "<blockquote>Try relaxing a filter in Edit Profile, or browse Explore!</blockquote>"
        )
        await rich_answer(
            target,
            no_match_text,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        ibtn(tr_label("Explore", lang), "flow:explore", emoji="🔍", style="primary"),
                        ibtn(tr_label("Edit Profile", lang), "flow:edit_profile", emoji="✏️"),
                    ],
                    [ibtn(tr_label("Home", lang), "flow:home", emoji="🏠")],
                ]
            ),
        )
        return

    idx = session.matches_index % len(matches)
    session.matches_index = idx
    await store.save(session)

    prof = matches[idx]
    photo_payload, has_spoiler, is_private_locked = _resolve_card_media(
        prof,
        viewer_verified=session.is_verified,
    )
    text = format_flow_profile_card(
        prof,
        idx,
        len(matches),
        viewer_is_verified=session.is_verified,
        mode_label="Top Match",
        lang=lang,
    )
    kb = flow_matches_keyboard(
        idx,
        len(matches),
        viewer_verified=session.is_verified,
        target_user_id=str(prof.get("user_id") or prof.get("userId") or ""),
        is_private_locked=is_private_locked,
        lang=lang,
    )
    await send_or_swipe_card(
        target,
        text,
        photo_url=photo_payload,
        reply_markup=kb,
        edit_in_place=edit_in_place,
        has_spoiler=has_spoiler,
    )


# ---------------------------------------------------------------------------
# Step Prompts (Profile Questions & Match Preferences)
# ---------------------------------------------------------------------------

async def _prompt_verify(
    target: Message,
    state: FSMContext,
    *,
    onboarding_mode: bool,
    lang: str = "en",
) -> None:
    await state.set_state(VerificationStates.waiting_for_fayda_qr)
    await state.update_data(verify_onboarding=onboarding_mode)
    await rich_answer(
        target,
        format_flow_verify_prompt(lang=lang, onboarding_mode=onboarding_mode),
        reply_markup=flow_verify_keyboard(onboarding_mode=onboarding_mode, lang=lang),
    )


async def _prompt_profile_photo(
    target: Message,
    state: FSMContext,
    session: UserSession,
    *,
    onboarding_mode: bool = True,
) -> None:
    await state.set_state(OnboardingStates.waiting_for_photo)
    await state.update_data(photo_onboarding=onboarding_mode)
    has_photo = bool(session.photo_file_id or session.photo_url)
    await rich_answer(
        target,
        format_flow_upload_photo_prompt(lang=session.language, is_verified=session.is_verified),
        reply_markup=flow_profile_photo_keyboard(
            onboarding_mode=onboarding_mode,
            has_photo=has_photo,
            lang=session.language,
        ),
    )


async def _prompt_photo_privacy(
    target: Message,
    state: FSMContext,
    session: UserSession,
) -> None:
    """Ask whether the uploaded photo should be Public or Private (spoiler locked)."""
    await state.set_state(OnboardingStates.waiting_for_photo_privacy)
    lang = session.language
    text = (
        f"{pe('🔒')} <b>የፎቶ ግላዊነት — ይፋዊ ወይም ግላዊ?</b>\n\n"
        "• <b>🌐 ይፋዊ:—</b> የተረጋገጡ አባላት ፎቶዎን በግልጽ ማየት ይችላሉ።\n"
        "• <b>🔒 ግላዊ (በSpoiler የተቆለፈ):—</b> ፎቶዎ በSpoiler ተቆልፎ ይቆያል፤ ለማየት <b>የእርስዎ ፈቃድ</b> ያስፈልጋል።"
        if lang == "am"
        else f"{pe('🔒')} <b>Photo Privacy — Public or Private?</b>\n\n"
        "• <b>🌐 Public:—</b> Verified members can see your photo clearly.\n"
        "• <b>🔒 Private (Spoiler Locked):—</b> Your photo stays locked with a spoiler and needs <b>your permission</b> to see it."
    )
    await rich_answer(
        target,
        text,
        reply_markup=flow_photo_privacy_keyboard(lang=lang),
    )


def _fayda_locked(session: UserSession) -> bool:
    """Name, age and gender come from Fayda and must not be changed after verification."""
    return bool(session.is_verified and (session.profile_draft or {}).get("fayda_locked"))


async def _start_profile_questions_after_photo(
    target: Message,
    state: FSMContext,
    session: UserSession,
    tg_first_name: str = "",
) -> None:
    """Start building the user's own profile first (before any match preferences)."""
    draft = session.profile_draft or {}
    lang = session.language
    if session.is_verified and draft.get("fayda_locked"):
        if not draft.get("name"):
            await _prompt_name(target, state, tg_first_name, lang=lang)
            return
        if not draft.get("age"):
            await _prompt_age(target, state, lang=lang)
            return
        if not draft.get("gender"):
            await _prompt_gender(target, state, lang=lang)
            return
        await _prompt_religion(target, state, lang=lang)
        return
    await _prompt_name(target, state, tg_first_name, lang=lang)


async def _prompt_name(
    target: Message,
    state: FSMContext,
    tg_first_name: str = "",
    lang: str = "en",
) -> None:
    await state.set_state(OnboardingStates.waiting_for_name)
    has_suggestion = bool(tg_first_name.strip())
    if lang == "am":
        hint = "ስምዎን ይጻፉ ወይም ከታች ያለውን ይምረጡ:" if has_suggestion else "ስምዎን ይጻፉ:"
    else:
        hint = (
            "Type your display name or pick a quick option below:"
            if has_suggestion
            else "Type your display name:"
        )
    text = f"{pe('👤')} <b>{'መገለጫ (1/9) — ስም' if lang == 'am' else 'Profile (1/9) — Name'}</b>\n\n{hint}"
    await rich_answer(
        target,
        text,
        reply_markup=with_back(flow_name_keyboard(tg_first_name, lang=lang), None),
    )


async def _prompt_age(target: Message, state: FSMContext, lang: str = "en") -> None:
    await state.set_state(OnboardingStates.waiting_for_age)
    text = (
        f"{pe('🎂')} <b>መገለጫ (2/9) — ዕድሜ (18+ ብቻ)</b>\n\nዕድሜዎን ይምረጡ ወይም ይጻፉ (ቢያንስ <b>18+</b>):"
        if lang == "am"
        else f"{pe('🎂')} <b>Profile (2/9) — Age (18+ Only)</b>\n\nSelect or type your age (must be <b>18+</b>):"
    )
    await rich_answer(
        target,
        text,
        reply_markup=with_back(flow_age_keyboard(lang=lang), 'name'),
    )


async def _prompt_gender(target: Message, state: FSMContext, lang: str = "en") -> None:
    await state.set_state(OnboardingStates.waiting_for_gender)
    text = (
        f"{pe('⚧️')} <b>መገለጫ (3/9) — ጾታ</b>\n\nጾታዎን ይምረጡ:"
        if lang == "am"
        else f"{pe('⚧️')} <b>Profile (3/9) — Gender</b>\n\nSelect your gender:"
    )
    await rich_answer(
        target,
        text,
        reply_markup=with_back(flow_gender_keyboard(lang=lang), 'age'),
    )


async def _prompt_religion(target: Message, state: FSMContext, lang: str = "en") -> None:
    await state.set_state(OnboardingStates.waiting_for_religion)
    text = (
        "⛪ <b>መገለጫ (4/9) — ሃይማኖት</b>\n\nሃይማኖትዎን ይምረጡ:"
        if lang == "am"
        else "⛪ <b>Profile (4/9) — Religion</b>\n\nSelect your religion:"
    )
    await rich_answer(
        target,
        text,
        reply_markup=with_back(flow_religion_keyboard(lang=lang), 'gender'),
    )


async def _prompt_work(target: Message, state: FSMContext, lang: str = "en") -> None:
    await state.set_state(OnboardingStates.waiting_for_work_status)
    text = (
        "💼 <b>መገለጫ (5/9) — ስራ</b>\n\nየስራ ሁኔታዎን ይምረጡ:"
        if lang == "am"
        else "💼 <b>Profile (5/9) — Work</b>\n\nSelect your work status:"
    )
    await rich_answer(
        target,
        text,
        reply_markup=with_back(flow_work_keyboard(lang=lang), 'religion'),
    )


async def _prompt_salary(target: Message, state: FSMContext, lang: str = "en") -> None:
    await state.set_state(OnboardingStates.waiting_for_salary)
    text = (
        f"{pe('💰')} <b>መገለጫ (6/9) — ወርሃዊ ደመወዝ (ብር)</b>\n\nመጠን ይምረጡ ወይም በራስዎ ያስገቡ:"
        if lang == "am"
        else f"{pe('💰')} <b>Profile (6/9) — Monthly Salary (ETB)</b>\n\nSelect a range or enter a custom amount:"
    )
    await rich_answer(
        target,
        text,
        reply_markup=with_back(flow_salary_keyboard(lang=lang), 'work'),
    )


async def _prompt_location(target: Message, state: FSMContext, lang: str = "en") -> None:
    await state.set_state(OnboardingStates.waiting_for_location)
    text = (
        f"{pe('📍')} <b>መገለጫ (7/9) — አካባቢ</b>\n\nየት ነው የሚኖሩት?"
        if lang == "am"
        else f"{pe('📍')} <b>Profile (7/9) — Location</b>\n\nWhere are you located?"
    )
    await rich_answer(
        target,
        text,
        reply_markup=with_back(flow_location_keyboard(lang=lang), 'salary'),
    )


async def _prompt_skin(target: Message, state: FSMContext, lang: str = "en") -> None:
    await state.set_state(OnboardingStates.waiting_for_skin)
    text = (
        f"{pe('✨')} <b>መገለጫ (8/9) — የቆዳ ቀለም</b>\n\nየቆዳ ቀለምዎን ይምረጡ:"
        if lang == "am"
        else f"{pe('✨')} <b>Profile (8/9) — Skin Tone</b>\n\nSelect your skin tone:"
    )
    await rich_answer(
        target,
        text,
        reply_markup=with_back(flow_skin_keyboard(lang=lang), 'location'),
    )


async def _prompt_height(target: Message, state: FSMContext, lang: str = "en") -> None:
    await state.set_state(OnboardingStates.waiting_for_height)
    text = (
        "📏 <b>መገለጫ (9/9) — ቁመት (በሜትር)</b>\n\nቁመትዎን ይምረጡ (1.5ሜ – 2.1ሜ) ወይም በራስዎ ያስገቡ:"
        if lang == "am"
        else "📏 <b>Profile (9/9) — Height (meters)</b>\n\nSelect your height (1.5m – 2.1m) or enter custom:"
    )
    await rich_answer(
        target,
        text,
        reply_markup=with_back(flow_height_keyboard(lang=lang), 'skin'),
    )


async def _prompt_body(target: Message, state: FSMContext, lang: str = "en") -> None:
    await state.set_state(OnboardingStates.waiting_for_body)
    text = (
        "🧍 <b>መገለጫ — የሰውነት አቋም</b>\n\nየሰውነት አቋምዎን ይምረጡ:"
        if lang == "am"
        else "🧍 <b>Profile — Body Type</b>\n\nSelect your body type:"
    )
    await rich_answer(
        target,
        text,
        reply_markup=with_back(flow_body_keyboard(lang=lang), 'height'),
    )


async def _prompt_goal(target: Message, state: FSMContext, lang: str = "en") -> None:
    await state.set_state(OnboardingStates.waiting_for_goal)
    text = (
        f"{pe('🎯')} <b>መገለጫ — የግንኙነት ዓላማ</b>\n\nምን ዓይነት ግንኙነት ይፈልጋሉ?"
        if lang == "am"
        else f"{pe('🎯')} <b>Profile — Relationship Goal</b>\n\nWhat are you looking for?"
    )
    await rich_answer(
        target,
        text,
        reply_markup=with_back(flow_goal_keyboard(lang=lang), 'body'),
    )


def _partner_am(text: str, session: UserSession) -> str:
    """Amharic partner wording: men look for a woman (ሴት, feminine forms), women for a man (ወንድ, masculine forms)."""
    g = str((session.profile_draft or {}).get("gender") or "").strip().lower()
    if g == "male":
        text = text.replace(
            "የሚፈልጉትን ከተሞች ወይም ክልሎች ይምረጡ:",
            "የሚፈልጓት ሴት የት ከተማ የምትኖር ትሁን?\nከተሞች ወይም ክልሎችን ይምረጡ:",
        )
        text = text.replace("የሚፈልጉትን", "የምትፈልጓትን").replace("የሚፈልጉት", "የምትፈልጓት")
        for noun_after in ("አማራጮች", "የስራ", "ሃይማኖት", "ሁኔታ"):
            text = text.replace(f"የምትፈልጓትን {noun_after}", f"የምትፈልጓትን ሴት {noun_after}")
        return text
    if g == "female":
        text = text.replace(
            "የሚፈልጉትን ከተሞች ወይም ክልሎች ይምረጡ:",
            "የሚፈልጉት ወንድ የት ከተማ የሚኖር ይሁን?\nከተሞች ወይም ክልሎችን ይምረጡ:",
        )
        for noun_after in ("አማራጮች", "የስራ", "ሃይማኖት", "ሁኔታ"):
            text = text.replace(f"የሚፈልጉትን {noun_after}", f"የሚፈልጉትን ወንድ {noun_after}")
        return text
    return text


async def _prompt_pref_age(target: Message, state: FSMContext, session: UserSession) -> None:
    await state.set_state(OnboardingStates.waiting_for_pref_age)
    lang = session.language
    sel = str((session.preferences_draft or {}).get("age_pref") or "")
    text = (
        f"{pe('👤')} <b>የአጋር ምርጫ (1/5) — የዕድሜ ክልል</b> <i>(አንዱን ይምረጡ ወይም ይዝለሉ)</i>\n\n• <b>ህግ:—</b> ሁልጊዜ <b>18+</b>"
        if lang == "am"
        else f"{pe('👤')} <b>Match Preferences (1/5) — Age range</b> <i>(pick one, or Skip)</i>\n\n• <b>Rule:—</b> Always <b>18+</b>"
    )
    await rich_answer(
        target,
        text,
        reply_markup=flow_pref_age_keyboard(sel, lang=lang),
    )


async def _prompt_pref_physical(
    target: Message,
    state: FSMContext,
    session: UserSession,
    *,
    edit_in_place: bool = False,
) -> None:
    await state.set_state(OnboardingStates.waiting_for_pref_physical)
    lang = session.language
    sel = set((session.preferences_draft or {}).get("physical") or [])
    text = (
        "📏 <b>የአጋር ምርጫ — አካላዊ ሁኔታ</b> <i>(ብዙ መምረጥ ይቻላል)</i>\n\n"
        "የሚፈልጉትን አማራጮች ይምረጡ:"
        if lang == "am"
        else "📏 <b>Match Preferences — Physical</b> <i>(pick many)</i>\n\n"
        "Select any options that match (OR within this type):"
    )
    if lang == "am":
        text = _partner_am(text, session)
    kb = flow_pref_physical_keyboard(
        sel, lang=lang, user_gender=(session.profile_draft or {}).get("gender")
    )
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
    lang = session.language
    sel = set((session.preferences_draft or {}).get("work_money") or [])
    text = (
        "💼 <b>የአጋር ምርጫ — ስራ እና ገቢ</b> <i>(ብዙ መምረጥ ይቻላል)</i>\n\n"
        "የሚፈልጉትን የስራ ወይም የደመወዝ አማራጭ ይምረጡ:"
        if lang == "am"
        else "💼 <b>Match Preferences — Work &amp; Money</b> <i>(pick many)</i>\n\n"
        "Select preferred work or salary options:"
    )
    if lang == "am":
        text = _partner_am(text, session)
    kb = flow_pref_work_money_keyboard(
        sel, lang=lang, user_gender=(session.profile_draft or {}).get("gender")
    )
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
    lang = session.language
    sel = set((session.preferences_draft or {}).get("locations") or [])
    text = (
        f"{pe('📍')} <b>የአጋር ምርጫ (2/5) — ከተማ / አካባቢ</b> <i>(ብዙ መምረጥ ይቻላል)</i>\n\n"
        "የሚፈልጉትን ከተሞች ወይም ክልሎች ይምረጡ:"
        if lang == "am"
        else f"{pe('📍')} <b>Match Preferences (2/5) — City / Area</b> <i>(pick many)</i>\n\n"
        "Select preferred cities or regions:"
    )
    if lang == "am":
        text = _partner_am(text, session)
    kb = flow_pref_location_keyboard(sel, lang=lang)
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
    lang = session.language
    sel = set((session.preferences_draft or {}).get("religions") or [])
    text = (
        "⛪ <b>የአጋር ምርጫ (3/5) — ሃይማኖት</b> <i>(ብዙ መምረጥ ይቻላል)</i>\n\n"
        "የሚፈልጉትን ሃይማኖት ይምረጡ:"
        if lang == "am"
        else "⛪ <b>Match Preferences (3/5) — Religion</b> <i>(pick many)</i>\n\n"
        "Select preferred religions:"
    )
    if lang == "am":
        text = _partner_am(text, session)
    kb = flow_pref_religion_keyboard(sel, lang=lang)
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
    lang = session.language
    sel = set((session.preferences_draft or {}).get("sensitive") or [])
    text = (
        f"{pe('✨')} <b>የአጋር ምርጫ — የአጋር ሁኔታ</b> <i>(ብዙ መምረጥ ይቻላል)</i>\n\n"
        "የሚፈልጉትን ሁኔታ ይምረጡ (በመገለጫ ላይ አይታይም)፣ ከዚያ <b>ተጠናቋል</b> ይጫኑ:"
        if lang == "am"
        else f"{pe('✨')} <b>Match Preferences — Partner Background</b> <i>(pick many)</i>\n\n"
        "Select preferred background options (kept private), then tap <b>Done</b>:"
    )
    if lang == "am":
        text = _partner_am(text, session)
    kb = flow_pref_sensitive_keyboard(
        sel, lang=lang, user_gender=(session.profile_draft or {}).get("gender")
    )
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
    lang = session.language
    sel = set((session.preferences_draft or {}).get("goals") or [])
    text = (
        f"{pe('🎯')} <b>የአጋር ምርጫ (4/5) — የግንኙነት ዓላማ</b> <i>(ብዙ መምረጥ ይቻላል)</i>\n\n"
        "ምን ዓይነት ግንኙነት ይፈልጋሉ?"
        if lang == "am"
        else f"{pe('🎯')} <b>Match Preferences (4/5) — Relationship goal</b> <i>(pick many)</i>\n\n"
        "What kind of relationship are you looking for?"
    )
    kb = flow_pref_goal_keyboard(sel, lang=lang)
    if edit_in_place:
        await target.edit_text(text, reply_markup=kb)
    else:
        await rich_answer(target, text, reply_markup=kb)


async def _prompt_pref_education(
    target: Message,
    state: FSMContext,
    session: UserSession,
    *,
    edit_in_place: bool = False,
) -> None:
    await state.set_state(OnboardingStates.waiting_for_pref_education)
    lang = session.language
    sel = set((session.preferences_draft or {}).get("educations") or [])
    text = (
        f"{pe('🎓')} <b>የአጋር ምርጫ (5/5) — ትምህርት</b> <i>(ብዙ መምረጥ ይቻላል)</i>\n\n"
        "የሚፈልጉትን የትምህርት ደረጃ ይምረጡ፣ ከዚያ <b>ተጠናቋል</b> ይጫኑ:"
        if lang == "am"
        else f"{pe('🎓')} <b>Match Preferences (5/5) — Education</b> <i>(pick many)</i>\n\n"
        "Select preferred education levels, then tap <b>Done</b>:"
    )
    if lang == "am":
        text = _partner_am(text, session)
    kb = flow_pref_education_keyboard(sel, lang=lang)
    if edit_in_place:
        await target.edit_text(text, reply_markup=kb)
    else:
        await rich_answer(target, text, reply_markup=kb)


async def _prompt_education(target: Message, state: FSMContext, lang: str = "en") -> None:
    await state.set_state(OnboardingStates.waiting_for_education)
    text = (
        f"{pe('🎓')} <b>መገለጫ — ትምህርት</b>\n\nየትምህርት ደረጃዎ ምንድን ነው? <i>(መዝለል ይቻላል)</i>"
        if lang == "am"
        else f"{pe('🎓')} <b>Profile — Education</b>\n\nWhat's your education level? <i>(optional)</i>"
    )
    await rich_answer(target, text, reply_markup=flow_education_keyboard(lang=lang))


# Partner preferences asked one per screen after registration; each has a Skip button.
_PREF_STEPS: tuple[str, ...] = ("age", "location", "religion", "goal", "education")


async def _prompt_pref_step(
    step: str,
    target: Message,
    state: FSMContext,
    session: UserSession,
) -> None:
    prompts = {
        "age": _prompt_pref_age,
        "location": _prompt_pref_location,
        "religion": _prompt_pref_religion,
        "goal": _prompt_pref_goal,
        "education": _prompt_pref_education,
        "physical": _prompt_pref_physical,
        "work": _prompt_pref_work_money,
        "sensitive": _prompt_pref_sensitive,
    }
    await prompts.get(step, _prompt_pref_age)(target, state, session)


async def _prompt_terms(target: Message, state: FSMContext, session: UserSession) -> None:
    await state.set_state(OnboardingStates.waiting_for_terms)
    await rich_answer(
        target,
        format_flow_terms(is_verified=session.is_verified, lang=session.language),
        reply_markup=flow_terms_keyboard(show_agree=True, lang=session.language),
    )


async def _prompt_bio(target: Message, state: FSMContext, session: UserSession) -> None:
    await state.set_state(OnboardingStates.waiting_for_bio)
    has_bio = bool((session.profile_draft or {}).get("bio"))
    await rich_answer(
        target,
        format_flow_bio_prompt(session.language),
        reply_markup=flow_bio_keyboard(has_bio=has_bio, lang=session.language),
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

    congrats_msg = await rich_answer(
        target,
        format_flow_congrats(is_verified=session.is_verified, lang=session.language),
        message_effect_id=EFFECT_CONFETTI,
    )
    await asyncio.gather(_sync_profile_and_prefs(session, api), asyncio.sleep(3))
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
    command: Optional[CommandObject] = None,
) -> None:
    await state.clear()
    session = await _ensure_backend_session(message, store, api)
    args = (command.args or "") if command else ""
    if args.startswith("interest_") and session.is_profile_complete:
        # "Send Interest" link on the Explore Instant View page: open that person's card.
        target_id = args[len("interest_"):]
        profiles = session.discovery_profiles or []
        idx = next(
            (i for i, p in enumerate(profiles) if str(p.get("userId") or p.get("user_id") or "") == target_id),
            None,
        )
        if idx is None:
            profiles = await _fetch_explore_profiles(session, api, store=store)
            session.discovery_profiles = profiles
            idx = next(
                (i for i, p in enumerate(profiles) if str(p.get("userId") or p.get("user_id") or "") == target_id),
                None,
            )
        if idx is not None:
            session.discovery_index = idx
            await _show_explore_card(message, session, store, onboarding_mode=False)
            return
    chat = getattr(message, "chat", None)
    bot_obj = getattr(message, "bot", None)
    if session.language == "am" and bot_obj is not None and chat is not None and getattr(chat, "id", None) is not None:
        _schedule_background(register_chat_commands(bot_obj, chat.id, session.language))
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
    telegraph: Optional[TelegraphService] = None,
) -> None:
    await state.clear()
    session = await _ensure_backend_session(message, store, api)
    if session.is_profile_complete and session.telegram_id not in _SYNCED_THIS_RUN:
        await _ensure_synced_to_backend(session, api)
    url = await _open_explore_page(message, session, store, api, telegraph)
    if url:
        # A typed command can't open a page by itself, so send just the link.
        await _send_explore_link(message, session, url)


@router.message(Command("verify"))
async def cmd_verify(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await _ensure_backend_session(message, store, api)
    await _prompt_verify(message, state, onboarding_mode=False, lang=session.language)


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
        reply_markup=flow_terms_keyboard(
            show_agree=not session.terms_accepted,
            lang=session.language,
        ),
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
            inline_keyboard=[
                [ibtn(tr_label("Home", session.language), "flow:home", emoji="🏠", style="primary")]
            ]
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
    await callback.answer("ቋንቋ ወደ አማርኛ ተቀይሯል" if session.language == "am" else "Language updated")

    returning_home = session.is_profile_complete
    if not returning_home:
        session.discovery_profiles = await _fetch_explore_profiles(session, api, limit=TOP_LIMIT, store=store)
        session.discovery_index = 0
    else:
        await store.save(session)

    tasks: list[Awaitable[Any]] = []
    chat = getattr(callback.message, "chat", None) if callback.message else None
    bot_obj = getattr(callback, "bot", None) or (
        getattr(callback.message, "bot", None) if callback.message else None
    )
    if bot_obj is not None and chat is not None and getattr(chat, "id", None) is not None:
        tasks.append(register_chat_commands(bot_obj, chat.id, session.language))

    if callback.message:
        if _needs_contact(session):
            await store.save(session)
            await state.set_state(OnboardingStates.waiting_for_contact)
            tasks.append(_prompt_share_contact(callback.message, session.language))
        elif returning_home:
            tasks.append(_send_main_menu(callback.message, session, state))
        else:
            await state.set_state(OnboardingStates.exploring_preview)
            tasks.append(_show_explore_card(callback.message, session, store, onboarding_mode=True))
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


# ---------------------------------------------------------------------------
# Share contact (saves the user's real phone number to the backend)
# ---------------------------------------------------------------------------

def _needs_contact(session: UserSession) -> bool:
    """True until the backend has a real phone number for this user."""
    return not str(session.phone_number or "").startswith("+251")


async def _prompt_share_contact(target: Message, lang: str) -> None:
    text = (
        "📱 <b>ስልክ ቁጥርዎን ያጋሩ</b>\n\n"
        "ከታች ያለውን <b>📲 ስልክ ቁጥሬን አጋራ</b> ቁልፍ ይጫኑ። ቁጥርዎ ለመለያዎ ደህንነት እና ለመግቢያ ኮድ ብቻ ያገለግላል፤ ለሌሎች አይታይም።"
        if lang == "am"
        else "📱 <b>Share your phone number</b>\n\n"
        "Tap <b>📲 Share my phone number</b> below. It keeps your account secure and lets us send login codes. "
        "Other members never see it."
    )
    await rich_answer(target, text, reply_markup=flow_share_contact_keyboard(lang))


async def _continue_after_contact(
    message: Message, state: FSMContext, session: UserSession, store: SessionStore
) -> None:
    if session.is_profile_complete:
        await _send_main_menu(message, session, state)
    else:
        await state.set_state(OnboardingStates.exploring_preview)
        await _show_explore_card(message, session, store, onboarding_mode=True)


@router.message(OnboardingStates.waiting_for_contact, F.contact)
async def msg_share_contact(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    if message.from_user is None or message.contact is None:
        return
    session = await store.get(message.from_user.id)
    lang = session.language
    # Only accept the user's own contact card, not someone else's.
    if message.contact.user_id != message.from_user.id:
        await rich_answer(
            message,
            "⚠️ እባክዎ የራስዎን ቁጥር በቁልፉ ያጋሩ።" if lang == "am" else "⚠️ Please share your own number using the button.",
            reply_markup=flow_share_contact_keyboard(lang),
        )
        return
    phone = normalize_ethiopian_phone(message.contact.phone_number or "", "+251")
    if not phone:
        await rich_answer(
            message,
            "⚠️ ይህ የኢትዮጵያ ስልክ ቁጥር አይደለም።" if lang == "am" else "⚠️ That isn't an Ethiopian phone number.",
            reply_markup=flow_share_contact_keyboard(lang),
        )
        return
    try:
        session = await api.verify_telegram_contact(
            session=session,
            phone_number=phone,
            telegram_user_id=message.from_user.id,
            username=message.from_user.username,
            first_name=message.from_user.first_name,
        )
        done = "✅ ስልክ ቁጥርዎ ተቀምጧል።" if lang == "am" else "✅ Your phone number is saved."
    except ApiError as exc:
        logger.warning("contact save failed for %s: %s", message.from_user.id, exc)
        done = (
            "⚠️ ቁጥሩን አሁን ማስቀመጥ አልተቻለም፤ በኋላ እንደገና እንጠይቃለን።"
            if lang == "am"
            else "⚠️ Couldn't save your number right now. We'll ask again later."
        )
    await message.answer(done, reply_markup=ReplyKeyboardRemove())
    await _continue_after_contact(message, state, session, store)


@router.message(OnboardingStates.waiting_for_contact)
async def msg_share_contact_other(message: Message, state: FSMContext, store: SessionStore) -> None:
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    if (message.text or "").strip() in CONTACT_SKIP_LABELS:
        await message.answer("👍", reply_markup=ReplyKeyboardRemove())
        await _continue_after_contact(message, state, session, store)
        return
    await _prompt_share_contact(message, session.language)


@router.callback_query(F.data == "flow:lang_menu")
async def cb_lang_menu(callback: CallbackQuery, store: SessionStore) -> None:
    await callback.answer()
    session = await store.get(callback.from_user.id)
    if callback.message:
        await rich_answer(
            callback.message,
            format_flow_welcome(session.language),
            reply_markup=flow_language_keyboard(),
        )


@router.callback_query(F.data == "flow:explore_onboarding")
async def cb_explore_onboarding(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await callback.answer()
    session = await _ensure_backend_session(callback, store, api)
    session.discovery_profiles = await _fetch_explore_profiles(session, api, limit=TOP_LIMIT, store=store)
    session.discovery_index = 0
    await state.set_state(OnboardingStates.exploring_preview)
    if callback.message:
        await _show_explore_card(callback.message, session, store, onboarding_mode=True)
    else:
        await store.save(session)


@router.callback_query(F.data.in_({"flow:exp:prev", "flow:exp:next"}))
async def cb_explore_nav(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    session = await store.get(callback.from_user.id)
    profiles = session.discovery_profiles or []
    if not profiles:
        await callback.answer("ምንም መገለጫዎች የሉም" if session.language == "am" else "No profiles")
        return
    await callback.answer()
    step = -1 if callback.data.endswith("prev") else 1
    session.discovery_index = (session.discovery_index + step) % len(profiles)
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
    else:
        await store.save(session)


@router.callback_query(F.data == "flow:step:verify")
async def cb_step_verify(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    await callback.answer()
    session = await store.get(callback.from_user.id)
    onboarding_mode = not session.is_profile_complete
    if callback.message:
        await _prompt_verify(
            callback.message,
            state,
            onboarding_mode=onboarding_mode,
            lang=session.language,
        )


@router.callback_query(F.data == "flow:skip:verify")
async def cb_skip_verify(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    session = await store.get(callback.from_user.id)
    await callback.answer(
        "ያለ ፋይዳ ማረጋገጫ ቀጥሏል" if session.language == "am" else "Skipped Fayda verification"
    )
    if callback.message:
        await _prompt_profile_photo(callback.message, state, session, onboarding_mode=True)


@router.message(VerificationStates.waiting_for_fayda_qr, F.photo)
async def handle_verification_photo(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    bot: Bot,
    settings: Settings | None = None,
) -> None:
    """Verify user via Fayda National ID back-of-card QR scan (not a profile selfie)."""
    session = await _ensure_backend_session(message, store, api)
    lang = session.language
    data = await state.get_data()
    onboarding_mode = bool(data.get("verify_onboarding", not session.is_profile_complete))

    photo = message.photo[-1]
    tg_file = await bot.get_file(photo.file_id)
    buf = BytesIO()
    if tg_file.file_path:
        await bot.download_file(tg_file.file_path, destination=buf)
    image_bytes = buf.getvalue()

    try:
        qr = await asyncio.to_thread(decode_fayda_qr_from_image, image_bytes)
    except FaydaQrError as exc:
        logger.warning("Fayda QR verification failed: %s", exc)
        err_text = (
            f"❌ <b>የፋይዳ ካርድ ማንበብ አልተቻለም</b>\n\n<blockquote>{exc}</blockquote>\n\n"
            "የ<b>ፋይዳ ብሔራዊ መታወቂያ ካርድ ጀርባ (QR ኮድ)</b> ግልጽ ፎቶ ይላኩ።"
            if lang == "am"
            else f"❌ <b>Could Not Read Fayda Card</b>\n\n<blockquote>{exc}</blockquote>\n\n"
            "Send a clear photo of the <b>back of your Fayda National ID card (QR code)</b>."
        )
        await rich_answer(
            message,
            err_text,
            reply_markup=flow_verify_keyboard(onboarding_mode=onboarding_mode, lang=lang),
        )
        return

    resolved_age = qr.age if qr.age is not None else (
        calculate_age(qr.date_of_birth) if qr.date_of_birth else None
    )
    age_err = (
        "🔞 <b>18+ ብቻ</b>\n\nአጋርን ለመጠቀም ቢያንስ <b>18 ዓመት</b> መሆን አለብዎት።"
        if lang == "am"
        else "🔞 <b>18+ Only</b>\n\nYou must be at least <b>18 years old</b> to use Agar."
    )
    if resolved_age is not None and resolved_age < MIN_AGE:
        await rich_answer(
            message,
            age_err,
            reply_markup=flow_verify_keyboard(onboarding_mode=onboarding_mode, lang=lang),
        )
        return

    try:
        result = await api.start_verification(
            session,
            provider="FAYDA",
            fayda_id_number=qr.fayda_id,
            extracted_data=qr.extracted_fields,
            card_file_id=photo.file_id,
        )
    except ApiError as exc:
        if exc.code == "FAYDA_ALREADY_USED":
            await rich_answer(
                message,
                fayda_already_used_text(lang),
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [ibtn("Contact Support", url=f"https://t.me/{SUPPORT_CONTACTS[0].lstrip('@')}", emoji="💬", style="primary")],
                        [ibtn(tr_label("Home", lang), "flow:home", emoji="🏠")],
                    ]
                ),
            )
            return
        if exc.code == "UNDERAGE":
            await rich_answer(
                message,
                age_err,
                reply_markup=flow_verify_keyboard(onboarding_mode=onboarding_mode, lang=lang),
            )
            return
        # Nothing was recorded, so don't tell them they are verified. They can send it again.
        logger.warning("Fayda card could not be submitted: %s", exc)
        await rich_answer(
            message,
            "⚠️ መታወቂያዎን አሁን መላክ አልተቻለም። እባክዎ ከጥቂት ደቂቃዎች በኋላ ፎቶውን እንደገና ይላኩ።"
            if lang == "am"
            else "⚠️ We couldn't submit your ID right now. Please send the photo again in a few minutes.",
            reply_markup=flow_verify_keyboard(onboarding_mode=onboarding_mode, lang=lang),
        )
        return

    if not result.get("isVerified") or result.get("reviewPending"):
        # Suggested answers only: nothing is locked until an admin approves the card.
        draft = dict(session.profile_draft or {})
        if qr.first_name and not draft.get("name"):
            draft["name"] = qr.first_name
        if resolved_age is not None:
            draft["age"] = resolved_age
        if qr.gender in ("MALE", "FEMALE"):
            draft["gender"] = "Male" if qr.gender == "MALE" else "Female"
        session.profile_draft = draft
        await store.save(session)
        await rich_answer(message, fayda_review_text(lang))
        from .admin import notify_admins_of_review

        await notify_admins_of_review(bot, settings)
        if onboarding_mode and not session.is_profile_complete:
            await _prompt_profile_photo(message, state, session, onboarding_mode=True)
        else:
            await _send_main_menu(message, session, state)
        return

    session.verification_status = "VERIFIED"
    if not session.is_profile_complete:
        session.user_state = STATE_VERIFIED
    if qr.gender in ("MALE", "FEMALE"):
        session.fayda_gender = qr.gender
        if session.portal != "ADMIN":
            session.portal = "MEN" if qr.gender == "MALE" else "WOMEN"

    draft = dict(session.profile_draft or {})
    if qr.full_name or qr.first_name:
        # Fayda legal name overwrites whatever the user typed or Telegram supplied.
        draft["name"] = str(qr.full_name or qr.first_name)
    if resolved_age is not None:
        draft["age"] = resolved_age
    if qr.gender in ("MALE", "FEMALE"):
        draft["gender"] = "Male" if qr.gender == "MALE" else "Female"
    if qr.city or qr.address:
        draft["location"] = str(qr.city or qr.address)
    draft["fayda_locked"] = True
    session.profile_draft = draft
    await store.save(session)

    table_block = format_fayda_extraction_table(qr)
    verified_text = (
        f"{pe('✅')} <b>በፋይዳ ተረጋግጧል!</b> {pe('🇪🇹')}\n\n"
        f"{table_block}\n\n"
        "ባጁ ተከፍቷል እና በአስስ እና ተዛማጆች ውስጥ የአካውንት ፎቶዎች አሁን ግልጽ ናቸው።"
        if lang == "am"
        else f"{pe('✅')} <b>Fayda Verified!</b> {pe('🇪🇹')}\n\n"
        f"{table_block}\n\n"
        "Badge unlocked and profile photos are now clear across Explore &amp; Matches."
    )
    await rich_answer(message, verified_text)
    if onboarding_mode and not session.is_profile_complete:
        await _prompt_profile_photo(message, state, session, onboarding_mode=True)
    elif not session.photo_file_id and not session.photo_url:
        await _prompt_profile_photo(message, state, session, onboarding_mode=False)
    else:
        await _send_main_menu(message, session, state)


@router.message(VerificationStates.waiting_for_fayda_qr)
async def handle_verification_non_photo(
    message: Message,
    state: FSMContext,
    store: SessionStore,
) -> None:
    data = await state.get_data()
    onboarding_mode = bool(data.get("verify_onboarding", True))
    session = await store.get(message.from_user.id)
    lang = session.language
    prompt_text = (
        f"{pe('🪪')} እባክዎ የ<b>ፋይዳ መታወቂያ ካርድ ጀርባ (QR ኮድ)</b> ግልጽ ፎቶ ይላኩ።"
        if lang == "am"
        else f"{pe('🪪')} Please send a clear <b>photo of the back of your Fayda ID card (QR code)</b>."
    )
    await rich_answer(
        message,
        prompt_text,
        reply_markup=flow_verify_keyboard(onboarding_mode=onboarding_mode, lang=lang),
    )


# ---------------------------------------------------------------------------
# Next Step: Upload Profile Photo (does NOT verify; verification is Fayda only)
# ---------------------------------------------------------------------------

@router.message(OnboardingStates.waiting_for_photo, F.photo)
async def handle_profile_photo(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    bot: Bot,
) -> None:
    session = await _ensure_backend_session(message, store, api)
    data = await state.get_data()
    onboarding_mode = bool(data.get("photo_onboarding", not session.is_profile_complete))
    editing_profile = bool(data.get("editing_profile", False))

    photo = message.photo[-1]
    file_id = photo.file_id
    session.photo_file_id = file_id
    await store.save(session)

    async def _mirror_photo_bg() -> None:
        try:
            tg_file = await bot.get_file(file_id)
            if tg_file.file_path:
                buf = BytesIO()
                await bot.download_file(tg_file.file_path, destination=buf)
                uploaded = await api.upload_photo(session, buf.getvalue(), is_primary=True)
                url = str(uploaded.get("url") or "")
                if url:
                    session.photo_url = url
                    await store.save(session)
        except Exception as exc:
            logger.debug("Profile photo background upload skipped: %s", exc)

    _schedule_background(_mirror_photo_bg())
    await state.update_data(
        photo_onboarding=onboarding_mode,
        editing_profile=editing_profile,
        photo_tg_first_name=message.from_user.first_name or "",
    )

    await rich_answer(
        message,
        "📸 <b>የአካውንት ፎቶ ተቀምጧል!</b>"
        if session.language == "am"
        else "📸 <b>Profile Photo Saved!</b>",
    )
    await _prompt_photo_privacy(message, state, session)


@router.callback_query(F.data == "flow:photo:keep")
async def cb_keep_profile_photo(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    await callback.answer()
    session = await store.get(callback.from_user.id)
    data = await state.get_data()
    await state.update_data(
        photo_onboarding=bool(data.get("photo_onboarding", not session.is_profile_complete)),
        editing_profile=bool(data.get("editing_profile", False)),
        photo_tg_first_name=callback.from_user.first_name or "",
    )
    if callback.message:
        await _prompt_photo_privacy(callback.message, state, session)


@router.callback_query(F.data.startswith("flow:photo:vis:"))
async def cb_photo_visibility(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    vis_raw = callback.data.split(":")[-1].upper()
    vis = "PRIVATE" if vis_raw == "PRIVATE" else "PUBLIC"
    session = await _ensure_backend_session(callback, store, api)
    session.photo_visibility = vis
    session.profile_draft["photo_visibility"] = vis
    await store.save(session)
    lang = session.language
    toast = (
        ("🔒 ግላዊ (በSpoiler ተቆልፏል)" if vis == "PRIVATE" else "🌐 ይፋዊ (Public)")
        if lang == "am"
        else ("🔒 Private (Spoiler Locked)" if vis == "PRIVATE" else "🌐 Public photo selected")
    )
    await callback.answer(toast)
    if session.access_token:
        try:
            await api.set_photo_privacy(session, vis)
        except Exception as exc:
            logger.debug("set_photo_privacy warning: %s", exc)

    data = await state.get_data()
    onboarding_mode = bool(data.get("photo_onboarding", not session.is_profile_complete))
    editing_profile = bool(data.get("editing_profile", False))
    tg_first_name = str(data.get("photo_tg_first_name") or callback.from_user.first_name or "")
    if callback.message and await _edit_return(callback.message, state, store, api, session, "photo"):
        return
    if callback.message:
        if onboarding_mode or editing_profile or not session.is_profile_complete:
            await _start_profile_questions_after_photo(
                callback.message,
                state,
                session,
                tg_first_name,
            )
        else:
            await _send_main_menu(callback.message, session, state)


@router.message(OnboardingStates.waiting_for_photo_privacy)
async def handle_photo_privacy_non_button(
    message: Message,
    state: FSMContext,
    store: SessionStore,
) -> None:
    session = await store.get(message.from_user.id)
    lang = session.language
    await rich_answer(
        message,
        "🔒 እባክዎ ከታች <b>Public</b> ወይም <b>Private</b> የሚለውን ይምረጡ።"
        if lang == "am"
        else "🔒 Please choose <b>Public</b> or <b>Private (Spoiler Locked)</b> below.",
        reply_markup=flow_photo_privacy_keyboard(lang=lang),
    )


@router.message(OnboardingStates.waiting_for_photo)
async def handle_profile_non_photo(message: Message, state: FSMContext, store: SessionStore) -> None:
    data = await state.get_data()
    onboarding_mode = bool(data.get("photo_onboarding", True))
    session = await store.get(message.from_user.id)
    has_photo = bool(session.photo_file_id or session.photo_url)
    lang = session.language
    await rich_answer(
        message,
        "📸 ለመቀጠል እባክዎ <b>የአካውንት ፎቶ</b> ይላኩ።"
        if lang == "am"
        else "📸 Please send a <b>profile photo</b> to continue.",
        reply_markup=flow_profile_photo_keyboard(
            onboarding_mode=onboarding_mode,
            has_photo=has_photo,
            lang=lang,
        ),
    )


# ---------------------------------------------------------------------------
# Profile Questions (Name, Age 18+, Gender, Religion, Work, Salary, Location, Skin, Height, Body, Goal)
# ---------------------------------------------------------------------------

@router.callback_query(F.data == "flow:prof:name_tg")
async def cb_prof_name_tg(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    if _fayda_locked(session):
        if callback.message is not None:
            await _start_profile_questions_after_photo(callback.message, state, session)
        await callback.answer()
        return
    session.profile_draft["name"] = callback.from_user.first_name or "Member"
    await store.save(session)
    if callback.message:
        await _prompt_age(callback.message, state, lang=session.language)
    await callback.answer()


@router.message(OnboardingStates.waiting_for_name)
async def msg_prof_name(message: Message, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(message.from_user.id)
    if _fayda_locked(session):
        if message is not None:
            await _start_profile_questions_after_photo(message, state, session)
        return
    lang = session.language
    name = (message.text or "").strip()
    if len(name) < 2 or len(name) > 50:
        await rich_answer(
            message,
            "እባክዎ ትክክለኛ ስም ያስገቡ (2–50 ፊደላት):"
            if lang == "am"
            else "Please enter a valid name (2–50 characters):",
            reply_markup=with_back(flow_name_keyboard(message.from_user.first_name or "", lang=lang), None),
        )
        return
    session.profile_draft["name"] = name
    await store.save(session)
    await _prompt_age(message, state, lang=lang)


@router.callback_query(F.data.startswith("flow:prof:age:"))
async def cb_prof_age(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: Optional[BackendApiClient] = None,
) -> None:
    session = await store.get(callback.from_user.id)
    if _fayda_locked(session):
        if callback.message is not None:
            await _start_profile_questions_after_photo(callback.message, state, session)
        await callback.answer()
        return
    lang = session.language
    age = int(callback.data.split(":")[-1])
    if age < MIN_AGE:
        await callback.answer("18+ ብቻ!" if lang == "am" else "18+ only!", show_alert=True)
        return
    session.profile_draft["age"] = age
    await store.save(session)
    if callback.message:
        if not await _edit_return(callback.message, state, store, api, session, "age"):
            await _prompt_gender(callback.message, state, lang=lang)
    await callback.answer()


@router.message(OnboardingStates.waiting_for_age)
async def msg_prof_age(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: Optional[BackendApiClient] = None,
) -> None:
    session = await store.get(message.from_user.id)
    if _fayda_locked(session):
        if message is not None:
            await _start_profile_questions_after_photo(message, state, session)
        return
    lang = session.language
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await rich_answer(
            message,
            "እባክዎ ትክክለኛ ዕድሜ ቁጥር (18+) ያስገቡ ወይም ቁልፍ ይምረጡ:"
            if lang == "am"
            else "Please enter a valid age number (18+) or pick a button:",
            reply_markup=with_back(flow_age_keyboard(lang=lang), 'name'),
        )
        return
    age = int(raw)
    if age < MIN_AGE:
        await rich_answer(
            message,
            "🔞 <b>18+ ብቻ</b>\n\nአጋርን ለመጠቀም ቢያንስ <b>18 ዓመት</b> መሆን አለብዎት።"
            if lang == "am"
            else "🔞 <b>18+ Only</b>\n\nYou must be at least <b>18 years old</b> to use Agar.",
            reply_markup=with_back(flow_age_keyboard(lang=lang), 'name'),
        )
        return
    if age > MAX_AGE:
        await rich_answer(
            message,
            f"እባክዎ በ {MIN_AGE} እና {MAX_AGE} መካከል ያለ ዕድሜ ያስገቡ:"
            if lang == "am"
            else f"Please enter an age between {MIN_AGE} and {MAX_AGE}:",
            reply_markup=with_back(flow_age_keyboard(lang=lang), 'name'),
        )
        return
    session.profile_draft["age"] = age
    await store.save(session)
    if not await _edit_return(message, state, store, api, session, "age"):
        await _prompt_gender(message, state, lang=lang)


@router.callback_query(F.data.startswith("flow:prof:gender:"))
async def cb_prof_gender(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    gender = callback.data.split(":")[-1]
    session = await store.get(callback.from_user.id)
    if _fayda_locked(session):
        if callback.message is not None:
            await _start_profile_questions_after_photo(callback.message, state, session)
        await callback.answer()
        return
    session.profile_draft["gender"] = gender
    await store.save(session)
    if callback.message:
        await _prompt_religion(callback.message, state, lang=session.language)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:religion:"))
async def cb_prof_religion(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    religion = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["religion"] = religion
    await store.save(session)
    if callback.message:
        await _prompt_work(callback.message, state, lang=session.language)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:work:"))
async def cb_prof_work(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    choice = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    lang = session.language
    session.profile_draft["work_status"] = choice
    if choice == WORK_STATUS_STUDENT:
        session.profile_draft["work"] = WORK_STATUS_STUDENT
        await store.save(session)
        # Students have no salary, so skip the salary form.
        if callback.message:
            await _prompt_location(callback.message, state, lang=lang)
    elif choice == WORK_STATUS_NO_WORK:
        session.profile_draft["work"] = WORK_STATUS_NO_WORK
        await store.save(session)
        if callback.message:
            await _prompt_salary(callback.message, state, lang=lang)
    else:
        session.profile_draft["work_status"] = WORK_STATUS_HAS_WORK
        await store.save(session)
        await state.set_state(OnboardingStates.waiting_for_job_name)
        if callback.message:
            await rich_answer(
                callback.message,
                "💼 <b>የስራ ስም</b>\n\nየስራ መደብዎን ይጻፉ ወይም ከታች ይምረጡ:"
                if lang == "am"
                else "💼 <b>Job Name</b>\n\nType your job title or select a preset:",
                reply_markup=with_back(flow_job_name_keyboard(lang=lang), "work"),
            )
    await callback.answer()


@router.callback_query(F.data == "flow:prof:job_custom")
async def cb_prof_job_custom(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    session = await store.get(callback.from_user.id)
    await state.set_state(OnboardingStates.waiting_for_job_name)
    if callback.message:
        await rich_answer(
            callback.message,
            "💼 <b>የስራ ስምዎን ያስገቡ</b>\n\nትክክለኛ የስራ መደብዎን ወይም ስራዎን ይጻፉ (ለምሳሌ <code>አካውንታንት</code>):"
            if session.language == "am"
            else "💼 <b>Enter Your Work / Job</b>\n\nType your custom job title (e.g. <code>Accountant</code>):",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:job:"))
async def cb_prof_job(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    job = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["work_status"] = WORK_STATUS_HAS_WORK
    session.profile_draft["work"] = job
    await store.save(session)
    if callback.message:
        await _prompt_salary(callback.message, state, lang=session.language)
    await callback.answer()


@router.message(OnboardingStates.waiting_for_job_name)
async def msg_prof_job(message: Message, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(message.from_user.id)
    lang = session.language
    job = (message.text or "").strip()
    if len(job) < 2:
        await rich_answer(
            message,
            "እባክዎ የስራ መደብዎን ይጻፉ ወይም ቁልፍ ይምረጡ:"
            if lang == "am"
            else "Please enter your job title or pick a button:",
            reply_markup=with_back(flow_job_name_keyboard(lang=lang), "work"),
        )
        return
    session.profile_draft["work_status"] = WORK_STATUS_HAS_WORK
    session.profile_draft["work"] = job[:60]
    await store.save(session)
    await _prompt_salary(message, state, lang=lang)


@router.callback_query(F.data == "flow:prof:salary_custom")
async def cb_prof_salary_custom(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    session = await store.get(callback.from_user.id)
    await state.set_state(OnboardingStates.waiting_for_salary_custom)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('💰')} ወርሃዊ ደመወዝዎን በብር ያስገቡ (ለምሳሌ <code>15000</code>):"
            if session.language == "am"
            else f"{pe('💰')} Enter your monthly salary in ETB (e.g. <code>15000</code>):",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:salary:"))
async def cb_prof_salary(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    sal = int(callback.data.split(":")[-1])
    session = await store.get(callback.from_user.id)
    session.profile_draft["salary"] = sal
    await store.save(session)
    if callback.message:
        await _prompt_location(callback.message, state, lang=session.language)
    await callback.answer()


@router.message(OnboardingStates.waiting_for_salary_custom)
async def msg_prof_salary_custom(message: Message, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(message.from_user.id)
    lang = session.language
    digits = "".join(ch for ch in (message.text or "") if ch.isdigit())
    if not digits:
        await rich_answer(
            message,
            "እባክዎ ትክክለኛ ቁጥር በብር ያስገቡ (ለምሳሌ <code>20000</code>):"
            if lang == "am"
            else "Please enter a valid number in ETB (e.g. <code>20000</code>):",
        )
        return
    session.profile_draft["salary"] = int(digits)
    await store.save(session)
    await _prompt_location(message, state, lang=lang)


@router.callback_query(F.data.startswith("flow:prof:loc:"))
async def cb_prof_loc(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: Optional[BackendApiClient] = None,
) -> None:
    loc = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["location"] = loc
    await store.save(session)
    if callback.message:
        if not await _edit_return(callback.message, state, store, api, session, "city"):
            await _prompt_skin(callback.message, state, lang=session.language)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:skin:"))
async def cb_prof_skin(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    skin = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["skin"] = skin
    await store.save(session)
    if callback.message:
        await _prompt_height(callback.message, state, lang=session.language)
    await callback.answer()


@router.callback_query(F.data == "flow:prof:height_custom")
async def cb_prof_height_custom(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    session = await store.get(callback.from_user.id)
    await state.set_state(OnboardingStates.waiting_for_height_custom)
    if callback.message:
        await rich_answer(
            callback.message,
            "📏 ቁመትዎን በሜትር ያስገቡ (ለምሳሌ <code>1.75</code>):"
            if session.language == "am"
            else "📏 Enter your height in meters (e.g. <code>1.75</code>):",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:height:"))
async def cb_prof_height(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    height = float(callback.data.split(":")[-1])
    session = await store.get(callback.from_user.id)
    session.profile_draft["height"] = height
    await store.save(session)
    if callback.message:
        await _prompt_body(callback.message, state, lang=session.language)
    await callback.answer()


@router.message(OnboardingStates.waiting_for_height_custom)
async def msg_prof_height_custom(message: Message, state: FSMContext, store: SessionStore) -> None:
    session = await store.get(message.from_user.id)
    lang = session.language
    try:
        h = float((message.text or "").strip().rstrip("m"))
    except ValueError:
        h = -1.0
    if h < MIN_HEIGHT_M or h > MAX_HEIGHT_M:
        await rich_answer(
            message,
            f"እባክዎ በ {MIN_HEIGHT_M} እና {MAX_HEIGHT_M} ሜትር መካከል ቁመት ያስገቡ (ለምሳሌ <code>1.72</code>):"
            if lang == "am"
            else f"Please enter a height between {MIN_HEIGHT_M} and {MAX_HEIGHT_M} meters (e.g. <code>1.72</code>):",
        )
        return
    session.profile_draft["height"] = round(h, 2)
    await store.save(session)
    await _prompt_body(message, state, lang=lang)


@router.callback_query(F.data.startswith("flow:prof:body:"))
async def cb_prof_body(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    body = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["body"] = body
    await store.save(session)
    if callback.message:
        await _prompt_goal(callback.message, state, lang=session.language)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:goal:"))
async def cb_prof_goal(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    goal = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.profile_draft["goal"] = goal
    await store.save(session)
    if callback.message:
        await _prompt_education(callback.message, state, lang=session.language)
    await callback.answer()


@router.callback_query(F.data.startswith("flow:prof:edu:"))
async def cb_prof_education(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: Optional[BackendApiClient] = None,
) -> None:
    """Your own education level (optional: Skip leaves it empty)."""
    choice = callback.data.split(":")[-1]
    session = await store.get(callback.from_user.id)
    if choice.isdigit() and int(choice) < len(EDUCATION_LEVELS):
        session.profile_draft["education"] = EDUCATION_LEVELS[int(choice)]
    elif choice == "skip":
        session.profile_draft.pop("education", None)
    await store.save(session)
    if callback.message:
        if not await _edit_return(callback.message, state, store, api, session, "education"):
            await _profile_part_done(callback.message, session)
    await callback.answer()


async def _profile_part_done(target: Message, session: UserSession) -> None:
    """Part 1 (your info) is finished: congratulate, then start Part 2 (partner preferences)."""
    lang = session.language
    done_text = (
        f"{pe('🎉')} <b>እንኳን ደስ አለዎት! የግል መረጃዎ ተጠናቋል።</b>\n\nአሁን የአጋር ምርጫዎን መምረጥ እንጀምር።"
        if lang == "am"
        else f"{pe('🎉')} <b>Congratulations! You've finished your info.</b>\n\nLet's start picking your partner preferences."
    )
    start_label = "▶️ የአጋር ምርጫ ጀምር" if lang == "am" else "▶️ Start partner preferences"
    await rich_answer(
        target,
        format_flow_profile_preview(session.profile_draft or {}, lang),
        reply_markup=_preview_edit_keyboard("profile", lang),
    )
    await rich_answer(
        target,
        done_text,
        message_effect_id=EFFECT_CONFETTI,
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[ibtn(start_label, "flow:pref:start", style="success")]]
        ),
    )


def _preview_edit_keyboard(form: str, lang: str = "en") -> InlineKeyboardMarkup:
    label = "✏️ ቀይር" if lang == "am" else "✏️ Edit"
    return InlineKeyboardMarkup(inline_keyboard=[[ibtn(label, f"flow:pv:edit:{form}", style="primary")]])


def with_back(kb: Optional[InlineKeyboardMarkup], prev: Optional[str]) -> Optional[InlineKeyboardMarkup]:
    """Append a Previous button that returns to the previous question."""
    if prev is None:
        return kb
    rows = list(kb.inline_keyboard) if kb is not None else []
    rows.append([back_button(prev)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data.startswith("flow:back:"))
async def cb_back(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    """Return to the previous question of a form."""
    key = callback.data.split(":", 2)[-1]
    session = await store.get(callback.from_user.id)
    lang = session.language
    target = callback.message
    if target is None:
        await callback.answer()
        return
    edit_field = (await state.get_data()).get("edit_field")
    if edit_field:
        await _edit_return(target, state, store, None, session, str(edit_field))
        await callback.answer()
        return
    if key in ("name", "age", "gender") and _fayda_locked(session):
        await _start_profile_questions_after_photo(target, state, session)
    elif key == "name":
        await _prompt_name(target, state, lang=lang)
    elif key == "age":
        await _prompt_age(target, state, lang=lang)
    elif key == "gender":
        await _prompt_gender(target, state, lang=lang)
    elif key == "religion":
        await _prompt_religion(target, state, lang=lang)
    elif key == "work":
        await _prompt_work(target, state, lang=lang)
    elif key == "salary":
        # From location, "previous" is salary, or work when the user is a student (salary was skipped).
        if session.profile_draft.get("work_status") == WORK_STATUS_STUDENT:
            await _prompt_work(target, state, lang=lang)
        else:
            await _prompt_salary(target, state, lang=lang)
    elif key == "location":
        await _prompt_location(target, state, lang=lang)
    elif key == "skin":
        await _prompt_skin(target, state, lang=lang)
    elif key == "height":
        await _prompt_height(target, state, lang=lang)
    elif key == "body":
        await _prompt_body(target, state, lang=lang)
    elif key == "pref_age":
        await _prompt_pref_age(target, state, session)
    elif key == "pref_physical":
        await _prompt_pref_physical(target, state, session)
    elif key == "pref_work":
        await _prompt_pref_work_money(target, state, session)
    elif key == "pref_location":
        await _prompt_pref_location(target, state, session)
    elif key == "pref_religion":
        await _prompt_pref_religion(target, state, session)
    elif key == "pref_goal":
        await _prompt_pref_goal(target, state, session)
    await callback.answer()


@router.callback_query(F.data == "flow:pv:edit:pref")
async def cb_preview_edit_pref(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    """Reopen the partner-preference form at the first question."""
    session = await store.get(callback.from_user.id)
    if callback.message:
        await _prompt_pref_age(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data == "flow:pv:edit:profile")
async def cb_preview_edit_profile(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    """Reopen the personal-info form at the first question."""
    session = await store.get(callback.from_user.id)
    if callback.message:
        await _start_profile_questions_after_photo(callback.message, state, session)
    await callback.answer()


@router.callback_query(F.data == "flow:pref:start")
async def cb_pref_start(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    """Step 2 (partner preferences) starts only when the user taps the button."""
    session = await store.get(callback.from_user.id)
    if callback.message:
        await _prompt_pref_age(callback.message, state, session)
    await callback.answer()


# ---------------------------------------------------------------------------
# Match Preferences (6 Type Screens + Optional 7th Sensitive Off By Default)
# ---------------------------------------------------------------------------

@router.callback_query(F.data.startswith("flow:pref:age:"))
async def cb_pref_age(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: Optional[BackendApiClient] = None,
) -> None:
    choice = callback.data.split(":", 3)[-1]
    session = await store.get(callback.from_user.id)
    session.preferences_draft["age_pref"] = choice
    await _pref_step_done(callback, state, store, api, session, "age")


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


# step -> (preferences key, options, prompt) for the pick-many screens
_PREF_MULTI: dict[str, tuple[str, tuple[str, ...]]] = {
    "phys": ("physical", PREF_PHYSICAL_OPTIONS),
    "work": ("work_money", PREF_WORK_MONEY_OPTIONS),
    "loc": ("locations", PREF_LOCATION_OPTIONS),
    "rel": ("religions", PREF_RELIGION_OPTIONS),
    "goal": ("goals", PREF_GOAL_OPTIONS),
    "edu": ("educations", PREF_EDUCATION_OPTIONS),
    "sens": ("sensitive", PREF_SENSITIVE_OPTIONS),
}
_PREF_MULTI_STEP: dict[str, str] = {
    "phys": "physical",
    "work": "work",
    "loc": "location",
    "rel": "religion",
    "goal": "goal",
    "edu": "education",
    "sens": "sensitive",
}
_PREF_PROMPTS = {
    "physical": lambda *a, **k: _prompt_pref_physical(*a, **k),
    "work": lambda *a, **k: _prompt_pref_work_money(*a, **k),
    "location": lambda *a, **k: _prompt_pref_location(*a, **k),
    "religion": lambda *a, **k: _prompt_pref_religion(*a, **k),
    "goal": lambda *a, **k: _prompt_pref_goal(*a, **k),
    "education": lambda *a, **k: _prompt_pref_education(*a, **k),
    "sensitive": lambda *a, **k: _prompt_pref_sensitive(*a, **k),
}
# What Skip clears for each step (no filter for that type).
_PREF_SKIP_CLEARS: dict[str, dict[str, Any]] = {
    "age": {"age_pref": "Any"},
    "location": {"locations": []},
    "religion": {"religions": []},
    "goal": {"goals": []},
    "education": {"educations": []},
    "physical": {"physical": []},
    "work": {"work_money": []},
    "sensitive": {"sensitive": [], "sensitive_enabled": False},
}


@router.callback_query(
    F.data.regexp(r"^flow:pref:(phys|work|loc|rel|goal|edu|sens):\d+$")
)
async def cb_pref_toggle(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    """Tick / untick one option on a pick-many preference screen."""
    _, _, short, idx = callback.data.split(":")
    key, options = _PREF_MULTI[short]
    session = await store.get(callback.from_user.id)
    if not idx.isdigit() or int(idx) >= len(options):
        await callback.answer()
        return
    _toggle_pref_item(session, key, options, idx)
    if short == "sens":
        session.preferences_draft["sensitive_enabled"] = bool(session.preferences_draft.get("sensitive"))
    await store.save(session)
    if callback.message:
        await _PREF_PROMPTS[_PREF_MULTI_STEP[short]](callback.message, state, session, edit_in_place=True)
    await callback.answer()


@router.callback_query(
    F.data.in_(
        {
            "flow:pref:phys_next",
            "flow:pref:work_next",
            "flow:pref:loc_next",
            "flow:pref:rel_next",
            "flow:pref:goal_next",
            "flow:pref:sens_next",
        }
    )
)
async def cb_pref_next(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: Optional[BackendApiClient] = None,
) -> None:
    """Next on a pick-many screen. Nothing ticked means "any" for that type."""
    short = callback.data.split(":")[-1].removesuffix("_next")
    session = await store.get(callback.from_user.id)
    await _pref_step_done(callback, state, store, api, session, _PREF_MULTI_STEP[short])


@router.callback_query(F.data.startswith("flow:pref:skip:"))
async def cb_pref_skip(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: Optional[BackendApiClient] = None,
) -> None:
    step = callback.data.split(":")[-1]
    if step not in _PREF_SKIP_CLEARS:
        await callback.answer()
        return
    session = await store.get(callback.from_user.id)
    session.preferences_draft.update(_PREF_SKIP_CLEARS[step])
    await _pref_step_done(callback, state, store, api, session, step)


async def _pref_step_done(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: Optional[BackendApiClient],
    session: UserSession,
    step: str,
) -> None:
    """Save one preference step, then go to the next one (or back to the edit menu)."""
    await store.save(session)
    target = callback.message
    if target is None:
        await callback.answer()
        return
    if await _edit_return(target, state, store, api, session, f"pref:{step}"):
        await callback.answer("✅")
        return
    await callback.answer()
    if step in _PREF_STEPS and _PREF_STEPS.index(step) + 1 < len(_PREF_STEPS):
        await _prompt_pref_step(_PREF_STEPS[_PREF_STEPS.index(step) + 1], target, state, session)
        return
    await _finish_prefs(target, state, store, api, session)


async def _finish_prefs(
    target: Message,
    state: FSMContext,
    store: SessionStore,
    api: Optional[BackendApiClient],
    session: UserSession,
) -> None:
    """All preference screens answered or skipped -> preview, Terms, Bio, Congrats, Main menu."""
    lang = session.language
    prefs = session.preferences_draft
    prefs["sensitive_enabled"] = bool(prefs.get("sensitive"))
    await store.save(session)
    await rich_answer(
        target,
        format_flow_prefs_preview(session.preferences_draft or {}, lang),
        reply_markup=_preview_edit_keyboard("pref", lang),
    )
    if api is not None:
        await asyncio.gather(_prompt_terms(target, state, session), _sync_profile_and_prefs(session, api))
    else:
        await _prompt_terms(target, state, session)


@router.callback_query(F.data == "flow:pref:done")
async def cb_pref_done(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Done on the last preference screen (education)."""
    session = await _ensure_backend_session(callback, store, api)
    await _pref_step_done(callback, state, store, api, session, "education")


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
    await callback.answer("ውሎች ተቀብለዋል" if session.language == "am" else "Terms accepted")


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
    await callback.answer("ወደ ዋና ማውጫ ተመልሷል" if session.language == "am" else "Returned to Main Menu")


@router.message(OnboardingStates.waiting_for_bio)
async def msg_bio(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await store.get(message.from_user.id)
    lang = session.language
    bio = (message.text or "").strip()[:500]
    if len(bio) < 2:
        has_bio = bool((session.profile_draft or {}).get("bio"))
        await rich_answer(
            message,
            "✏️ እባክዎ አጭር መግለጫ ይጻፉ (ቢያንስ 2 ፊደላት):"
            if lang == "am"
            else "✏️ Please write a short bio (at least 2 characters):",
            reply_markup=flow_bio_keyboard(has_bio=has_bio, lang=lang),
        )
        return
    session.profile_draft["bio"] = bio
    await store.save(session)
    if await _edit_return(message, state, store, api, session, "bio"):
        return
    await _finish_onboarding_congrats_and_home(message, state, store, api, session)


@router.callback_query(F.data == "flow:bio:next")
async def cb_bio_finish(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await _ensure_backend_session(callback, store, api)
    if not (session.profile_draft or {}).get("bio"):
        await callback.answer(
            "እባክዎ መጀመሪያ መግለጫዎን ያስገቡ።"
            if session.language == "am"
            else "Please enter your bio first.",
            show_alert=True,
        )
        return
    await callback.answer()
    if callback.message:
        if await _edit_return(callback.message, state, store, api, session, "bio"):
            return
        await _finish_onboarding_congrats_and_home(callback.message, state, store, api, session)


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
    await callback.answer()
    session = await _ensure_backend_session(callback, store, api)
    if callback.message:
        await _send_main_menu(callback.message, session, state)


def _is_main_menu(message: Message) -> bool:
    markup = getattr(message, "reply_markup", None)
    rows = getattr(markup, "inline_keyboard", None) or []
    return any(getattr(b, "callback_data", None) == "flow:matches" for row in rows for b in row)


async def _send_explore_link(target: Message, session: UserSession, url: str) -> None:
    """Just the page: a link with its Instant View preview and one button."""
    await rich_answer(
        target,
        f'{pe("🔍")} <a href="{url}">{"አጋር ፈልግ" if session.language == "am" else "Explore"}</a>',
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[ibtn(tr_label("Explore", session.language), url=url, emoji="🔍", style="primary")]]
        ),
        link_preview_options=LinkPreviewOptions(url=url, prefer_large_media=True),
    )


async def _open_explore_page(
    target: Message,
    session: UserSession,
    store: SessionStore,
    api: BackendApiClient,
    telegraph: Optional[TelegraphService],
    *,
    menu_message: Optional[Message] = None,
) -> Optional[str]:
    """Build the Instant View page without an extra message in between.

    If ``menu_message`` is given, its አጋር ፈልግ button is swapped for a direct link to the
    page. Returns the URL, or None after falling back to the profile cards.
    """
    url = await _refresh_explore_page(target, session, api=api, store=store, telegraph=telegraph)
    if not url:
        await _show_explore_card(target, session, store, onboarding_mode=False)
        return None
    if menu_message is not None:
        try:
            await menu_message.edit_reply_markup(
                reply_markup=flow_main_menu_keyboard(
                    is_verified=session.is_verified,
                    lang=session.language,
                    explore_url=url,
                    game_url=_configured_game_url(),
                )
            )
        except Exception as exc:
            logger.debug("explore menu button swap failed: %s", exc)
    return url


@router.callback_query(F.data == "flow:exp:browse")
async def cb_explore_browse(callback: CallbackQuery, store: SessionStore) -> None:
    await callback.answer()
    session = await store.get(callback.from_user.id)
    session.discovery_index = 0
    if callback.message:
        await _show_explore_card(callback.message, session, store, onboarding_mode=False)


@router.callback_query(F.data == "flow:explore")
async def cb_home_explore(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    telegraph: Optional[TelegraphService] = None,
) -> None:
    await state.clear()
    session = await _ensure_backend_session(callback, store, api)
    if session.is_profile_complete and session.telegram_id not in _SYNCED_THIS_RUN:
        await _ensure_synced_to_backend(session, api)
    if not callback.message:
        await callback.answer()
        return
    # Only reached when the menu had no page link yet (Telegram can't open a web page
    # from a callback button): build the page, turn this button into a direct link.
    on_menu = _is_main_menu(callback.message)
    url = await _open_explore_page(
        callback.message, session, store, api, telegraph,
        menu_message=callback.message if on_menu else None,
    )
    if url and not on_menu:
        await callback.answer()
        await _send_explore_link(callback.message, session, url)
    elif url:
        await callback.answer(
            "ገጹ ዝግጁ ነው — አጋር ፈልግን እንደገና ይጫኑ" if session.language == "am"
            else "Page ready — tap Explore again to open it",
        )
    else:
        await callback.answer()


@router.callback_query(F.data == "flow:matches")
async def cb_home_matches(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await callback.answer()
    await state.clear()
    session = await _ensure_backend_session(callback, store, api)
    if session.is_profile_complete and session.telegram_id not in _SYNCED_THIS_RUN:
        await _ensure_synced_to_backend(session, api)
    matches: list[dict[str, Any]] = []
    try:
        matches = await api.get_top5_matches(session)
    except Exception:
        matches = []
    if matches:
        try:
            matches = await _merge_local_session_photo_state(session, matches, store)
        except Exception as exc:
            logger.debug("matches photo state merge warning: %s", exc)
    if not matches:
        candidates = await _fetch_explore_profiles(session, api, store=store)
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
    if callback.message:
        await _show_match_card(callback.message, session, store)
    else:
        await store.save(session)


@router.callback_query(F.data.in_({"flow:match:prev", "flow:match:next"}))
async def cb_match_nav(callback: CallbackQuery, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    matches = session.matches_cache or []
    if not matches:
        await callback.answer("ምንም ተዛማጆች የሉም" if session.language == "am" else "No matches")
        return
    await callback.answer()
    step = -1 if callback.data.endswith("prev") else 1
    session.matches_index = (session.matches_index + step) % len(matches)
    if callback.message:
        await _show_match_card(callback.message, session, store, edit_in_place=True)
    else:
        await store.save(session)


def _mark_interest_sent_keyboard(
    markup: Optional[InlineKeyboardMarkup],
    target_id: str,
    lang: str,
) -> Optional[InlineKeyboardMarkup]:
    """Replace the Send Interest button on a card with an 'Interest Sent' indicator."""
    if not isinstance(markup, InlineKeyboardMarkup):
        return None
    changed = False
    new_rows = []
    target_cb = f"flow:like:{target_id}"
    for row in markup.inline_keyboard:
        new_row = []
        for btn in row:
            if btn.callback_data == target_cb:
                new_row.append(ibtn(tr_label("Interest Sent 💖", lang), "flow:noop", style="success"))
                changed = True
            else:
                new_row.append(btn)
        new_rows.append(new_row)
    return InlineKeyboardMarkup(inline_keyboard=new_rows) if changed else None


@router.callback_query(F.data.startswith("flow:like:"))
async def cb_flow_like(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await send_interest(callback, store, api, callback.data.split(":", 2)[-1])


async def send_interest(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
    target_id: str,
) -> None:
    """Send a free interest. Payment is only asked later, if the other person accepts."""
    session = await _ensure_backend_session(callback, store, api)
    lang = session.language
    if is_connected_with(session, target_id):
        setattr(callback, "_failed", True)
        await callback.answer(
            "ቀድሞውኑ ተገናኝተዋል። በግንኙነቶች ውስጥ ይመልከቱ።"
            if lang == "am"
            else "You're already connected with this person. Find them in My Connections.",
            show_alert=True,
        )
        return
    if not session.is_verified:
        await callback.answer(
            "ፍላጎት ለመላክ መጀመሪያ በፋይዳ መታወቂያ ያረጋግጡ!"
            if lang == "am"
            else "Verify with Fayda ID first to send interest!",
            show_alert=True,
        )
        return

    if session.telegram_id not in _SYNCED_THIS_RUN:
        await _ensure_synced_to_backend(session, api)

    res: dict[str, Any] = {}
    offline_fallback = False
    try:
        res = await api.create_connection_request(session, target_id)
    except ApiError as exc:
        if exc.code == "INSUFFICIENT_COINS":
            from .wallet import prompt_low_balance

            setattr(callback, "_failed", True)
            await prompt_low_balance(callback, session, exc.payload)
            await store.save(session)
            return
        if exc.is_verification_required and session.is_verified:
            await _ensure_synced_to_backend(session, api)
            try:
                res = await api.create_connection_request(session, target_id)
            except ApiError as retry_exc:
                if retry_exc.code == "INSUFFICIENT_COINS":
                    from .wallet import prompt_low_balance

                    setattr(callback, "_failed", True)
                    await prompt_low_balance(callback, session, retry_exc.payload)
                    return
                if retry_exc.code == "BACKEND_UNAVAILABLE":
                    offline_fallback = True
                else:
                    setattr(callback, "_failed", True)
                    await callback.answer(retry_exc.message[:180], show_alert=True)
                    return
        elif exc.code == "BACKEND_UNAVAILABLE":
            offline_fallback = True
        else:
            setattr(callback, "_failed", True)
            await callback.answer(exc.message[:180], show_alert=True)
            return
    except Exception as exc:
        logger.debug("create_connection_request fallback: %s", exc)
        offline_fallback = True

    req_obj = res.get("request") if isinstance(res.get("request"), dict) else {}
    req_id = str(req_obj.get("id") or "")
    ref = str(req_obj.get("reference") or "")

    if res.get("alreadyAccepted"):
        setattr(callback, "_failed", True)
        await callback.answer(
            "ቀድሞውኑ ተቀብለዋል! ክፍያውን ያጠናቅቁ።"
            if lang == "am"
            else "Already accepted! Complete payment to unlock contact.",
            show_alert=True,
        )
        if callback.message and req_id:
            from ..keyboards import connection_payment_keyboard

            await rich_answer(
                callback.message,
                (
                    f"{pe('🎉')} <b>ቀድሞውኑ ተቀብለዋል!</b>\n\n"
                    f"• <b>ማጣቀሻ:</b> <code>{escape(ref or req_id)}</code>\n\n"
                    "የመገናኛ መረጃውን ለመክፈት ክፍያውን ያጠናቅቁ።"
                    if lang == "am"
                    else f"{pe('🎉')} <b>Already Accepted!</b>\n\n"
                    f"• <b>Reference:</b> <code>{escape(ref or req_id)}</code>\n\n"
                    "Continue to payment to unlock mutual contact details."
                ),
                reply_markup=connection_payment_keyboard(req_id, lang=lang),
            )
        return

    already_pending = bool(res.get("alreadyPending"))
    if not already_pending:
        bot_obj = getattr(callback, "bot", None) or (
            getattr(callback.message, "bot", None) if callback.message else None
        )
        cached_prof = _find_cached_profile(session, target_id)
        sender_display = (
            getattr(callback.from_user, "first_name", "") if callback.from_user else ""
        )
        await notify_interest_recipient(
            bot_obj,
            store,
            session,
            target_id,
            request_id=req_id,
            reference=ref,
            req_obj=req_obj,
            cached_profile=cached_prof,
            sender_display_name=str(sender_display or ""),
        )
        rec_tg_id = await resolve_target_telegram_id(
            target_id,
            store,
            req_obj,
            cached_prof,
            telegram_id_keys=("receiverTelegramId", "targetTelegramId", "telegramId", "telegram_id"),
        )
        if rec_tg_id and rec_tg_id != session.telegram_id:
            rec_sess = await store.get(rec_tg_id)
            if _sync_viewer_cached_photo_permission(rec_sess, session, granted=True):
                await store.save(rec_sess)

    if callback.message:
        setattr(callback.message, "_edited_in_place", True)
        updated_kb = _mark_interest_sent_keyboard(
            getattr(callback.message, "reply_markup", None),
            target_id,
            lang,
        )
        if updated_kb is not None and hasattr(callback.message, "edit_reply_markup"):
            try:
                await callback.message.edit_reply_markup(reply_markup=updated_kb)
            except Exception:
                pass

    if already_pending:
        toast = (
            "ፍላጎት ቀድሞውኑ ተልኳል — ምላሽ በመጠባበቅ ላይ ⏳"
            if lang == "am"
            else "Interest already sent — awaiting response ⏳"
        )
    elif offline_fallback:
        toast = "ፍላጎት ተመዝግቧል 💖" if lang == "am" else "Interest sent 💖"
    else:
        toast = "ፍላጎት ተልኳል 💖" if lang == "am" else "Interest sent 💖"
    await callback.answer(toast)


def _find_cached_profile(session: UserSession, owner_id: str) -> dict[str, Any]:
    for lst in (session.discovery_profiles or [], session.matches_cache or []):
        for p in lst:
            pid = str(p.get("user_id") or p.get("userId") or "")
            if pid == owner_id:
                return p
    return {}


@router.callback_query(F.data.startswith("flow:photo_perm:req:"))
async def cb_flow_photo_perm_request(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    """Request permission from private-photo owner to view their photo."""
    owner_id = callback.data.split(":", 3)[-1]
    session = await _ensure_backend_session(callback, store, api)
    lang = session.language
    if not session.is_verified:
        await callback.answer(
            "ፈቃድ ለመጠየቅ መጀመሪያ በፋይዳ መታወቂያ ያረጋግጡ!"
            if lang == "am"
            else "Verify with Fayda ID first to request photo permission!",
            show_alert=True,
        )
        return

    res: dict[str, Any] = {}
    try:
        res = await api.request_photo_permission(session, owner_id)
    except Exception as exc:
        logger.debug("request_photo_permission fallback: %s", exc)

    perm_obj = res.get("permission") if isinstance(res.get("permission"), dict) else {}
    perm_id = str(perm_obj.get("id") or f"pp-{session.telegram_id}-{owner_id}")
    cached_prof = _find_cached_profile(session, owner_id)
    bot_obj = getattr(callback, "bot", None) or (
        getattr(callback.message, "bot", None) if callback.message else None
    )
    requester_display = (
        getattr(callback.from_user, "first_name", "") if callback.from_user else ""
    )
    await notify_photo_permission_request(
        bot_obj,
        store,
        session,
        owner_id,
        perm_id=perm_id,
        perm_obj=perm_obj,
        cached_profile=cached_prof,
        requester_display_name=str(requester_display or ""),
        use_flow_keyboard=True,
    )
    owner_tg_id = await resolve_target_telegram_id(
        owner_id,
        store,
        perm_obj,
        cached_prof,
        telegram_id_keys=("ownerTelegramId", "telegramId", "telegram_id"),
    )
    if owner_tg_id and owner_tg_id != session.telegram_id:
        owner_sess = await store.get(owner_tg_id)
        if _sync_viewer_cached_photo_permission(owner_sess, session, granted=True):
            await store.save(owner_sess)

    await callback.answer(
        "🔒 የፎቶ ፈቃድ ጥያቄ ተልኳል!" if lang == "am" else "🔒 Photo permission requested!",
        show_alert=True,
    )


def _matches_owner_entry(entry: dict[str, Any], owner_sess: UserSession) -> bool:
    entry_tg = str(entry.get("telegram_id") or entry.get("telegramId") or "").strip()
    if entry_tg and entry_tg == str(owner_sess.telegram_id):
        return True
    entry_uid = str(entry.get("user_id") or entry.get("userId") or "").strip()
    if entry_uid and (
        (owner_sess.user_id and entry_uid == owner_sess.user_id)
        or entry_uid == f"usr-tg-{owner_sess.telegram_id}"
    ):
        return True
    return False


def _sync_viewer_cached_photo_permission(
    viewer_sess: UserSession,
    owner_sess: UserSession,
    *,
    granted: bool,
) -> bool:
    """Update cached Explore/Match entries in viewer_sess so subsequent swipes match permission."""
    changed = False
    is_private_vis = (owner_sess.photo_visibility or "PUBLIC").upper() == "PRIVATE"
    for lst in (viewer_sess.discovery_profiles, viewer_sess.matches_cache):
        if not lst:
            continue
        for entry in lst:
            if not _matches_owner_entry(entry, owner_sess):
                continue
            changed = True
            if granted:
                entry["hasPhotoPermission"] = True
                entry["has_photo_permission"] = True
                entry["isPrivatePhoto"] = False
                entry["is_private_photo"] = False
                if viewer_sess.is_verified:
                    entry["photos_locked"] = False
                    entry["photosLocked"] = False
                    if owner_sess.photo_file_id:
                        entry["photo_file_id"] = owner_sess.photo_file_id
                    if owner_sess.photo_url:
                        entry["photo_url"] = owner_sess.photo_url
                        entry["photoUrl"] = owner_sess.photo_url
            elif is_private_vis:
                entry["hasPhotoPermission"] = False
                entry["has_photo_permission"] = False
                entry["isPrivatePhoto"] = True
                entry["is_private_photo"] = True
                entry["photos_locked"] = True
                entry["photosLocked"] = True
                entry["photo_file_id"] = ""
                entry["photo_url"] = ""
                entry["photoUrl"] = ""
                entry["photos"] = []
    return changed


@router.callback_query(F.data.startswith("flow:photo_perm:grant:"))
async def cb_flow_photo_perm_grant(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    parts = callback.data.split(":")
    perm_id = parts[3] if len(parts) > 3 else ""
    requester_tg_id = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0
    session = await _ensure_backend_session(callback, store, api)
    lang = session.language

    req_sess: Optional[UserSession] = await store.get(requester_tg_id) if requester_tg_id else None
    owner_changed = False
    if requester_tg_id and requester_tg_id not in session.photo_allowed_tg_ids:
        session.photo_allowed_tg_ids.append(requester_tg_id)
        owner_changed = True
    if req_sess and req_sess.user_id and req_sess.user_id not in session.photo_allowed_user_ids:
        session.photo_allowed_user_ids.append(req_sess.user_id)
        owner_changed = True
    if owner_changed:
        await store.save(session)

    if req_sess is not None and _sync_viewer_cached_photo_permission(req_sess, session, granted=True):
        await store.save(req_sess)

    if session.access_token and perm_id:
        try:
            await api.respond_photo_permission(
                session,
                perm_id,
                "ALLOW",
                requester_id=(req_sess.user_id if req_sess and req_sess.user_id else None),
                requester_tg_id=(requester_tg_id or None),
            )
        except Exception as exc:
            logger.debug("respond_photo_permission allow warning: %s", exc)

    bot_obj = getattr(callback, "bot", None) or (
        getattr(callback.message, "bot", None) if callback.message else None
    )
    if bot_obj is not None and requester_tg_id and req_sess is not None:
        try:
            req_lang = req_sess.language or "en"
            owner_name = escape(
                str((session.profile_draft or {}).get("name") or callback.from_user.first_name or "Member")
            )
            caption = (
                f"✅ <b>{owner_name}</b> ግላዊ ፎቶውን/ዋን እንዲያዩ ፈቅደዋል!"
                if req_lang == "am"
                else f"✅ <b>{owner_name}</b> allowed you to view their private photo!"
            )
            photo_ref = session.photo_file_id or session.photo_url
            owner_uid = session.user_id or f"usr-tg-{session.telegram_id}"
            unlock_rows: list[list[Any]] = []
            if req_sess.is_verified:
                unlock_rows.append(
                    [ibtn(tr_label("Send Interest", req_lang), f"flow:like:{owner_uid}", emoji="💖", style="primary")]
                )
            else:
                unlock_rows.append(
                    [ibtn(tr_label("Verify with Fayda", req_lang), "flow:step:verify", emoji="🪪", style="success")]
                )
            unlock_rows.append(
                [
                    ibtn(tr_label("Explore", req_lang), "flow:explore", emoji="🔍"),
                    ibtn(tr_label("Home", req_lang), "flow:home", emoji="🏠", style="primary"),
                ]
            )
            unlock_kb = InlineKeyboardMarkup(inline_keyboard=unlock_rows)
            await send_bot_photo_or_message(
                bot_obj,
                requester_tg_id,
                caption,
                photo=photo_ref,
                reply_markup=unlock_kb,
            )
        except Exception as exc:
            logger.debug("Requester photo unlock delivery skipped: %s", exc)

    if callback.message:
        owner_nav_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    ibtn(tr_label("Explore", lang), "flow:explore", emoji="🔍"),
                    ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary"),
                ]
            ]
        )
        await rich_answer(
            callback.message,
            "✅ <b>ፈቃድ ተሰጥቷል</b>\n\nይህ አባል አሁን ግላዊ ፎቶዎን ማየት ይችላል።"
            if lang == "am"
            else "✅ <b>Permission Granted</b>\n\nThis member can now view your private photo.",
            reply_markup=owner_nav_kb,
        )
    await callback.answer("ፈቃድ ተሰጥቷል ✅" if lang == "am" else "Permission granted ✅")


@router.callback_query(F.data.startswith("flow:photo_perm:decline:"))
async def cb_flow_photo_perm_decline(
    callback: CallbackQuery,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    parts = callback.data.split(":")
    perm_id = parts[3] if len(parts) > 3 else ""
    requester_tg_id = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0
    session = await _ensure_backend_session(callback, store, api)
    lang = session.language

    req_sess: Optional[UserSession] = await store.get(requester_tg_id) if requester_tg_id else None
    owner_changed = False
    if requester_tg_id and requester_tg_id in session.photo_allowed_tg_ids:
        session.photo_allowed_tg_ids = [x for x in session.photo_allowed_tg_ids if x != requester_tg_id]
        owner_changed = True
    if req_sess and req_sess.user_id and req_sess.user_id in session.photo_allowed_user_ids:
        session.photo_allowed_user_ids = [x for x in session.photo_allowed_user_ids if x != req_sess.user_id]
        owner_changed = True
    if owner_changed:
        await store.save(session)

    if req_sess is not None and _sync_viewer_cached_photo_permission(req_sess, session, granted=False):
        await store.save(req_sess)

    if session.access_token and perm_id:
        try:
            await api.respond_photo_permission(
                session,
                perm_id,
                "DECLINE",
                requester_id=(req_sess.user_id if req_sess and req_sess.user_id else None),
                requester_tg_id=(requester_tg_id or None),
            )
        except Exception as exc:
            logger.debug("respond_photo_permission decline warning: %s", exc)

    if callback.message:
        owner_nav_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    ibtn(tr_label("Explore", lang), "flow:explore", emoji="🔍"),
                    ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary"),
                ]
            ]
        )
        await rich_answer(
            callback.message,
            "❌ <b>ፈቃድ ተከልክሏል</b>\n\nፎቶዎ በSpoiler ተቆልፎ ይቆያል።"
            if lang == "am"
            else "❌ <b>Permission Declined</b>\n\nYour photo remains private and spoiler-locked.",
            reply_markup=owner_nav_kb,
        )
    await callback.answer("ተከልክሏል" if lang == "am" else "Declined")


# ---------------------------------------------------------------------------
# Edit Profile: a menu of fields; each button edits only that field, saves,
# and comes back here. The registration form is never restarted.
# ---------------------------------------------------------------------------

def _edit_menu_text(session: UserSession, *, saved: bool = False) -> str:
    lang = session.language
    d = session.profile_draft or {}
    has_photo = bool(session.photo_file_id or session.photo_url)
    bio = str(d.get("bio") or "")
    bio_short = escape(bio[:60] + ("…" if len(bio) > 60 else "")) if bio else "—"
    edu = d.get("education")
    rows_am = [
        f"• <b>ፎቶ:</b> {'✅' if has_photo else '—'}",
        f"• <b>መግለጫ:</b> {bio_short}",
        f"• <b>ዕድሜ:</b> {escape(str(d.get('age') or '—'))}",
        f"• <b>ከተማ:</b> {escape(tr_label(str(d.get('location') or '—'), 'am'))}",
        f"• <b>ትምህርት:</b> {escape(tr_label(str(edu), 'am')) if edu else '—'}",
    ]
    rows_en = [
        f"• <b>Photo:</b> {'✅' if has_photo else '—'}",
        f"• <b>Bio:</b> {bio_short}",
        f"• <b>Age:</b> {escape(str(d.get('age') or '—'))}",
        f"• <b>City:</b> {escape(str(d.get('location') or '—'))}",
        f"• <b>Education:</b> {escape(str(edu)) if edu else '—'}",
    ]
    if lang == "am":
        head = ("✅ <b>ተቀምጧል!</b>\n\n" if saved else "") + "✏️ <b>መገለጫ ያስተካክሉ</b>\n\nመቀየር የሚፈልጉትን ይምረጡ:\n\n"
        return head + "\n".join(rows_am)
    head = ("✅ <b>Saved!</b>\n\n" if saved else "") + "✏️ <b>Edit Profile</b>\n\nChoose what to change:\n\n"
    return head + "\n".join(rows_en)


async def _send_edit_menu(target: Message, session: UserSession, *, saved: bool = False) -> None:
    await rich_answer(
        target,
        _edit_menu_text(session, saved=saved),
        reply_markup=edit_profile_menu_keyboard(session.language, age_locked=_fayda_locked(session)),
    )


async def _send_edit_prefs_menu(target: Message, session: UserSession, *, saved: bool = False) -> None:
    lang = session.language
    text = format_flow_prefs_preview(session.preferences_draft or {}, lang)
    head = ("✅ <b>ተቀምጧል!</b>\n\n" if lang == "am" else "✅ <b>Saved!</b>\n\n") if saved else ""
    hint = "\n\nመቀየር የሚፈልጉትን ምርጫ ይምረጡ:" if lang == "am" else "\n\nChoose a preference to change:"
    await rich_answer(target, head + text + hint, reply_markup=edit_prefs_menu_keyboard(lang))


async def _edit_return(
    target: Message,
    state: FSMContext,
    store: SessionStore,
    api: Optional[BackendApiClient],
    session: UserSession,
    field: str,
) -> bool:
    """If this answer came from the Edit Profile menu, save it and go back to that menu."""
    data = await state.get_data()
    if data.get("edit_field") != field:
        return False
    await state.clear()
    await store.save(session)
    if api is not None:
        await _sync_profile_and_prefs(session, api)
    if field.startswith("pref:"):
        await _send_edit_prefs_menu(target, session, saved=True)
    else:
        await _send_edit_menu(target, session, saved=True)
    return True


@router.callback_query(F.data == "flow:edit_profile")
async def cb_edit_profile(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
) -> None:
    await callback.answer()
    session = await store.get(callback.from_user.id)
    await state.clear()
    if callback.message:
        await _send_edit_menu(callback.message, session)


@router.callback_query(F.data == "flow:ed:prefs")
async def cb_edit_prefs_menu(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    await callback.answer()
    session = await store.get(callback.from_user.id)
    await state.clear()
    if callback.message:
        await _send_edit_prefs_menu(callback.message, session)


@router.callback_query(F.data.startswith("flow:ed:pref:"))
async def cb_edit_one_pref(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    step = callback.data.split(":")[-1]
    session = await store.get(callback.from_user.id)
    if step not in _PREF_SKIP_CLEARS or callback.message is None:
        await callback.answer()
        return
    await callback.answer()
    await state.clear()
    await state.update_data(edit_field=f"pref:{step}")
    await _prompt_pref_step(step, callback.message, state, session)


@router.callback_query(F.data.in_({"flow:ed:photo", "flow:ed:bio", "flow:ed:age", "flow:ed:city", "flow:ed:edu"}))
async def cb_edit_one_field(callback: CallbackQuery, state: FSMContext, store: SessionStore) -> None:
    field = callback.data.split(":")[-1]
    session = await store.get(callback.from_user.id)
    lang = session.language
    if field == "age" and _fayda_locked(session):
        await callback.answer(
            "ዕድሜዎ ከተረጋገጠው የፋይዳ መታወቂያዎ የመጣ ስለሆነ መቀየር አይቻልም።"
            if lang == "am"
            else "Your age comes from your verified Fayda ID, so it can't be changed.",
            show_alert=True,
        )
        return
    await callback.answer()
    target = callback.message
    if target is None:
        return
    await state.clear()
    if field == "photo":
        await state.update_data(edit_field="photo")
        await _prompt_profile_photo(target, state, session, onboarding_mode=False)
    elif field == "bio":
        await state.update_data(edit_field="bio")
        await _prompt_bio(target, state, session)
    elif field == "age":
        await state.update_data(edit_field="age")
        await _prompt_age(target, state, lang=lang)
    elif field == "city":
        await state.update_data(edit_field="city")
        await _prompt_location(target, state, lang=lang)
    else:
        await state.update_data(edit_field="education")
        await _prompt_education(target, state, lang=lang)


@router.callback_query(F.data == "flow:settings")
async def cb_home_settings(callback: CallbackQuery, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    if callback.message:
        await rich_answer(
            callback.message,
            "⚙️ <b>ቅንብሮች</b>\n\nእገዛ፣ ውሎች፣ ቋንቋ፣ ግላዊነትና ደህንነት፣ ወይም አካውንት መሰረዝ።"
            if session.language == "am"
            else "⚙️ <b>Settings</b>\n\nHelp, terms, language, privacy &amp; safety, or delete your account.",
            reply_markup=flow_settings_keyboard(session.language),
        )
    await callback.answer()


@router.callback_query(F.data == "flow:help")
async def cb_home_help(callback: CallbackQuery, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    if callback.message:
        await rich_answer(
            callback.message,
            format_flow_help(session.language),
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn(tr_label("Home", session.language), "flow:home", emoji="🏠", style="primary")]
                ]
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
            reply_markup=flow_terms_keyboard(
                show_agree=not session.terms_accepted,
                lang=session.language,
            ),
        )
    await callback.answer()


@router.callback_query(F.data == "flow:delete_prompt")
async def cb_flow_delete_prompt(callback: CallbackQuery, store: SessionStore) -> None:
    session = await store.get(callback.from_user.id)
    lang = session.language
    text = (
        "🗑 <b>አካውንት ሰርዝ — እርግጠኛ ነዎት?</b>\n\n"
        "• መገለጫዎ፣ ፎቶዎ፣ ምርጫዎችዎ እና የFayda ማረጋገጫዎ በቋሚነት ይሰረዛሉ።\n"
        "• የክፍያ ማጣቀሻዎች (ያለ ስምዎ) እና ስለ አካውንቱ የቀረቡ የደህንነት ሪፖርቶች ይቀመጣሉ።\n"
        "• ይህ እርምጃ ወደኋላ መመለስ አይቻልም።"
        if lang == "am"
        else "🗑 <b>Delete Account — Are you sure?</b>\n\n"
        "• Your profile, photo, match preferences, and verification data will be permanently deleted.\n"
        "• Payment references (without your name) and safety reports about the account are kept.\n"
        "• <b>This action cannot be undone.</b>"
    )
    if callback.message:
        await rich_answer(
            callback.message,
            text,
            reply_markup=flow_delete_confirm_keyboard(lang=lang),
        )
    await callback.answer()


@router.callback_query(F.data == "flow:delete_confirm")
async def cb_flow_delete_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    user = callback.from_user
    lang = "en"
    if user:
        _SYNCED_THIS_RUN.discard(user.id)
        session = await store.get(user.id)
        lang = session.language or "en"
        from .chat import delete_account_everywhere, delete_failed_text

        if not await delete_account_everywhere(callback.bot, store, api, session):
            await callback.answer(delete_failed_text(lang), show_alert=True)
            return
    await state.clear()

    done_text = (
        "👋 <b>አካውንትዎ በቋሚነት ተሰርዟል።</b>\n\n"
        "መገለጫዎ፣ ፎቶዎችዎ እና ምርጫዎችዎ ተወግደዋል። እንደገና ለመጀመር <b>ከአዲስ ጀምር</b> ወይም /start ይጫኑ።"
        if lang == "am"
        else "👋 <b>Your account has been permanently deleted.</b>\n\n"
        "Your profile, photos, and preferences have been removed.\n\n"
        "Tap <b>Start Fresh</b> or /start anytime to rejoin."
    )
    if callback.message:
        await rich_answer(
            callback.message,
            done_text,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[ibtn(tr_label("Start Fresh", lang), "flow:start_fresh", emoji="✨", style="primary")]]
            ),
        )
    await callback.answer("አካውንት ተሰርዟል" if lang == "am" else "Account deleted")


@router.callback_query(F.data == "flow:start_fresh")
async def cb_flow_start_fresh(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await _ensure_backend_session(callback, store, api)
    await state.set_state(OnboardingStates.waiting_for_language)
    if callback.message:
        await rich_answer(
            callback.message,
            format_flow_welcome(session.language),
            reply_markup=flow_language_keyboard(),
            message_effect_id=EFFECT_HEART,
        )
    await callback.answer()


@router.callback_query(F.data == "flow:noop")
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer()
