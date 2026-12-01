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

from typing import Any

from .constants import ETHIOPIAN_CITIES, MIN_AGE, TOP_LIMIT

_ETHIOPIAN_CITY_SET = {c.lower() for c in ETHIOPIAN_CITIES} | {"all ethiopia"}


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


def sanitize_profile_for_viewer(
    candidate: dict[str, Any],
    *,
    viewer_is_verified: bool,
) -> dict[str, Any]:
    """Strip private sensitive fields and lock photos when viewer is unverified."""
    public = {
        "user_id": candidate.get("user_id") or "",
        "telegram_id": candidate.get("telegram_id"),
        "name": candidate.get("name") or "Member",
        "age": _as_int(candidate.get("age")),
        "gender": candidate.get("gender") or "",
        "religion": candidate.get("religion") or "",
        "work_status": candidate.get("work_status") or "",
        "work": candidate.get("work") or "",
        "salary": _as_int(candidate.get("salary")),
        "location": candidate.get("location") or "",
        "skin": candidate.get("skin") or "",
        "height": _as_float(candidate.get("height")),
        "body": candidate.get("body") or "",
        "goal": candidate.get("goal") or "",
        "bio": candidate.get("bio") or "",
        "is_verified": bool(candidate.get("is_verified")),
        "photos_locked": not viewer_is_verified,
        "photo_file_id": candidate.get("photo_file_id") if viewer_is_verified else "",
        "photo_url": candidate.get("photo_url") if viewer_is_verified else "",
    }
    # Explicitly guarantee private sensitive fields are never present
    public.pop("sensitive_status", None)
    public.pop("virgin", None)
    public.pop("sensitive", None)
    return public


