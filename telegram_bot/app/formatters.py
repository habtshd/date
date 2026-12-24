"""Rich HTML formatters with Telegram custom emojis, clean bullet layouts, and photo extractors."""

from __future__ import annotations

from datetime import date, datetime
from html import escape
from typing import Any

from .constants import CUSTOM_EMOJI_IDS, GENDERS, POST_CATEGORY_ICONS, RELATIONSHIP_GOALS, tr_label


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
        f"{pe('👑')} <b>Agar — Choose Your Portal</b>",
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
        f"{portal_icon} <b>Agar — {portal_title}</b>\n\n"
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


def calculate_profile_completeness(
    profile: dict[str, Any] | None = None,
    user: dict[str, Any] | None = None,
    session: Any = None,
) -> dict[str, Any]:
    """Calculate profile completeness percentage (0-100%) and breakdown of missing items."""
    prof = profile or {}
    usr = user or {}

    # 1. Identity / Fayda Verification (40%)
    is_verified = (
        bool(session and getattr(session, "is_verified", False))
        or bool(usr.get("isVerified"))
        or str(usr.get("verificationStatus") or "").upper() == "VERIFIED"
        or bool(usr.get("faydaVerified"))
        or bool(prof.get("isVerified"))
        or bool(prof.get("faydaVerified"))
        or bool(prof.get("faydaLocked"))
    )

    # 2. Relationship Goal (15%)
    goal = str(prof.get("relationshipGoal") or "").strip()
    has_goal = bool(goal) and goal.upper() not in ("", "NONE")

    # 3. Personal Bio (15%)
    bio = str(prof.get("bio") or "").strip()
    has_bio = bool(bio) and bio not in ("-", "skip", "Skip", "None") and len(bio) >= 5

    # 4. Passions & Interests (15%)
    interests = prof.get("interests") or []
    has_interests = bool(interests) and len(interests) >= 1

    # 5. Dating Photo (15%)
    photos = prof.get("photos") or []
    has_photo = bool(
        photos
        or prof.get("primaryPhoto")
        or prof.get("primaryPhotoId")
        or prof.get("photoUrl")
        or prof.get("photo")
    )

    is_authed = bool(session and getattr(session, "is_authenticated", False))
    verify_cb = "verify:start" if is_authed else "verify:gate_start"

    items = [
        {
            "key": "identity",
            "name": "1. Verify Fayda ID",
            "weight": 40,
            "fulfilled": is_verified,
            "action_cb": verify_cb,
            "action_label": "1. Verify Fayda ID 🪪",
            "hint": "Name, age, gender, and city verified & locked by Fayda",
        },
        {
            "key": "goal",
            "name": "2. Profile Details",
            "weight": 15,
            "fulfilled": has_goal,
            "action_cb": "ob:edit_goal",
            "action_label": "2. Profile Details 📝",
            "hint": "Relationship intention (marriage, serious relationship, or dating)",
        },
        {
            "key": "bio",
            "name": "3. Personal Bio",
            "weight": 15,
            "fulfilled": has_bio,
            "action_cb": "ob:edit_bio",
            "action_label": "3. Write Bio ✏️",
            "hint": "Short introduction about who you are and what you enjoy",
        },
        {
            "key": "interests",
            "name": "4. Passions & Interests",
            "weight": 15,
            "fulfilled": has_interests,
            "action_cb": "ob:edit_interests",
            "action_label": "4. Choose Interests ✨",
            "hint": "At least 3 passions (music, hiking, coffee, etc.)",
        },
        {
            "key": "photo",
            "name": "5. Upload Image (Mandatory)",
            "weight": 15,
            "fulfilled": has_photo,
            "action_cb": "ob:edit_photo",
            "action_label": "5. Upload Image 📸",
            "hint": "Personal face image is mandatory and cannot be skipped",
        },
    ]

    total_score = sum(it["weight"] for it in items if it["fulfilled"])
    percentage = min(100, max(0, total_score))
    is_complete = percentage == 100

    completed_items = [it for it in items if it["fulfilled"]]
    missing_items = [it for it in items if not it["fulfilled"]]

    filled_blocks = min(10, max(0, int(round(percentage / 10))))
    empty_blocks = 10 - filled_blocks
    progress_bar = f"[{'█' * filled_blocks}{'░' * empty_blocks}] {percentage}%"

    return {
        "percentage": percentage,
        "is_complete": is_complete,
        "progress_bar": progress_bar,
        "items": items,
        "completed": completed_items,
        "missing": missing_items,
    }


