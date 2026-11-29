"""Rich HTML formatters with Telegram custom emojis, clean bullet layouts, and photo extractors."""

from __future__ import annotations

from datetime import date, datetime
from html import escape
from typing import Any

from .constants import CUSTOM_EMOJI_IDS, GENDERS, POST_CATEGORY_ICONS, RELATIONSHIP_GOALS


def pe(emoji: str) -> str:
    """Wrap a standard emoji in Telegram's <tg-emoji> tag when a custom ID exists."""
    cid = CUSTOM_EMOJI_IDS.get(emoji)
    if cid:
        return f'<tg-emoji emoji-id="{cid}">{emoji}</tg-emoji>'
    return emoji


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


def extract_photo_urls(profile: dict[str, Any]) -> list[str]:
    """Extract all valid photo URLs from a profile or match payload."""
    urls: list[str] = []
    photos = profile.get("photos")
    if isinstance(photos, list):
        ordered = sorted(
            [p for p in photos if isinstance(p, dict) and p.get("url")],
            key=lambda p: (0 if p.get("isPrimary") else 1, int(p.get("order") or 0)),
        )
        for ph in ordered:
            u = str(ph["url"])
            if u not in urls:
                urls.append(u)
        for ph in photos:
            if isinstance(ph, str) and ph not in urls:
                urls.append(ph)
    for key in ("photoUrl", "primaryPhotoUrl", "otherUserPhoto", "matchedUserPhoto"):
        val = profile.get(key)
        if val and str(val) not in urls:
            urls.append(str(val))
    return urls


def extract_photo_url(profile: dict[str, Any], photo_index: int = 0) -> str | None:
    """Extract a specific photo URL by index (defaulting to primary)."""
    urls = extract_photo_urls(profile)
    if not urls:
        return None
    return urls[photo_index % len(urls)]


def format_portal_selector(show_admin: bool = False) -> str:
    """Format the portal entry screen (Men, Women, and Admin only for authorized IDs)."""
    lines = [
        f"{pe('👑')} <b>Sovereign Date — Choose Your Portal</b>",
        f"<i>Ethiopia's Fayda-Verified Dating Platform {pe('🇪🇹')}</i>\n",
        f"• {pe('👤')} <b>Men's Portal:—</b> Men looking for verified Women",
        f"• {pe('💖')} <b>Women's Portal:—</b> Women looking for verified Men",
    ]
    if show_admin:
        lines.append(
            f"• {pe('🛡')} <b>Admin Portal:—</b> Verification queue, reports, users &amp; payments"
        )
    lines.append(f"\n{pe('✨')} <i>Select your portal below:-</i>")
    return "\n".join(lines)


def format_hub_message(
    phone: str = "",
    is_verified: bool = False,
    is_authenticated: bool = False,
    portal: str = "",
) -> str:
    """Format the main premium control desk hub tailored to Men, Women, or Guest state."""
    if portal == "MEN":
        portal_title = "Men's Portal — Looking for Women"
        portal_icon = pe("👑")
        explore_desc = "Browse &amp; swipe verified women in Ethiopia."
    elif portal == "WOMEN":
        portal_title = "Women's Portal — Looking for Men"
        portal_icon = pe("💎")
        explore_desc = "Browse &amp; swipe verified men in Ethiopia."
    else:
        portal_title = "Member Desk — Ethiopia"
        portal_icon = pe("👑")
        explore_desc = "Swipe verified profiles in photo mode."

    if is_verified:
        status_line = f"{pe('✅')} Fayda Verified {pe('🇪🇹')} (<code>{escape(phone or 'Active')}</code>)"
        cta = "Your account is Fayda-verified — view clear photos, match, and chat."
    elif is_authenticated:
        status_line = f"{pe('🪪')} Phone Linked (<code>{escape(phone)}</code>) • <b>Fayda Pending</b>"
        cta = "Explore preview profiles &amp; posts, or verify with Fayda ID to unlock clear photos &amp; chat."
    else:
        status_line = f"{pe('🌟')} <b>Guest Explorer</b>"
        cta = "Explore features, preview profiles &amp; read posts — verify with Fayda anytime to chat!"

    return (
        f"{portal_icon} <b>Sovereign Date — {portal_title}</b>\n\n"
        f"• <b>Status:—</b> {status_line}\n"
        f"• <b>Discovery:—</b> {explore_desc}\n"
        f"• <b>Community Posts:—</b> Read Ethiopian date ideas &amp; stories.\n"
        f"• <b>Fayda Protection:—</b> Only Fayda-verified members can unblur photos, match &amp; chat.\n\n"
        f"<blockquote>{cta}</blockquote>\n"
        f"{pe('✨')} <i>Choose an action below:-</i>"
    )


