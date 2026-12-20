"""Exact matching and profile sanitization engine for Agar dating bot.

Rules enforced:
- 18+ only: hard age check (candidates under 18 are always excluded).
- Within a preference type: OR (matching ANY selected option satisfies that type).
- Between preference types: AND (must satisfy ALL non-empty types; empty types ignored).
- Sensitive filter: optional, off by default, evaluated privately, NEVER shown on profiles.
- Verification: unlocks photos; unverified viewers receive locked photo metadata.
- Matches returns Top 5 candidates.
"""

from __future__ import annotations

import re
from typing import Any

from .constants import FLOW_CITIES, MIN_AGE, TOP_LIMIT

_ETHIOPIAN_CITY_SET = {c.lower() for c in FLOW_CITIES} | {"all ethiopia"}
_SENSITIVE_KEYS = ("sensitive_status", "sensitiveStatus", "sensitive", "virgin", "virginity")


def _norm(val: Any) -> str:
    return str(val or "").strip().lower()


def _as_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _as_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def _extract_primary_photo(candidate: dict[str, Any]) -> str:
    if candidate.get("photo_url"):
        return str(candidate["photo_url"])
    if candidate.get("photoUrl"):
        return str(candidate["photoUrl"])
    primary = candidate.get("primaryPhoto")
    if isinstance(primary, dict) and primary.get("url"):
        return str(primary["url"])
    photos = candidate.get("photos")
    if isinstance(photos, list):
        for ph in photos:
            if isinstance(ph, dict) and ph.get("url"):
                return str(ph["url"])
            if isinstance(ph, str) and ph:
                return ph
    return ""


def sanitize_profile_for_viewer(
    candidate: dict[str, Any],
    *,
    viewer_is_verified: bool,
) -> dict[str, Any]:
    """Strip private sensitive fields and lock photos when unverified or private without permission."""
    visibility = str(candidate.get("photoVisibility") or candidate.get("photo_visibility") or "PUBLIC").upper()
    has_perm = bool(
        candidate.get("has_photo_permission")
        or candidate.get("hasPhotoPermission")
        or (
            candidate.get("isPrivatePhoto") is False
            and candidate.get("photosLocked") is False
        )
    )
    is_private_setting = visibility == "PRIVATE" or bool(
        candidate.get("isPrivatePhoto") or candidate.get("is_private_photo")
    )
    is_private_locked = is_private_setting and not has_perm
    photos_locked = (not viewer_is_verified) or is_private_locked

    photo_url = _extract_primary_photo(candidate) if not photos_locked else ""
    photo_file_id = (
        str(candidate.get("photo_file_id") or candidate.get("photoFileId") or "")
        if not photos_locked
        else ""
    )
    photos = (candidate.get("photos") or []) if not photos_locked else []

    public: dict[str, Any] = {
        "user_id": str(candidate.get("user_id") or candidate.get("userId") or ""),
        "userId": str(candidate.get("userId") or candidate.get("user_id") or ""),
        "telegram_id": candidate.get("telegram_id") or candidate.get("telegramId"),
        "name": candidate.get("name") or candidate.get("firstName") or candidate.get("fullName") or "Member",
        "firstName": candidate.get("firstName") or candidate.get("name") or "Member",
        "age": _as_int(candidate.get("age")),
        "gender": candidate.get("gender") or "",
        "religion": candidate.get("religion") or "",
        "work_status": candidate.get("work_status") or candidate.get("workStatus") or "",
        "work": candidate.get("work") or candidate.get("jobName") or "",
        "salary": _as_int(candidate.get("salary")),
        "location": candidate.get("location") or candidate.get("city") or "",
        "city": candidate.get("city") or candidate.get("location") or "",
        "skin": candidate.get("skin") or "",
        "height": _as_float(candidate.get("height")),
        "body": candidate.get("body") or "",
        "goal": candidate.get("goal") or candidate.get("relationshipGoal") or "",
        "relationshipGoal": candidate.get("relationshipGoal") or candidate.get("goal") or "",
        "bio": candidate.get("bio") or "",
        "is_verified": bool(candidate.get("is_verified") or candidate.get("isVerified")),
        "isVerified": bool(candidate.get("isVerified") or candidate.get("is_verified")),
        "photoVisibility": "PRIVATE" if is_private_setting else "PUBLIC",
        "isPrivatePhoto": is_private_locked,
        "is_private_photo": is_private_locked,
        "hasPhotoPermission": has_perm,
        "has_photo_permission": has_perm,
        "photos_locked": photos_locked,
        "photosLocked": photos_locked,
        "photo_file_id": photo_file_id,
        "photo_url": photo_url,
        "photoUrl": photo_url,
        "photos": photos,
    }
    for key in _SENSITIVE_KEYS:
        public.pop(key, None)
    return public