_COMPLETENESS_AM: dict[str, dict[str, str]] = {
    "identity": {
        "name": "1. የፋይዳ መታወቂያ ያረጋግጡ",
        "action_label": "1. ፋይዳ ያረጋግጡ 🪪",
        "hint": "ስም፣ እድሜ፣ ጾታና ከተማ በፋይዳ ተረጋግጦ ይቆለፋል",
    },
    "goal": {
        "name": "2. የመገለጫ ዝርዝር",
        "action_label": "2. የመገለጫ ዝርዝር 📝",
        "hint": "የግንኙነት ዓላማ (ጋብቻ፣ ከባድ ግንኙነት ወይም ፍቅር)",
    },
    "bio": {
        "name": "3. የግል መግለጫ",
        "action_label": "3. መግለጫ ይጻፉ ✏️",
        "hint": "ስለራስዎና ስለሚወዱት አጭር መግለጫ",
    },
    "interests": {
        "name": "4. ፍላጎቶችና መዝናኛዎች",
        "action_label": "4. ፍላጎቶችን ይምረጡ ✨",
        "hint": "ቢያንስ 3 ፍላጎቶች (ሙዚቃ፣ ጉዞ፣ ቡና ወዘተ.)",
    },
    "photo": {
        "name": "5. ፎቶ ይጫኑ (ግዴታ)",
        "action_label": "5. ፎቶ ይጫኑ 📸",
        "hint": "የራስዎ የፊት ፎቶ ግዴታ ነው",
    },
}


def format_profile_incomplete_message(
    completeness: dict[str, Any],
    action_label: str = "explore girls",
    lang: str = "en",
) -> str:
    """Format rich notice when profile is not 100% fulfilled."""
    is_am = lang == "am"
    pct = completeness.get("percentage", 0)
    bar = completeness.get("progress_bar", "[░░░░░░░░░░] 0%")
    completed = completeness.get("completed", [])
    missing = completeness.get("missing", [])

    def _name(it: dict[str, Any]) -> str:
        return _COMPLETENESS_AM.get(str(it.get("key") or ""), {}).get("name", it["name"]) if is_am else it["name"]

    def _hint(it: dict[str, Any]) -> str:
        return _COMPLETENESS_AM.get(str(it.get("key") or ""), {}).get("hint", it["hint"]) if is_am else it["hint"]

    if is_am:
        lines = [
            f"{pe('🚫')} <b>100% የተሟላ መገለጫ ያስፈልጋል</b>\n",
            "<blockquote>ለመቀጠል መገለጫዎ <b>100%</b> መሟላት አለበት። "
            "ይህ መተማመንን፣ ጥራት ያለው ተዛማጅነትን እና እውነተኛነትን ያረጋግጣል።</blockquote>\n",
            f"📊 <b>የመገለጫዎ ሙላት: {pct}%</b>",
            f"<code>{bar}</code>\n",
        ]
        if completed:
            lines.append("<b>የተጠናቀቁ ደረጃዎች:</b>")
            for it in completed:
                lines.append(f"• {pe('✅')} <b>{_name(it)}</b> ({it['weight']}%)")
            lines.append("")
        if missing:
            lines.append("<b>100% ለመድረስ የሚቀሩት:</b>")
            for it in missing:
                lines.append(f"• ❌ <b>{_name(it)}</b> (+{it['weight']}%) — <i>{escape(_hint(it))}</i>")
            lines.append("")
        lines.append(f"{pe('💡')} <i>መገለጫዎን ለማጠናቀቅ ከታች ያሉትን ቁልፎች ይጫኑ!</i>")
        return "\n".join(lines)

    lines = [
        f"{pe('🚫')} <b>100% Profile Completion Required</b>\n",
        f"<blockquote>To <b>{escape(action_label)}</b>, your dating profile must be <b>100% fulfilled</b>. "
        f"This ensures mutual trust, high match quality, and real authenticity across our community.</blockquote>\n",
        f"📊 <b>Your Profile Completion: {pct}%</b>",
        f"<code>{bar}</code>\n",
    ]

    if completed:
        lines.append("<b>Completed Steps:</b>")
        for it in completed:
            lines.append(f"• {pe('✅')} <b>{_name(it)}</b> ({it['weight']}%)")
        lines.append("")

    if missing:
        lines.append("<b>Required to reach 100%:</b>")
        for it in missing:
            lines.append(f"• ❌ <b>{_name(it)}</b> (+{it['weight']}%) — <i>{escape(_hint(it))}</i>")
        lines.append("")

    lines.append(f"{pe('💡')} <i>Tap the buttons below to complete your profile and start exploring!</i>")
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

    completeness = calculate_profile_completeness(profile, user)
    pct = completeness["percentage"]
    bar = completeness["progress_bar"]
    comp_badge = f"{pe('✅')} 100% Fulfilled" if pct == 100 else f"⚠️ {pct}% (100% required to explore)"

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
        f"• <b>Completeness:—</b> <code>{bar}</code> {comp_badge}",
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