def format_admin_metrics(metrics: dict[str, Any]) -> str:
    """Format Admin Command Desk metrics overview."""
    return (
        f"{pe('🛡')} <b>Admin Command Desk — Platform Overview</b>\n\n"
        f"• {pe('👥')} <b>Registered Users:—</b> <code>{metrics.get('totalUsers', 0)}</code> "
        f"(Verified: <code>{metrics.get('verifiedUsers', 0)}</code> | Pending: <code>{metrics.get('pendingVerification', 0)}</code>)\n"
        f"• {pe('🔍')} <b>Discovery Pool:—</b> <code>{metrics.get('discoveryProfiles', 0)}</code> profiles\n"
        f"• {pe('💬')} <b>Conversations:—</b> Unlocked: <code>{metrics.get('activeConversations', 0)}</code> | "
        f"Locked: <code>{metrics.get('lockedConversations', 0)}</code>\n"
        f"• {pe('💰')} <b>Payments:—</b> <code>{metrics.get('totalPayments', 0)}</code> txns "
        f"(<code>{float(metrics.get('totalRevenueEtb', 0)):.0f} ETB</code>)\n"
        f"• {pe('💡')} <b>Community Posts:—</b> <code>{metrics.get('totalPosts', 0)}</code>\n"
        f"• <b>Pending Safety Reports:—</b> <code>{metrics.get('pendingReports', 0)}</code>\n\n"
        f"{pe('✨')} <i>Select an admin module below:-</i>"
    )


def format_discovery_card(
    profile: dict[str, Any],
    index: int,
    total: int,
    is_preview: bool = False,
    photo_index: int = 0,
    photo_total: int = 1,
) -> str:
    """Format a rich discovery profile card for swipe mode."""
    name = escape(str(profile.get("firstName") or "Member"))
    age = profile.get("age")
    age_text = f", {age}" if age else ""
    city = escape(str(profile.get("city") or "Ethiopia"))
    verified = bool(profile.get("isVerified") or profile.get("faydaVerified"))
    badge = f" {pe('✅')}" if verified else ""
    goal_raw = str(profile.get("relationshipGoal") or "")
    goal = RELATIONSHIP_GOALS.get(goal_raw.upper(), goal_raw.replace("_", " ").title())
    bio = escape(str(profile.get("bio") or ""))

    raw_interests = profile.get("interests") or []
    interests_list: list[str] = []
    for item in raw_interests[:5]:
        if isinstance(item, dict):
            interests_list.append(escape(str(item.get("name") or item.get("id") or "")))
        else:
            interests_list.append(escape(str(item)))

    photo_counter = f"  •  📸 {photo_index + 1}/{photo_total}" if photo_total > 1 else ""
    lines = [
        f"{pe('👑')} <b>{name}{age_text}</b>{badge}  •  📍 {city}",
    ]
    if goal:
        lines.append(f"{pe('🎯')} <b>Goal:</b> {escape(goal)}")
    if bio:
        lines.append(f"\n<blockquote>{bio}</blockquote>")
    if interests_list:
        lines.append(f"{pe('✨')} <i>{' · '.join(interests_list)}</i>")
    if is_preview:
        lines.append(
            f"\n{pe('🪪')} <b>Preview Mode</b> — Verify with Fayda to unblur &amp; match."
        )
    lines.append(f"\n<code>Swipe {index + 1} of {total}{photo_counter}</code>")
    return "\n".join(lines)


def format_my_profile(profile: dict[str, Any], user: dict[str, Any], prefs: dict[str, Any]) -> str:
    """Format the user's own profile with rich Telegram HTML formatting."""
    full_name = escape(str(profile.get("fullName") or profile.get("firstName") or "Member"))
    dob_str = str(profile.get("dateOfBirth") or "")
    age = calculate_age(dob_str) if dob_str else None
    if age is None:
        age = profile.get("age")
    gender_raw = str(profile.get("gender") or "").upper()
    gender = {"MALE": "Man", "FEMALE": "Woman"}.get(
        gender_raw, GENDERS.get(gender_raw, gender_raw.title() or "Not set")
    )
    address = escape(str(profile.get("address") or profile.get("city") or "Addis Ababa"))
    goal_raw = str(profile.get("relationshipGoal") or "MARRIAGE")
    goal = RELATIONSHIP_GOALS.get(goal_raw.upper(), goal_raw.title())
    bio = escape(str(profile.get("bio") or ""))
    is_verified = (
        str(user.get("verificationStatus") or "").upper() == "VERIFIED"
        or bool(user.get("isVerified"))
        or bool(profile.get("isVerified"))
    )
    badge = f"{pe('✅')} Fayda Verified (Locked 🔒) {pe('🇪🇹')}" if is_verified else f"{pe('🪪')} Unverified"

    interests_raw = profile.get("interests") or []
    interests_str = ", ".join(
        escape(str(i.get("name") if isinstance(i, dict) else i)) for i in interests_raw
    )

    min_age = prefs.get("minAge", 18)
    max_age = prefs.get("maxAge", 35)
    pref_city = escape(str(prefs.get("preferredCity") or profile.get("city") or address))
    pref_gender_raw = str(prefs.get("preferredGender") or "").upper()
    if is_verified and gender_raw in ("MALE", "FEMALE"):
        pref_gender_raw = "FEMALE" if gender_raw == "MALE" else "MALE"
    pref_gender = {"FEMALE": "Women", "MALE": "Men"}.get(pref_gender_raw or "ANY", "Everyone")

    lines = [
        f"{pe('👤')} <b>{full_name}</b>",
        "",
        f"• <b>Full Name:—</b> {full_name}",
        f"• <b>Age:—</b> {age if age is not None else '—'}",
        f"• <b>Gender:—</b> {escape(gender)}",
        f"• <b>Address:—</b> 📍 {address}",
        f"• <b>Status:—</b> {badge}",
    ]
    if bio:
        lines.append(f"\n<blockquote>{bio}</blockquote>")
    lines.append(f"\n• <b>Goal:—</b> {pe('🎯')} {escape(goal)}")
    if interests_str:
        lines.append(f"{pe('✨')} <b>Interests:</b> <i>{interests_str}</i>")
    lines.append(
        f"{pe('🔍')} <b>Looking For:</b> {pref_gender}, ages <code>{min_age}–{max_age}</code> in <b>{pref_city}</b>"
    )
    return "\n".join(lines)


