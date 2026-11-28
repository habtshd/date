"""HTML formatters and validation helpers for Telegram messages."""

from __future__ import annotations

from datetime import date, datetime
from html import escape
from typing import Any

from .constants import GENDERS, POST_CATEGORY_ICONS, RELATIONSHIP_GOALS


def calculate_age(dob_str: str) -> int | None:
    """Parse YYYY-MM-DD and return age in years, or None if invalid."""
    try:
        dob = datetime.strptime(dob_str.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None
    today = date.today()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if dob > today or dob.year < 1900:
        return None
    return age


def normalize_ethiopian_phone(raw: str, default_country_code: str = "+251") -> str | None:
    """Normalize local/international Ethiopian phone numbers to +251..."""
    cleaned = "".join(ch for ch in raw.strip() if ch.isdigit() or ch == "+")
    if not cleaned:
        return None
    if cleaned.startswith("0") and len(cleaned) == 10:
        cleaned = f"{default_country_code}{cleaned[1:]}"
    elif not cleaned.startswith("+"):
        if cleaned.startswith("251") and len(cleaned) >= 12:
            cleaned = f"+{cleaned}"
        elif len(cleaned) == 9 and cleaned[0] in ("9", "7"):
            cleaned = f"{default_country_code}{cleaned}"
        else:
            cleaned = f"+{cleaned}"
    digits = cleaned.lstrip("+")
    if not digits.isdigit() or len(digits) < 9 or len(digits) > 15:
        return None
    return cleaned


def extract_photo_url(profile: dict[str, Any]) -> str | None:
    """Extract primary photo URL from a profile or match payload."""
    photos = profile.get("photos")
    if isinstance(photos, list) and photos:
        for ph in photos:
            if isinstance(ph, dict) and ph.get("isPrimary") and ph.get("url"):
                return str(ph["url"])
        first = photos[0]
        if isinstance(first, dict) and first.get("url"):
            return str(first["url"])
        if isinstance(first, str):
            return first
    for key in ("photoUrl", "primaryPhotoUrl", "otherUserPhoto", "matchedUserPhoto"):
        if profile.get(key):
            return str(profile[key])
    return None


def format_discovery_card(
    profile: dict[str, Any],
    index: int,
    total: int,
    is_preview: bool = False,
) -> str:
    """Format a discovery profile card in Telegram HTML."""
    name = escape(str(profile.get("firstName") or "Member"))
    age = profile.get("age")
    age_text = f", {age}" if age else ""
    city = escape(str(profile.get("city") or "Ethiopia"))
    verified = bool(profile.get("isVerified") or profile.get("faydaVerified"))
    badge = " ✅ <i>Fayda Verified</i>" if verified else ""
    goal_raw = str(profile.get("relationshipGoal") or "")
    goal = RELATIONSHIP_GOALS.get(goal_raw.upper(), goal_raw.replace("_", " ").title())
    bio = escape(str(profile.get("bio") or ""))

    raw_interests = profile.get("interests") or []
    interests_list: list[str] = []
    for item in raw_interests[:6]:
        if isinstance(item, dict):
            interests_list.append(escape(str(item.get("name") or item.get("id") or "")))
        else:
            interests_list.append(escape(str(item)))

    lines = [
        f"<b>{name}{age_text}</b>{badge}",
        f"📍 {city}",
    ]
    if goal:
        lines.append(f"🎯 {escape(goal)}")
    if bio:
        lines.append(f"\n{bio}")
    if interests_list:
        lines.append(f"\n✨ <i>{', '.join(interests_list)}</i>")
    if is_preview:
        lines.append(
            "\n🔒 <b>Preview Mode</b> — Complete Fayda verification (/verify) to like & match."
        )
    lines.append(f"\n<code>Profile {index + 1} of {total}</code>")
    return "\n".join(lines)


def format_my_profile(profile: dict[str, Any], user: dict[str, Any], prefs: dict[str, Any]) -> str:
    """Format the user's own profile summary."""
    name = escape(str(profile.get("firstName") or "Member"))
    age = profile.get("age") or calculate_age(str(profile.get("dateOfBirth") or "")) or ""
    gender_raw = str(profile.get("gender") or "")
    gender = GENDERS.get(gender_raw.upper(), gender_raw.title())
    city = escape(str(profile.get("city") or "Addis Ababa"))
    goal_raw = str(profile.get("relationshipGoal") or "MARRIAGE")
    goal = RELATIONSHIP_GOALS.get(goal_raw.upper(), goal_raw.title())
    bio = escape(str(profile.get("bio") or "No bio set yet."))
    is_verified = (
        str(user.get("verificationStatus") or "").upper() == "VERIFIED"
        or bool(user.get("isVerified"))
        or bool(profile.get("isVerified"))
    )
    badge = "✅ Fayda ID Verified 🇪🇹" if is_verified else "⏳ Unverified (Run /verify)"

    interests_raw = profile.get("interests") or []
    interests_str = ", ".join(
        escape(str(i.get("name") if isinstance(i, dict) else i)) for i in interests_raw
    ) or "None selected"

    min_age = prefs.get("minAge", 18)
    max_age = prefs.get("maxAge", 35)
    pref_city = escape(str(prefs.get("preferredCity") or city))
    pref_gender_raw = str(prefs.get("preferredGender") or "ANY").upper()
    pref_gender = {"FEMALE": "Women", "MALE": "Men"}.get(pref_gender_raw, "Everyone")

    return (
        f"👤 <b>{name}{f', {age}' if age else ''}</b>\n"
        f"🛡 <b>Status:</b> {badge}\n"
        f"📍 <b>City:</b> {city} • {escape(gender)}\n"
        f"🎯 <b>Goal:</b> {escape(goal)}\n\n"
        f"📝 <b>Bio:</b>\n{bio}\n\n"
        f"✨ <b>Interests:</b> {interests_str}\n\n"
        f"🔎 <b>Looking For:</b> {pref_gender}, ages {min_age}–{max_age} in {pref_city}"
    )


def format_match_list(matches: list[dict[str, Any]]) -> str:
    """Format mutual matches summary."""
    if not matches:
        return (
            "💖 <b>No Matches Yet</b>\n\n"
            "Keep exploring /discover! When someone you liked likes you back, "
            "your mutual match will appear here."
        )
    lines = ["💖 <b>Your Mutual Matches</b>\n"]
    for idx, m in enumerate(matches, start=1):
        name = escape(str(m.get("matchedUserName") or m.get("firstName") or "Match"))
        age = m.get("matchedUserAge") or m.get("age") or ""
        city = escape(str(m.get("city") or "Addis Ababa"))
        convo = m.get("conversation") if isinstance(m.get("conversation"), dict) else {}
        unlocked = bool(
            m.get("isConversationUnlocked")
            or m.get("isConversationActive")
            or convo.get("isUnlocked")
            or str(convo.get("status") or "").upper() == "ACTIVE"
        )
        lock_label = "💬 Unlocked" if unlocked else "🔒 Locked (150 ETB)"
        lines.append(f"{idx}. <b>{name}{f', {age}' if age else ''}</b> ({city}) — {lock_label}")
    lines.append("\nSelect a match below to open chat or unlock:")
    return "\n".join(lines)


def format_chat_history(
    conversation: dict[str, Any],
    messages: list[dict[str, Any]],
    current_user_id: str,
) -> str:
    """Format a private chat transcript."""
    other_name = escape(str(conversation.get("otherUserName") or "Match"))
    lines = [
        f"💬 <b>Chat with {other_name}</b>",
        "<i>Type any message below to send it directly. Use /cancel or Exit to leave chat mode.</i>\n",
    ]
    if not messages:
        lines.append("<i>No messages yet. Say Selam! ☕</i>")
        return "\n".join(lines)

    # Backend returns newest-first; display chronological (oldest -> newest)
    ordered = sorted(messages, key=lambda m: str(m.get("createdAt") or ""))[-15:]
    for msg in ordered:
        sender = str(msg.get("senderId") or "")
        body = escape(str(msg.get("content") or msg.get("text") or ""))
        if not body:
            continue
        is_me = sender in (current_user_id, "me") and current_user_id != ""
        prefix = "<b>You</b>" if is_me else f"<b>{other_name}</b>"
        lines.append(f"{prefix}: {body}")
    return "\n".join(lines)


def format_post_card(post: dict[str, Any], index: int, total: int) -> str:
    """Format a community post / date idea card."""
    author = escape(str(post.get("authorName") or "Member"))
    age = post.get("authorAge")
    city = escape(str(post.get("authorCity") or "Addis Ababa"))
    category = str(post.get("category") or "Date Idea")
    icon = POST_CATEGORY_ICONS.get(category, "💡")
    content = escape(str(post.get("content") or ""))
    likes = int(post.get("likesCount") or 0)
    liked_icon = "❤️" if post.get("isLiked") else "🤍"

    header = f"{icon} <b>{escape(category)}</b>"
    meta = f"👤 <b>{author}{f', {age}' if age else ''}</b> • 📍 {city}"
    footer = f"{liked_icon} {likes} likes   •   <code>Post {index + 1}/{total}</code>"
    return f"{header}\n{meta}\n\n{content}\n\n{footer}"


def format_notifications(items: list[dict[str, Any]]) -> str:
    """Format notification center list."""
    if not items:
        return "🔔 <b>Notifications</b>\n\nYou're all caught up — no notifications yet."
    icon_map = {
        "VERIFICATION_COMPLETE": "🛡",
        "NEW_MATCH": "💖",
        "NEW_MESSAGE": "💬",
        "PAYMENT_SUCCESS": "💳",
        "REPORT_UPDATE": "📋",
    }
    lines = ["🔔 <b>Notifications</b>\n"]
    for item in items[:15]:
        n_type = str(item.get("type") or "")
        icon = icon_map.get(n_type, "🔔")
        unread = "🔵 " if not item.get("readAt") else ""
        title = escape(str(item.get("title") or "Update"))
        body = escape(str(item.get("body") or ""))
        lines.append(f"{unread}{icon} <b>{title}</b>\n{body}\n")
    return "\n".join(lines)