def format_notifications(items: list[dict[str, Any]], lang: str = "en") -> str:
    """Format notification center list."""
    is_am = lang == "am"
    if not items:
        return (
            f"{pe('🔔')} <b>ማሳወቂያዎች</b>\n\n<blockquote>አዲስ ማሳወቂያ የለም።</blockquote>"
            if is_am
            else f"{pe('🔔')} <b>Notifications</b>\n\n<blockquote>You're all caught up — no alerts yet.</blockquote>"
        )
    icon_map = {
        "VERIFICATION_COMPLETE": pe("🪪"),
        "NEW_MATCH": pe("💖"),
        "NEW_MESSAGE": pe("💬"),
        "PAYMENT_SUCCESS": pe("💰"),
        "REPORT_UPDATE": "📋",
    }
    heading = f"{pe('🔔')} <b>የማሳወቂያ ማዕከል</b>\n" if is_am else f"{pe('🔔')} <b>Notification Center</b>\n"
    lines = [heading]
    blocks: list[str] = []
    for item in items[:15]:
        n_type = str(item.get("type") or "")
        icon = icon_map.get(n_type, pe("🔔"))
        unread = "🔵 " if not item.get("readAt") else ""
        title = escape(str(item.get("title") or ("አዲስ መረጃ" if is_am else "Update")))
        body = escape(str(item.get("body") or ""))
        blocks.append(f"{unread}{icon} <b>{title}</b>\n{body}")
    lines.append("<blockquote expandable>" + "\n\n".join(blocks) + "</blockquote>")
    return "\n".join(lines)


# =============================================================================
# PROJECT SPECIFICATION FORMATTERS
# =============================================================================


def format_spec_welcome_message() -> str:
    """Welcoming message defined in Section 2 of Project Spec."""
    return (
        f"<b>Welcome to Agar</b> {pe('❤️')}\n\n"
        "A place where genuine connections begin.\n\n"
        "Discover people, express your interest, and build meaningful relationships in a secure environment.\n\n"
        f"<i>Explore the options below:</i>"
    )


def format_spec_discovery_card(
    profile: dict[str, Any],
    index: int,
    total: int,
    is_private_photo: bool = False,
) -> str:
    """Profile card formatting matching Section 6 of Project Spec."""
    name = escape(str(profile.get("firstName") or profile.get("displayName") or "Member"))
    age = profile.get("age") or calculate_age(str(profile.get("dateOfBirth") or "")) or "24"
    city = escape(str(profile.get("city") or profile.get("location") or "Addis Ababa"))
    education = escape(str(profile.get("education") or profile.get("educationalBackground") or "University Graduate"))
    profession = escape(str(profile.get("profession") or profile.get("occupation") or "Professional"))
    religion = escape(str(profile.get("religion") or profile.get("religiousAffiliation") or "Christian (Orthodox)"))
    
    raw_interests = profile.get("interests") or ["Reading", "Travelling", "Volunteering"]
    interests_list: list[str] = []
    for item in raw_interests[:4]:
        if isinstance(item, dict):
            interests_list.append(escape(str(item.get("name") or item.get("id") or "")))
        else:
            interests_list.append(escape(str(item)))
    interests_str = ", ".join(interests_list) if interests_list else "Reading, Travelling, Volunteering"

    goal_raw = str(profile.get("relationshipGoal") or "MARRIAGE")
    goal = RELATIONSHIP_GOALS.get(goal_raw.upper(), goal_raw.replace("_", " ").title())

    photo_status = "🔒 Private Photos\nThis user has chosen to keep their photographs private." if is_private_photo else "Public"

    return (
        "━━━━━━━━━━━━━━━━\n"
        f"{pe('❤️')} <b>PROFILE</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"<b>Name:</b> {name}\n"
        f"<b>Age:</b> {age}\n"
        f"<b>Location:</b> {city}\n"
        f"<b>Education:</b> {education}\n"
        f"<b>Profession:</b> {profession}\n"
        f"<b>Religion:</b> {religion}\n"
        f"<b>Interests:</b> {interests_str}\n"
        f"<b>Relationship goal:</b> {escape(goal)}\n\n"
        f"📷 <b>Photos:</b> {photo_status}\n\n"
        "━━━━━━━━━━━━━━━━\n"
        f"<code>Profile {index + 1} of {total}</code>"
    )


def format_info_how_it_works() -> str:
    """Section 2 / Information: How It Works."""
    return (
        f"{pe('ℹ️')} <b>How Agar Works</b>\n\n"
        "<b>1. Explore Available Information</b>\n"
        "Browse our community guidelines, membership tiers, safety principles, and FAQs freely without registration.\n\n"
        "<b>2. Fayda Identity Verification</b>\n"
        "To protect our community from fake accounts and impersonation, identity verification with your Fayda National ID is required before accessing or interacting with other members' profiles.\n\n"
        "<b>3. Guided Matchmaking Profile</b>\n"
        "Create an organized profile detailing your values, relationship goals, lifestyle, and photo privacy choices.\n\n"
        "<b>4. Explore & Express Interest</b>\n"
        "Browse compatible partners of the opposite gender. Click <b>Interested</b> to send a private connection request.\n\n"
        "<b>5. Mutual Consent & Secure Unlocking</b>\n"
        "The other person decides whether to Accept. Only after mutual acceptance is a transparent payment requested to unlock contact details."
    )


def format_info_about_us() -> str:
    """Section 2 / Information: About Us."""
    return (
        f"{pe('📖')} <b>About Agar</b> {pe('🇪🇹')}\n\n"
        "Agar is Ethiopia's premier identity-verified matchmaking platform, built exclusively for adult men and women seeking serious, marriage-oriented, and lasting relationships.\n\n"
        "<b>Our Mission:</b>\n"
        "• Eradicate fake profiles, catfishing, and impersonation through official Fayda National ID verification.\n"
        "• Create a respectful, culturally aligned environment upholding mutual consent and privacy.\n"
        "• Offer transparent matchmaking where both parties must agree before contact details are exchanged."
    )