def format_match_list(matches: list[dict[str, Any]]) -> str:
    """Format mutual matches summary."""
    if not matches:
        return (
            f"{pe('💖')} <b>No Matches Yet</b>\n\n"
            "<blockquote>Keep swiping in Discover! When someone you liked likes you back, "
            "your mutual match will appear here.</blockquote>"
        )
    lines = [f"{pe('💖')} <b>Your Mutual Matches</b>\n"]
    rows_text: list[str] = []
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
        lock_label = f"{pe('💬')} Unlocked" if unlocked else f"{pe('💰')} Locked (150 ETB)"
        rows_text.append(
            f"• <b>{idx}. {name}{f', {age}' if age else ''}</b> ({city}) — {lock_label}"
        )
    lines.extend(rows_text)
    lines.append(f"\n{pe('✨')} <i>Choose a match below:-</i>")
    return "\n".join(lines)


def format_chat_history(
    conversation: dict[str, Any],
    messages: list[dict[str, Any]],
    current_user_id: str,
) -> str:
    """Format a private chat transcript inside a rich blockquote."""
    other_name = escape(str(conversation.get("otherUserName") or "Match"))
    lines = [
        f"{pe('💬')} <b>Chat with {other_name}</b>",
        "<i>Type any message below to send it live.</i>\n",
    ]
    if not messages:
        lines.append("<blockquote><i>No messages yet. Say Selam! ☕</i></blockquote>")
        return "\n".join(lines)

    ordered = sorted(messages, key=lambda m: str(m.get("createdAt") or ""))[-15:]
    transcript: list[str] = []
    for msg in ordered:
        sender = str(msg.get("senderId") or "")
        body = escape(str(msg.get("content") or msg.get("text") or ""))
        if not body:
            continue
        is_me = sender in (current_user_id, "me") and current_user_id != ""
        prefix = "<b>You</b>" if is_me else f"<b>{other_name}</b>"
        transcript.append(f"{prefix}: {body}")
    lines.append("<blockquote>" + "\n".join(transcript) + "</blockquote>")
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
    liked_icon = pe("❤️") if post.get("isLiked") else "🤍"

    header = f"{pe(icon) if icon in CUSTOM_EMOJI_IDS else icon} <b>{escape(category)}</b>"
    meta = f"{pe('👤')} <b>{author}{f', {age}' if age else ''}</b>  •  📍 {city}"
    footer = f"{liked_icon} <b>{likes}</b> likes   •   <code>Post {index + 1}/{total}</code>"
    return f"{header}\n{meta}\n\n<blockquote>{content}</blockquote>\n{footer}"


def format_notifications(items: list[dict[str, Any]]) -> str:
    """Format notification center list."""
    if not items:
        return f"{pe('🔔')} <b>Notifications</b>\n\n<blockquote>You're all caught up — no alerts yet.</blockquote>"
    icon_map = {
        "VERIFICATION_COMPLETE": pe("🪪"),
        "NEW_MATCH": pe("💖"),
        "NEW_MESSAGE": pe("💬"),
        "PAYMENT_SUCCESS": pe("💰"),
        "REPORT_UPDATE": "📋",
    }
    lines = [f"{pe('🔔')} <b>Notification Center</b>\n"]
    blocks: list[str] = []
    for item in items[:15]:
        n_type = str(item.get("type") or "")
        icon = icon_map.get(n_type, pe("🔔"))
        unread = "🔵 " if not item.get("readAt") else ""
        title = escape(str(item.get("title") or "Update"))
        body = escape(str(item.get("body") or ""))
        blocks.append(f"{unread}{icon} <b>{title}</b>\n{body}")
    lines.append("<blockquote expandable>" + "\n\n".join(blocks) + "</blockquote>")
    return "\n".join(lines)