def _match_age(pref_age: str, viewer: dict[str, Any], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Type 1: Age (pick one: Above my age, Under my age, Any). Always 18+."""
    cand_age = _as_int(candidate.get("age"))
    if cand_age is None or cand_age < MIN_AGE:
        return False, 0

    choice = _norm(pref_age)
    if not choice or choice == "any":
        return True, 0

    # Age range: "25-30" or "46+"
    rng = re.fullmatch(r"(\d{2})\s*-\s*(\d{2,3})", choice)
    if rng:
        ok = int(rng.group(1)) <= cand_age <= int(rng.group(2))
        return ok, (1 if ok else 0)
    plus = re.fullmatch(r"(\d{2})\s*\+", choice)
    if plus:
        ok = cand_age >= int(plus.group(1))
        return ok, (1 if ok else 0)

    my_age = _as_int(viewer.get("age"))
    if my_age is None:
        return True, 0

    if "above" in choice:
        return (cand_age > my_age), (1 if cand_age > my_age else 0)
    if "under" in choice:
        return (cand_age < my_age), (1 if cand_age < my_age else 0)
    return True, 0


def _match_physical(selected: list[str], viewer: dict[str, Any], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Type 2: Physical (pick many — OR within type)."""
    opts = [_norm(x) for x in selected if _norm(x)]
    if not opts:
        return True, 0

    my_h = _as_float(viewer.get("height"))
    cand_h = _as_float(candidate.get("height"))
    cand_skin = _norm(candidate.get("skin"))
    cand_body = _norm(candidate.get("body"))

    hits = 0
    for opt in opts:
        if opt == "taller than me":
            if my_h is not None and cand_h is not None and cand_h > my_h:
                hits += 1
        elif opt == "shorter than me":
            if my_h is not None and cand_h is not None and cand_h < my_h:
                hits += 1
        elif opt in ("dark", "light", "intermediate", "white"):
            if cand_skin == opt:
                hits += 1
        elif opt in ("fat", "skinny"):
            if cand_body == opt:
                hits += 1
    return (hits > 0), hits


def _match_work_money(selected: list[str], viewer: dict[str, Any], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Type 3: Work and money (pick many — OR within type)."""
    opts = [_norm(x) for x in selected if _norm(x)]
    if not opts:
        return True, 0

    my_sal = _as_int(viewer.get("salary"))
    cand_sal = _as_int(candidate.get("salary"))
    cand_status = _norm(candidate.get("work_status") or candidate.get("workStatus"))
    cand_work = _norm(candidate.get("work") or candidate.get("jobName"))

    hits = 0
    for opt in opts:
        if opt == "student":
            if cand_status == "student" or cand_work == "student":
                hits += 1
        elif opt == "no work":
            if cand_status == "no work" or cand_work == "no work":
                hits += 1
        elif opt == "has work":
            if cand_status == "has work" or (bool(cand_work) and cand_work not in ("student", "no work")):
                hits += 1
        elif opt == "above my salary":
            if my_sal is not None and cand_sal is not None and cand_sal > my_sal:
                hits += 1
        elif opt == "below my salary":
            if my_sal is not None and cand_sal is not None and cand_sal < my_sal:
                hits += 1
    return (hits > 0), hits


def _match_location(selected: list[str], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Type 4: Location (pick many — OR within type)."""
    opts = [_norm(x) for x in selected if _norm(x)]
    if not opts:
        return True, 0

    cand_loc = _norm(candidate.get("location") or candidate.get("city"))
    if not cand_loc:
        return False, 0

    is_ethiopian = cand_loc in _ETHIOPIAN_CITY_SET
    hits = 0
    for opt in opts:
        if opt == "all ethiopia":
            if is_ethiopian:
                hits += 1
        elif opt == "not ethiopia":
            if not is_ethiopian:
                hits += 1
        elif cand_loc == opt:
            hits += 1
    return (hits > 0), hits


def _match_goal(selected: list[str], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Type 5: Relationship goal (pick many — OR within type)."""
    opts = [_norm(x) for x in selected if _norm(x)]
    if not opts:
        return True, 0

    cand_goal = _norm(candidate.get("goal") or candidate.get("relationshipGoal"))
    if not cand_goal:
        return False, 0

    if "available for all" in opts or cand_goal == "available for all":
        return True, 1

    # Preference goals are Marriage / Dating / Friendship; profiles use the older goal names.
    hits = sum(1 for opt in opts if cand_goal == opt or cand_goal in _GOAL_ALIASES.get(opt, ()))
    return (hits > 0), hits


_GOAL_ALIASES: dict[str, tuple[str, ...]] = {
    "marriage": ("marriage", "long term"),
    "dating": ("dating", "partner", "long term"),
    "friendship": ("friendship", "friends"),
}


def _match_education(selected: list[str], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Education (pick many). Members who haven't set theirs yet aren't filtered out."""
    opts = [_norm(x) for x in selected if _norm(x)]
    if not opts:
        return True, 0
    cand_edu = _norm(candidate.get("education"))
    if not cand_edu:
        return True, 0
    matched = cand_edu in opts
    return matched, (1 if matched else 0)


def _match_religion(selected: list[str], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Type 6: Religion (pick many — OR within type)."""
    opts = [_norm(x) for x in selected if _norm(x)]
    if not opts:
        return True, 0

    cand_rel = _norm(candidate.get("religion"))
    if not cand_rel:
        return False, 0
    matched = cand_rel in opts
    return matched, (1 if matched else 0)


def _match_sensitive(
    *,
    enabled: bool,
    selected: list[str],
    candidate: dict[str, Any],
) -> tuple[bool, int]:
    """Type 7: Background status (Virgin, Not virgin, Divorced, Have baby), evaluated privately."""
    if not enabled:
        return True, 0
    opts = [_norm(x) for x in selected if _norm(x)]
    if not opts:
        return True, 0
    cand_sens = _norm(
        candidate.get("sensitive_status")
        or candidate.get("sensitiveStatus")
        or candidate.get("sensitive")
    )
    if not cand_sens:
        return False, 0
    matched = cand_sens in opts
    return matched, (1 if matched else 0)


def find_top_matches(
    viewer_profile: dict[str, Any],
    viewer_prefs: dict[str, Any],
    candidates: list[dict[str, Any]],
    *,
    viewer_is_verified: bool,
    limit: int = TOP_LIMIT,
) -> list[dict[str, Any]]:
    """Return up to Top 5 sanitized profiles matching preferences.

    - 18+ only (hard rule)
    - Opposite gender if viewer has Male/Female set
    - Within a type: OR
    - Between types: AND (empty types ignored)
    - Private sensitive filter applied only when enabled, never exposed
    """
    viewer_id = str(
        viewer_profile.get("user_id")
        or viewer_profile.get("userId")
        or viewer_profile.get("telegram_id")
        or ""
    )
    viewer_gender = _norm(viewer_profile.get("gender"))
    target_gender = "female" if viewer_gender == "male" else "male" if viewer_gender == "female" else ""

    age_pref = str(viewer_prefs.get("age_pref") or viewer_prefs.get("agePref") or "Any")
    physical_pref = list(viewer_prefs.get("physical") or [])
    work_money_pref = list(viewer_prefs.get("work_money") or viewer_prefs.get("workMoney") or [])
    location_pref = list(viewer_prefs.get("locations") or [])
    goal_pref = list(viewer_prefs.get("goals") or [])
    religion_pref = list(viewer_prefs.get("religions") or [])
    education_pref = list(viewer_prefs.get("educations") or [])
    sensitive_pref = list(viewer_prefs.get("sensitive") or [])
    if "sensitive_enabled" in viewer_prefs:
        sensitive_enabled = bool(viewer_prefs.get("sensitive_enabled"))
    elif "sensitiveEnabled" in viewer_prefs:
        sensitive_enabled = bool(viewer_prefs.get("sensitiveEnabled"))
    else:
        sensitive_enabled = bool(sensitive_pref)

    scored: list[tuple[int, dict[str, Any]]] = []
    for cand in candidates:
        cand_id = str(cand.get("user_id") or cand.get("userId") or cand.get("telegram_id") or "")
        if viewer_id and cand_id == viewer_id:
            continue

        # Hard 18+ check
        cand_age = _as_int(cand.get("age"))
        if cand_age is None or cand_age < MIN_AGE:
            continue

        # Gender pairing when known
        if target_gender and _norm(cand.get("gender")) not in ("", target_gender):
            continue

        checks = [
            _match_age(age_pref, viewer_profile, cand),
            _match_physical(physical_pref, viewer_profile, cand),
            _match_work_money(work_money_pref, viewer_profile, cand),
            _match_location(location_pref, cand),
            _match_goal(goal_pref, cand),
            _match_religion(religion_pref, cand),
            _match_education(education_pref, cand),
            _match_sensitive(enabled=sensitive_enabled, selected=sensitive_pref, candidate=cand),
        ]
        if not all(ok for ok, _ in checks):
            continue

        score = sum(pts for _, pts in checks)
        if cand.get("is_verified") or cand.get("isVerified"):
            score += 5
        if cand.get("bio"):
            score += 1

        scored.append(
            (
                score,
                sanitize_profile_for_viewer(cand, viewer_is_verified=viewer_is_verified),
            )
        )

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored[:limit]]