def format_info_pricing() -> str:
    """Section 2 & 9: Membership & Transparent Pricing Policy."""
    return (
        f"{pe('💎')} <b>Membership &amp; Pricing Policy</b>\n\n"
        "<b>Free to Explore:</b>\n"
        "• Free exploration of all community guides, terms, and platform features.\n"
        "• Free identity verification with your Fayda National ID.\n"
        "• Free profile creation and profile browsing.\n\n"
        "<b>Transparent Connection Fee:</b>\n"
        "• <b>150 ETB</b> per mutually accepted connection.\n"
        "• <b>Zero Fee</b> for sending interest or browsing.\n"
        "• <b>No Payment</b> is ever requested before the other person explicitly accepts your request.\n"
        "• <b>Declined Requests:</b> You are NEVER charged if the other person declines.\n\n"
        "<b>Supported Payment Providers:</b>\n"
        "• Any Ethiopian bank or wallet: CBE, Bank of Abyssinia, Telebirr, Awash, Dashen and more\n"
        "• Pay, then send your receipt screenshot — the bot reads its QR code"
    )


def format_info_privacy() -> str:
    """Section 2 & 14: Privacy and Security."""
    return (
        f"{pe('🔒')} <b>Privacy &amp; Security Architecture</b>\n\n"
        "<b>Identity Protection:</b>\n"
        "• Your Fayda ID number, national registry data, and full address are strictly protected and never shared with other users.\n"
        "• Only verified eligibility (18+) and your chosen display name are shown.\n\n"
        "<b>Photo Privacy:</b>\n"
        "• Choose between <b>Public</b> and <b>Private</b> photo display at any time.\n"
        "• Private photos remain locked and inaccessible on our servers until you explicitly grant permission to a specific connection.\n\n"
        "<b>Mutual Consent:</b>\n"
        "• Contact details (phone / Telegram handle) are never visible until both parties mutually agree and complete connection unlocking."
    )


def format_info_terms() -> str:
    """Section 2 & 15: Terms and Conditions."""
    return (
        f"{pe('📜')} <b>Terms &amp; Conditions</b>\n\n"
        "<b>1. Age Eligibility:</b> You must be at least 18 years old and legally eligible.\n"
        "<b>2. Real Identity:</b> Only genuine personal accounts verified by Fayda National ID are permitted.\n"
        "<b>3. Mutual Respect:</b> Harassment, vulgarity, hate speech, and fraudulent behavior lead to permanent termination.\n"
        "<b>4. Consent &amp; Contact:</b> Contact details are exchanged solely with mutual consent.\n"
        "<b>5. Payments &amp; Refunds:</b> The 150 ETB connection fee unlocks the agreed contact exchange. Payment becomes final upon contact delivery. Platform errors are refunded.\n"
        "<b>6. Account Deletion:</b> You may delete your profile and personal data at any time from My Account."
    )


def format_info_help() -> str:
    """Section 2: Help and Support."""
    return (
        f"{pe('💬')} <b>Help &amp; Support Desk</b>\n\n"
        "Need assistance or have a safety concern?\n\n"
        "• <b>Frequently Asked Questions:</b> Check <i>How It Works</i> above.\n"
        "• <b>Safety &amp; Harassment:</b> Tap <i>Report Profile</i> on any card to alert our moderators.\n"
        "• <b>Admin Support:</b> Contact @habtemariamD or @surafeldelelew.\n"
        "• <b>Fayda ID Help:</b> Ensure your back-of-card QR photo is sharp and taken in good lighting."
    )


def format_my_account_hub(profile: dict[str, Any], user: dict[str, Any], photo_privacy: str = "PUBLIC") -> str:
    """Section 10: My Account overview."""
    name = escape(str(profile.get("firstName") or profile.get("fullName") or "Member"))
    age = profile.get("age") or calculate_age(str(profile.get("dateOfBirth") or "")) or "24"
    status = f"{pe('✅')} Fayda Verified" if user.get("isVerified") else f"{pe('🪪')} Unverified"
    privacy_badge = "🔒 Private" if photo_privacy.upper() == "PRIVATE" else "🌐 Public"

    return (
        f"{pe('👤')} <b>My Account — Control Desk</b>\n\n"
        f"• <b>Name:</b> {name}\n"
        f"• <b>Age:</b> {age}\n"
        f"• <b>Verification:</b> {status}\n"
        f"• <b>Photo Visibility:</b> {privacy_badge}\n\n"
        "<i>Select an option below to manage your profile, photos, requests, and connections:</i>"
    )


# ---------------------------------------------------------------------------
# Brand-New Flowchart Formatters (using template pe() & rich HTML styling)
# ---------------------------------------------------------------------------