def _match_age(pref_age: str, viewer: dict[str, Any], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Type 1: Age (pick one: Above my age, Under my age, Any). Always 18+."""
    cand_age = _as_int(candidate.get("age"))
    if cand_age is None or cand_age < MIN_AGE:
        return False, 0

    choice = _norm(pref_age)
    if not choice or choice == "any":
        return True, 0

    viewer_age = _as_int(viewer.get("age"))
    if viewer_age is None:
        return True, 0

    if choice == "above my age":
        return (cand_age > viewer_age), (1 if cand_age > viewer_age else 0)
    if choice == "under my age":
        return (MIN_AGE <= cand_age < viewer_age), (1 if MIN_AGE <= cand_age < viewer_age else 0)
    return True, 0


def _match_physical(options: list[str], viewer: dict[str, Any], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Type 2: Physical (pick many — OR within type)."""
    if not options:
        return True, 0

    viewer_h = _as_float(viewer.get("height"))
    cand_h = _as_float(candidate.get("height"))
    cand_skin = _norm(candidate.get("skin"))
    cand_body = _norm(candidate.get("body"))

    hits = 0
    for opt in options:
        o = _norm(opt)
        if o == "taller than me" and viewer_h is not None and cand_h is not None and cand_h > viewer_h:
            hits += 1
        elif o == "shorter than me" and viewer_h is not None and cand_h is not None and cand_h < viewer_h:
            hits += 1
        elif o in ("dark", "light", "intermediate", "white") and cand_skin == o:
            hits += 1
        elif o in ("fat", "skinny") and cand_body == o:
            hits += 1
    return (hits > 0), hits


def _match_work_and_money(options: list[str], viewer: dict[str, Any], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Type 3: Work and money (pick many — OR within type)."""
    if not options:
        return True, 0

    cand_work_status = _norm(candidate.get("work_status"))
    cand_work = _norm(candidate.get("work"))
    viewer_sal = _as_int(viewer.get("salary"))
    cand_sal = _as_int(candidate.get("salary"))

    is_student = cand_work_status == "student" or cand_work == "student"
    is_no_work = cand_work_status == "no work" or cand_work == "no work"
    has_work = (
        cand_work_status == "has work"
        or (bool(cand_work) and not is_student and not is_no_work)
    )

    hits = 0
    for opt in options:
        o = _norm(opt)
        if o == "has work" and has_work:
            hits += 1
        elif o == "no work" and is_no_work:
            hits += 1
        elif o == "student" and is_student:
            hits += 1
        elif o == "above my salary" and viewer_sal is not None and cand_sal is not None and cand_sal > viewer_sal:
            hits += 1
        elif o == "below my salary" and viewer_sal is not None and cand_sal is not None and cand_sal < viewer_sal:
            hits += 1
    return (hits > 0), hits


def _match_location(options: list[str], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Type 4: Location (pick many — OR within type)."""
    if not options:
        return True, 0

    cand_loc = _norm(candidate.get("location"))
    if not cand_loc:
        return False, 0

    hits = 0
    for opt in options:
        o = _norm(opt)
        if o == "all ethiopia":
            if cand_loc in _ETHIOPIAN_CITY_SET:
                hits += 1
        elif o == "not ethiopia":
            if cand_loc in ("not ethiopia", "abroad"):
                hits += 1
        elif cand_loc == o or cand_loc == "all ethiopia":
            hits += 1
    return (hits > 0), hits


def _match_goal(options: list[str], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Type 5: Relationship goal (pick many — OR within type)."""
    if not options:
        return True, 0

    cand_goal = _norm(candidate.get("goal"))
    if not cand_goal:
        return False, 0

    hits = 0
    for opt in options:
        o = _norm(opt)
        if o in ("available for all", "all") or cand_goal in ("available for all", "all"):
            hits += 1
        elif cand_goal == o:
            hits += 1
    return (hits > 0), hits


def _match_religion(options: list[str], candidate: dict[str, Any]) -> tuple[bool, int]:
    """Type 6: Religion (pick many — OR within type)."""
    if not options:
        return True, 0

    cand_rel = _norm(candidate.get("religion"))
    if not cand_rel:
        return False, 0

    hits = sum(1 for opt in options if _norm(opt) == cand_rel)
    return (hits > 0), hits


def _match_sensitive(
    enabled: bool, options: list[str], candidate: dict[str, Any]
) -> tuple[bool, int]:
    """Type 7: Sensitive (optional, off by default — private, OR within type)."""
    if not enabled or not options:
        return True, 0

    cand_sens = _norm(candidate.get("sensitive_status"))
    if not cand_sens:
        return False, 0

    hits = sum(1 for opt in options if _norm(opt) == cand_sens)
    return (hits > 0), hits


def candidate_matches_preferences(
    viewer_profile: dict[str, Any],
    preferences: dict[str, Any],
    candidate: dict[str, Any],
) -> tuple[bool, int]:
    """Evaluate candidate against preferences: OR within type, AND between types, empty ignored."""
    # Hard 18+ rule
    cand_age = _as_int(candidate.get("age"))
    if cand_age is None or cand_age < MIN_AGE:
        return False, 0

    # Opposite gender filtering when both specify Male/Female
    v_gender = _norm(viewer_profile.get("gender"))
    c_gender = _norm(candidate.get("gender"))
    if v_gender in ("male", "female") and c_gender in ("male", "female") and v_gender == c_gender:
        return False, 0

    checks = [
        _match_age(str(preferences.get("age") or ""), viewer_profile, candidate),
        _match_physical(list(preferences.get("physical") or []), viewer_profile, candidate),
        _match_work_and_money(list(preferences.get("work_and_money") or []), viewer_profile, candidate),
        _match_location(list(preferences.get("location") or []), candidate),
        _match_goal(list(preferences.get("relationship_goal") or []), candidate),
        _match_religion(list(preferences.get("religion") or []), candidate),
        _match_sensitive(
            bool(preferences.get("sensitive_enabled", False)),
            list(preferences.get("sensitive") or []),
            candidate,
        ),
    ]

    total_score = 0
    for ok, hits in checks:
        if not ok:
            return False, 0
        total_score += hits

    if candidate.get("is_verified"):
        total_score += 1

    return True, total_score


def find_top_matches(
    viewer_user_id: str,
    viewer_profile: dict[str, Any],
    preferences: dict[str, Any],
    candidates: list[dict[str, Any]],
    *,
    viewer_is_verified: bool,
    limit: int = TOP_LIMIT,
) -> list[dict[str, Any]]:
    """Return top N sanitized matches ordered by match score."""
    scored: list[tuple[int, dict[str, Any]]] = []
    for cand in candidates:
        cid = str(cand.get("user_id") or "")
        if viewer_user_id and cid == viewer_user_id:
            continue
        ok, score = candidate_matches_preferences(viewer_profile, preferences, cand)
        if ok:
            scored.append((score, cand))

    scored.sort(key=lambda item: (item[0], bool(item[1].get("is_verified"))), reverse=True)
    return [
        sanitize_profile_for_viewer(cand, viewer_is_verified=viewer_is_verified)
        for _, cand in scored[:limit]
    ]


def get_explore_profiles(
    viewer_user_id: str,
    candidates: list[dict[str, Any]],
    *,
    viewer_is_verified: bool,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Return sanitized 18+ explore profiles with photos locked/unlocked by verification."""
    eligible: list[dict[str, Any]] = []
    for cand in candidates:
        cid = str(cand.get("user_id") or "")
        if viewer_user_id and cid == viewer_user_id:
            continue
        cand_age = _as_int(cand.get("age"))
        if cand_age is None or cand_age < MIN_AGE:
            continue
        eligible.append(cand)

    eligible.sort(key=lambda c: bool(c.get("is_verified")), reverse=True)
    if limit is not None:
        eligible = eligible[:limit]
    return [
        sanitize_profile_for_viewer(cand, viewer_is_verified=viewer_is_verified)
        for cand in eligible
    ]