def format_flow_welcome(lang: str = "en") -> str:
    if lang == "am":
        return (
            f"{pe('💖')} <b>እንኳን ወደ Agar Dating በደህና መጡ!</b> {pe('🇪🇹')}\n\n"
            "• <b>እውነተኛ መገለጫዎች:—</b> 18+ የተረጋገጡ አባላት\n"
            "• <b>ብልህ ማጣመር:—</b> በዕድሜ፣ ቦታ፣ ሃይማኖት፣ ሥራ እና ግብ\n"
            "• <b>ግላዊነት:—</b> ሚስጥራዊ ምርጫዎች በመገለጫ ላይ አይታዩም\n\n"
            f"{pe('🌐')} <i>ቋንቋዎን ይምረጡ:-</i>"
        )
    return (
        f"{pe('💖')} <b>Welcome to Agar Dating</b> {pe('🇪🇹')}\n\n"
        "• <b>Real Connections:—</b> 18+ Ethiopian dating &amp; serious matching\n"
        "• <b>Smart Filters:—</b> Match by age, physical, work, location, goal &amp; religion\n"
        "• <b>Photo Unlock:—</b> Verify with Fayda National ID to unlock clear profile photos\n\n"
        f"{pe('🌐')} <i>Choose your language below to begin:-</i>"
    )


def format_flow_verify_prompt(lang: str = "en", onboarding_mode: bool = True) -> str:
    if lang == "am":
        skip_note = "\n• <b>Continue Unverified:—</b> ያለ Fayda ማረጋገጫ መቀጠል ይችላሉ (ፎቶዎች ተቆልፈዋል)" if onboarding_mode else ""
        next_note = "\n• <b>ቀጣይ እርምጃ:—</b> ከዚያ የራስዎን የአካውንት ፎቶ ይጭናሉ" if onboarding_mode else ""
        return (
            f"{pe('🪪')} <b>በFayda መታወቂያ ያረጋግጡ (Verify)</b>\n\n"
            "እባክዎ የ<b>Fayda መታወቂያዎን ጀርባ (QR ኮድ ያለበትን)</b> ግልጽ ፎቶ ይላኩ።\n"
            f"• {pe('🔒')} <b>ግላዊነት:—</b> የሚያየው የማረጋገጫ ቡድናችን ብቻ ነው፤ በመገለጫዎ ላይ አይታይም\n"
            f"• {pe('✅')} <b>Verified:—</b> የማረጋገጫ ባጅ እና ፎቶዎች ይከፈታሉ"
            f"{next_note}{skip_note}"
        )
    skip_note = "\n• <b>Continue Unverified:—</b> Stay Unverified for now (photos stay locked)" if onboarding_mode else ""
    next_note = "\n• <b>Next step:—</b> Upload your own profile photo after Fayda verification" if onboarding_mode else ""
    return (
        f"{pe('🪪')} <b>Verify with Fayda National ID</b>\n\n"
        "Send a clear photo of the <b>back of your Fayda card (QR code)</b> to become <b>Verified</b>.\n\n"
        f"• {pe('🔒')} <b>Privacy:—</b> Seen only by our review team, never shown on your profile\n"
        f"• {pe('✅')} <b>Verified:—</b> Unlocks badge &amp; clear photos across Explore &amp; Matches"
        f"{next_note}{skip_note}"
    )


def format_flow_upload_photo_prompt(lang: str = "en", *, is_verified: bool = False) -> str:
    status_line = (
        f"{pe('✅')} <b>Fayda Verified</b>"
        if is_verified
        else f"{pe('🔒')} <b>Unverified</b>"
    )
    if lang == "am":
        return (
            f"📸 <b>ቀጣይ እርምጃ — የአካውንት ፎቶ ይጫኑ</b>\n\n"
            f"• <b>ሁኔታ:—</b> {status_line}\n\n"
            "ሌሎች ተጠቃሚዎች እንዲያዩዎት የራስዎን ግልጽ <b>የአካውንት ፎቶ</b> ይላኩ (አስፈላጊ ነው)።"
        )
    return (
        f"📸 <b>Next Step — Upload Your Profile Photo</b>\n\n"
        f"• <b>Status:—</b> {status_line}\n\n"
        "Send a clear <b>profile photo of yourself</b> (required) to continue.\n"
        "<i>Next, we will build your profile first and then set your match preferences.</i>"
    )


def format_flow_profile_card(
    profile: dict[str, Any],
    idx: int,
    total: int,
    *,
    viewer_is_verified: bool,
    mode_label: str = "Explore",
    lang: str = "en",
) -> str:
    name = escape(str(profile.get("name") or profile.get("firstName") or "Member"))
    age = profile.get("age")
    age_text = f", {age}" if age else ""
    loc = escape(str(profile.get("location") or profile.get("city") or "Ethiopia"))
    cand_verified = bool(profile.get("is_verified") or profile.get("isVerified"))
    badge = f" {pe('✅')}" if cand_verified else ""

    lines = [
        f"{pe('👑')} <b>{name}{age_text}</b>{badge}  •  📍 {loc}",
    ]
    details: list[str] = []
    if profile.get("religion"):
        details.append(f"⛪ <b>Religion:</b> {escape(str(profile['religion']))}")
    work_status = str(profile.get("work_status") or profile.get("workStatus") or "")
    work = str(profile.get("work") or profile.get("jobName") or "")
    if work or work_status:
        work_txt = work if work else work_status
        details.append(f"💼 <b>Work:</b> {escape(work_txt)}")
    if profile.get("salary"):
        try:
            sal = int(float(profile["salary"]))
            details.append(f"💰 <b>Salary:</b> {sal:,}+ ETB")
        except (TypeError, ValueError):
            pass
    phys_bits: list[str] = []
    if profile.get("height"):
        phys_bits.append(f"{profile['height']}m")
    if profile.get("skin"):
        phys_bits.append(str(profile["skin"]))
    if profile.get("body"):
        phys_bits.append(str(profile["body"]))
    if phys_bits:
        details.append(f"📏 <b>Physical:</b> {escape(' · '.join(phys_bits))}")
    goal = profile.get("goal") or profile.get("relationshipGoal")
    if goal:
        details.append(f"{pe('🎯')} <b>Goal:</b> {escape(str(goal))}")

    if details:
        lines.append("\n".join(details))

    bio = str(profile.get("bio") or "").strip()
    if bio:
        lines.append(f"\n<blockquote>{escape(bio)}</blockquote>")

    is_private_locked = bool(
        profile.get("isPrivatePhoto")
        or profile.get("is_private_photo")
        or (
            str(profile.get("photoVisibility") or "").upper() == "PRIVATE"
            and not profile.get("has_photo_permission")
            and not profile.get("hasPhotoPermission")
        )
    )
    if not viewer_is_verified:
        lock_line = (
            f"\n{pe('🔒')} <b>ፎቶዎች ተቆልፈዋል</b> — <i>ፎቶዎችን ለመክፈት አካውንትዎን ያረጋግጡ።</i>"
            if lang == "am"
            else f"\n{pe('🔒')} <b>Photos Locked</b> — <i>Verify your account to unlock photos.</i>"
        )
        lines.append(lock_line)
    elif is_private_locked:
        priv_line = (
            f"\n{pe('🔒')} <b>ግላዊ ፎቶ (በSpoiler የተቆለፈ)</b> — <i>ለማየት የባለቤቱ ፈቃድ ያስፈልጋል።</i>"
            if lang == "am"
            else f"\n{pe('🔒')} <b>Private Photo (Spoiler Locked)</b> — <i>Needs owner permission to view.</i>"
        )
        lines.append(priv_line)
    else:
        lines.append(f"\n{pe('🔓')} <b>ፎቶዎች ተከፍተዋል</b>" if lang == "am" else f"\n{pe('🔓')} <b>Photos Unlocked</b>")

    lines.append(f"\n<code>{escape(mode_label)} {idx + 1} of {total}</code>")
    return "\n".join(lines)


def format_flow_terms(*, is_verified: bool, lang: str = "en") -> str:
    status_line = (
        f"{pe('✅')} <b>Status: Verified</b> — Badge active &amp; photos unlocked"
        if is_verified
        else f"{pe('🔒')} <b>Status: Unverified</b> — Photos locked until verified"
    )
    if lang == "am":
        return (
            f"{pe('📜')} <b>ውሎች እና ሁኔታዎች (Terms)</b>\n\n"
            f"• {status_line}\n\n"
            "1. <b>18+ ብቻ:—</b> አባል ለመሆን ቢያንስ 18 ዓመት መሆን አለብዎት።\n"
            "2. <b>ማረጋገጫ:—</b> ፎቶ መላክ ፎቶዎችን ይከፍታል።\n"
            "3. <b>ግላዊነት:—</b> ሚስጥራዊ ምርጫዎች በመገለጫ ላይ በፍጹም አይታዩም።\n"
            "4. <b>አክብሮት:—</b> ማንኛውም ትንኮሳ ወይም የውሸት መረጃ ይታገዳል።\n\n"
            "<i>ለመቀጠል <b>Agree</b> ይጫኑ ወይም ወደ መነሻ ለመመለስ <b>Disagree</b> ይጫኑ:-</i>"
        )
    return (
        f"{pe('📜')} <b>Terms &amp; Conditions</b>\n\n"
        f"• {status_line}\n\n"
        "<b>1. 18+ Only:—</b> You confirm you are at least 18 years old.\n"
        "<b>2. Verification:—</b> Fayda National ID verification unlocks profile photos.\n"
        "<b>3. Privacy:—</b> Sensitive filters are strictly private and never shown on profiles.\n"
        "<b>4. Respect:—</b> Harassment, fake accounts, or abuse result in permanent removal.\n\n"
        "<blockquote>Agree to continue to Bio, or Disagree to go to the Main Menu.</blockquote>"
    )


def format_flow_bio_prompt(lang: str = "en") -> str:
    if lang == "am":
        return (
            f"{pe('✏️')} <b>ስለራስዎ አጭር መግለጫ (Bio)</b>\n\n"
            "ስለራስዎ፣ ስለሚወዷቸው ነገሮች ወይም ስለሚፈልጉት ግንኙነት አጭር ጽሑፍ ይጻፉ (አስፈላጊ ነው)።"
        )
    return (
        f"{pe('✏️')} <b>Bio (Required)</b>\n\n"
        "Write a short bio about yourself and what you are looking for:"
    )


def format_flow_congrats(is_verified: bool = False, lang: str = "en") -> str:
    badge = f"{pe('✅')} Verified" if is_verified else f"{pe('🔒')} Unverified"
    if lang == "am":
        return (
            f"{pe('🎉')} {pe('✨')} <b>እንኳን ደስ አለዎት!</b> {pe('💖')} {pe('🇪🇹')}\n\n"
            f"የAgar መገለጫዎ ተጠናቋል! ({badge})"
        )
    return (
        f"{pe('🎉')} {pe('✨')} <b>Congratulations! Your profile is complete!</b> {pe('💖')} {pe('🇪🇹')}\n\n"
        f"Status: {badge} — Taking you to your Main Menu..."
    )


def format_flow_main_menu(
    *,
    is_verified: bool,
    profile: dict[str, Any] | None = None,
    lang: str = "en",
) -> str:
    prof = profile or {}
    name = escape(str(prof.get("name") or prof.get("firstName") or "Member"))
    status_label = (
        f"{pe('✅')} <b>Verified</b> — Badge active · Photos unlocked"
        if is_verified
        else f"{pe('🔒')} <b>Unverified</b> — Photos locked (Tap Verify to unlock)"
    )
    if lang == "am":
        status_label = (
            f"{pe('✅')} <b>ተረጋግጧል</b> — ባጅ ንቁ · ፎቶዎች ክፍት"
            if is_verified
            else f"{pe('🔒')} <b>አልተረጋገጠም</b> — ፎቶዎች ተቆልፈዋል (ያረጋግጡን ይጫኑ)"
        )
        return (
            f"{pe('🏠')} <b>አጋር — ዋና ማውጫ</b> {pe('🇪🇹')}\n\n"
            f"• <b>ተጠቃሚ:—</b> {name}\n"
            f"• <b>ሁኔታ:—</b> {status_label}\n\n"
            f"• {pe('💘')} <b>የተመረጡ:—</b> ለእርስዎ የተመረጡ 5 ሰዎች\n"
            f"• {pe('🔍')} <b>አጋር ፈልግ:—</b> መገለጫዎችን ይመልከቱ\n"
            f"• {pe('🤝')} <b>ግንኙነቶቼ:—</b> የተገናኙዋቸው ሰዎች\n"
            f"• {pe('🔔')} <b>ማሳወቂያዎች:—</b> አዲስ ፍላጎቶችና መልዕክቶች\n"
            f"• {pe('💡')} <b>ልጥፎችና ሀሳቦች</b> · {pe('🎮')} <b>የፍቅር ጨዋታዎች</b>\n"
            f"• {pe('✏️')} <b>አካውንት ያስተካክሉ</b> · {pe('⚙️')} <b>ቅንብሮች:—</b> እገዛ፣ ውሎች፣ ቋንቋ፣ ደህንነት\n\n"
            f"{pe('✨')} <i>ከታች ያለውን አማራጭ ይምረጡ:-</i>"
        )
    return (
        f"{pe('🏠')} <b>Agar — Main Menu</b> {pe('🇪🇹')}\n\n"
        f"• <b>Member:—</b> {name}\n"
        f"• <b>Status:—</b> {status_label}\n\n"
        f"• {pe('💘')} <b>Matches:—</b> Top 5 tailored matches\n"
        f"• {pe('🔍')} <b>Explore:—</b> Browse profiles\n"
        f"• {pe('🤝')} <b>Connections:—</b> People you're connected with\n"
        f"• {pe('🔔')} <b>Notifications:—</b> New interests &amp; updates\n"
        f"• {pe('💡')} <b>Posts &amp; Ideas</b> · {pe('🎮')} <b>Dating Games</b>\n"
        f"• {pe('✏️')} <b>Edit Profile</b> · {pe('⚙️')} <b>Settings:—</b> Help, terms, language, safety\n\n"
        f"{pe('✨')} <i>Choose an option below:-</i>"
    )


def format_flow_help(lang: str = "en") -> str:
    if lang == "am":
        return (
            f"{pe('❓')} <b>የAgar መመሪያ (Help)</b>\n\n"
            "<b>ትዕዛዞች (5 ብቻ):—</b>\n"
            "• <code>/start</code> — ጀምር እና ቋንቋ ምረጥ\n"
            "• <code>/explore</code> — አጋር ፈልግ\n"
            "• <code>/verify</code> — በFayda መታወቂያ QR ያረጋግጡ\n"
            "• <code>/terms</code> — ውሎች እና ሁኔታዎች\n"
            "• <code>/help</code> — እገዛ እና መመሪያ\n\n"
            "<i>መገለጫ፣ ምርጫዎች እና Matches በሂደቱ ውስጥ ይገኛሉ።</i>"
        )
    return (
        f"{pe('❓')} <b>Agar — Help &amp; Guide</b>\n\n"
        "<b>Commands (5 only):—</b>\n"
        "• <code>/start</code> — Welcome, language &amp; Main Menu\n"
        "• <code>/explore</code> — Browse profiles\n"
        "• <code>/verify</code> — Verify with Fayda ID QR to unlock photos\n"
        "• <code>/terms</code> — View Terms &amp; Conditions\n"
        "• <code>/help</code> — Help &amp; rules\n\n"
        "<b>Rules:—</b>\n"
        "• <b>18+ Only:—</b> Hard age check enforced.\n"
        "• <b>Matching:—</b> OR within each preference type, AND across types.\n"
        "• <b>Privacy:—</b> Sensitive filters are strictly private &amp; never shown on profiles.\n"
        "• <b>Verification:—</b> Unlocks all profile photos."
    )




def _preview_value(value: Any, lang: str) -> str:
    if isinstance(value, (list, tuple, set)):
        items = [tr_label(str(v), lang) for v in value if v not in (None, "")]
        return ", ".join(items) if items else "—"
    if value in (None, ""):
        return "—"
    return escape(tr_label(str(value), lang))


def format_flow_profile_preview(draft: dict[str, Any], lang: str = "en") -> str:
    """Preview of the personal-info form, shown before the partner-preference step."""
    rows = [
        ("name", "ስም", "Name"),
        ("age", "ዕድሜ", "Age"),
        ("gender", "ጾታ", "Gender"),
        ("religion", "ሃይማኖት", "Religion"),
        ("work_status", "የስራ ሁኔታ", "Work status"),
        ("location", "አካባቢ", "Location"),
        ("skin", "የቆዳ ቀለም", "Skin"),
        ("height", "ቁመት", "Height"),
        ("body", "የሰውነት ይዘት", "Body"),
        ("goal", "የግንኙነት ዓላማ", "Goal"),
        ("education", "ትምህርት", "Education"),
    ]
    am = lang == "am"
    title = "<b>📋 የመገለጫዎ ማጠቃለያ</b>" if am else "<b>📋 Your profile summary</b>"
    lines = [title, ""]
    for key, am_label, en_label in rows:
        label = am_label if am else en_label
        lines.append(f"• <b>{label}:</b> {_preview_value(draft.get(key), lang)}")
    return "\n".join(lines)


def format_flow_prefs_preview(prefs: dict[str, Any], lang: str = "en") -> str:
    """Preview of the partner-preference form, shown before the terms step."""
    rows = [
        ("age_pref", "የዕድሜ ክልል", "Age range"),
        ("locations", "ከተማ/አካባቢ", "City / area"),
        ("religions", "ሃይማኖት", "Religion"),
        ("goals", "የግንኙነት ዓላማ", "Relationship goal"),
        ("educations", "ትምህርት", "Education"),
        ("physical", "አካላዊ ሁኔታ", "Physical"),
        ("work_money", "ስራ/ገቢ", "Work/money"),
        ("sensitive", "የአጋር ሁኔታ", "Background"),
    ]
    am = lang == "am"
    title = "<b>💞 የአጋር ምርጫ ማጠቃለያ</b>" if am else "<b>💞 Partner preference summary</b>"
    lines = [title, ""]
    for key, am_label, en_label in rows:
        label = am_label if am else en_label
        lines.append(f"• <b>{label}:</b> {_preview_value(prefs.get(key), lang)}")
    return "\n".join(lines)


def fayda_review_text(lang: str = "en") -> str:
    """Shown while a Fayda card waits for an admin's decision."""
    if lang == "am":
        return (
            f"{pe('🪪')} <b>መታወቂያዎ ደርሶናል — በማጣራት ላይ ነው</b>\n\n"
            "<blockquote>ቡድናችን የፋይዳ ካርድዎን አይቶ ውጤቱን እዚሁ ያሳውቅዎታል። "
            "እስከዚያ ድረስ መገለጫዎን መሙላት ይችላሉ።</blockquote>"
        )
    return (
        f"{pe('🪪')} <b>We Got Your ID — It's Being Reviewed</b>\n\n"
        "<blockquote>Our team will check your Fayda card and tell you the result here. "
        "You can keep filling in your profile meanwhile.</blockquote>"
    )


def fayda_already_used_text(lang: str = "en") -> str:
    """Shown when a Fayda ID is already verifying another account."""
    from .constants import SUPPORT_CONTACTS

    support = " or ".join(SUPPORT_CONTACTS)
    if lang == "am":
        return (
            "🪪 <b>ይህ ፋይዳ መታወቂያ በሌላ መለያ ጥቅም ላይ ውሏል</b>\n\n"
            "<blockquote>አንድ ፋይዳ መታወቂያ አንድ መለያ ብቻ ማረጋገጥ ይችላል።\n"
            f"መታወቂያው የእርስዎ ከሆነ እባክዎ ድጋፍ ሰጪን ያነጋግሩ፦ {support}</blockquote>"
        )
    return (
        "🪪 <b>This Fayda ID Is Already Used</b>\n\n"
        "<blockquote>One Fayda ID can only verify one account.\n"
        f"If this ID is yours, please contact support: {support}</blockquote>"
    )
