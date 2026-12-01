"""Clean HTML message formatters for every screen in the Agar dating bot flowchart."""

from __future__ import annotations

from html import escape
from typing import Any

from .storage import UserSession


def _t(lang: str, en: str, am: str) -> str:
    return am if lang == "am" else en


def verification_status_label(is_verified: bool, lang: str = "en") -> str:
    if is_verified:
        return _t(
            lang,
            "✅ <b>Verified</b> — Badge active, photos unlocked",
            "✅ <b>የተረጋገጠ (Verified)</b> — ባጅ አለ፣ ፎቶዎች ተከፍተዋል",
        )
    return _t(
        lang,
        "🔒 <b>Unverified</b> — Photos locked",
        "🔒 <b>ያልተረጋገጠ (Unverified)</b> — ፎቶዎች ተቆልፈዋል",
    )


def format_welcome(lang: str = "en") -> str:
    return (
        "💖 <b>Welcome to Agar Dating Bot</b> 🇪🇹\n\n"
        "Choose your language to begin / ቋንቋዎን ይምረጡ:"
    )


def format_explore_empty(*, onboarding: bool, lang: str = "en") -> str:
    if onboarding:
        return _t(
            lang,
            "🔍 <b>Explore (Top 5)</b>\n\n"
            "🔒 Photos are locked until you verify.\n"
            "No profiles available to preview yet. Upload a photo to get <b>Verified</b> or tap <b>Skip</b>.",
            "🔍 <b>አስስ (ምርጥ 5)</b>\n\n"
            "🔒 ፎቶዎች እስኪያረጋግጡ ድረስ ተቆልፈዋል።\n"
            "አሁን የሚታዩ ፕሮፋይሎች የሉም። ለማረጋገጥ ፎቶ ይላኩ ወይም <b>Skip</b> ይጫኑ።",
        )
    return _t(
        lang,
        "🔍 <b>Explore</b>\n\nNo profiles available right now. Check back soon!",
        "🔍 <b>አስስ</b>\n\nአሁን ምንም ፕሮፋይሎች የሉም። ቆይተው እንደገና ይሞክሩ!",
    )


def format_profile_card(
    profile: dict[str, Any],
    *,
    index: int,
    total: int,
    title: str,
    viewer_is_verified: bool,
    lang: str = "en",
) -> str:
    """Render a profile card for Explore or Matches. NEVER displays sensitive fields."""
    name = escape(str(profile.get("name") or "Member"))
    age = profile.get("age")
    gender = escape(str(profile.get("gender") or ""))
    religion = escape(str(profile.get("religion") or ""))
    work = escape(str(profile.get("work") or profile.get("work_status") or ""))
    salary = profile.get("salary")
    location = escape(str(profile.get("location") or ""))
    skin = escape(str(profile.get("skin") or ""))
    height = profile.get("height")
    body = escape(str(profile.get("body") or ""))
    goal = escape(str(profile.get("goal") or ""))
    bio = escape(str(profile.get("bio") or ""))
    badge = " ✅ Verified" if profile.get("is_verified") else ""

    lines = [
        f"<b>{escape(title)}</b> ({index + 1}/{total})",
        "━━━━━━━━━━━━━━━━",
        f"👤 <b>{name}</b>{f', {age}' if age else ''}{badge}",
    ]
    if gender:
        lines.append(f"• <b>Gender:</b> {gender}")
    if location:
        lines.append(f"• <b>Location:</b> 📍 {location}")
    if religion:
        lines.append(f"• <b>Religion:</b> {religion}")
    if work:
        lines.append(f"• <b>Work:</b> 💼 {work}")
    if salary is not None:
        lines.append(f"• <b>Salary:</b> {int(salary):,} ETB")
    if skin:
        lines.append(f"• <b>Skin:</b> {skin}")
    if height is not None:
        lines.append(f"• <b>Height:</b> {float(height):.2f} m")
    if body:
        lines.append(f"• <b>Body:</b> {body}")
    if goal:
        lines.append(f"• <b>Goal:</b> 🎯 {goal}")
    if bio:
        lines.append(f"\n<blockquote>{bio}</blockquote>")

    if not viewer_is_verified or profile.get("photos_locked"):
        lines.append(
            "\n" + _t(
                lang,
                "🔒 <b>Photo Locked</b> — Verify with /verify to unlock photos.",
                "🔒 <b>ፎቶ ተቆልፏል</b> — ፎቶዎችን ለመክፈት /verify ይጠቀሙ።",
            )
        )
    else:
        lines.append("\n🔓 <b>Photos Unlocked</b>")

    return "\n".join(lines)


def format_verify_prompt(*, onboarding: bool, lang: str = "en") -> str:
    extra = (
        _t(
            lang,
            "\n\nYou can also tap <b>Skip</b> to continue as Unverified (photos stay locked).",
            "\n\nወይም ሳያረጋግጡ ለመቀጠል <b>Skip</b> ይጫኑ (ፎቶዎች ተቆልፈው ይቆያሉ)።",
        )
        if onboarding
        else ""
    )
    return (
        _t(
            lang,
            "📸 <b>Verify Your Profile</b>\n\n"
            "Upload a clear photo of yourself to receive the ✅ <b>Verified</b> badge and unlock photos.",
            "📸 <b>ፕሮፋይልዎን ያረጋግጡ</b>\n\n"
            "✅ <b>Verified</b> ባጅ ለማግኘት እና ፎቶዎችን ለመክፈት ግልጽ ፎቶዎን ይላኩ።",
        )
        + extra
    )


def format_terms(*, is_verified: bool, in_flow: bool = True, lang: str = "en") -> str:
    status_header = f"{verification_status_label(is_verified, lang)}\n\n" if in_flow else ""
    body = _t(
        lang,
        "📜 <b>Terms &amp; Conditions</b>\n\n"
        "1. <b>18+ Only:</b> You must be at least 18 years old to use Agar.\n"
        "2. <b>Verification:</b> Uploading a verification photo grants a Verified badge and unlocks photos.\n"
        "3. <b>Privacy:</b> Optional sensitive filters are completely private and never shown on profiles.\n"
        "4. <b>Respect:</b> Treat all members with dignity and honesty.\n\n"
        "<i>Agree to continue to Bio, or Disagree to go to the Main Menu.</i>",
        "📜 <b>ውሎች እና መመሪያዎች (Terms)</b>\n\n"
        "1. <b>18+ ብቻ:</b> አጋርን ለመጠቀም ዕድሜዎ 18 እና ከዚያ በላይ መሆን አለበት።\n"
        "2. <b>ማረጋገጫ:</b> ፎቶ መላክ Verified ባጅ ይሰጣል እንዲሁም ፎቶዎችን ይከፍታል።\n"
        "3. <b>ግላዊነት:</b> Sensitive ማጣሪያዎች በሚስጥር ይያዛሉ፣ በፕሮፋይል ላይ አይታዩም።\n"
        "4. <b>አክብሮት:</b> ሁሉንም አባላት በአክብሮት ይያዙ።\n\n"
        "<i>ወደ Bio ለመቀጠል Agree ይጫኑ፣ ወደ ዋና ማውጫ ለመመለስ Disagree ይጫኑ።</i>",
    )
    return status_header + body


def format_bio_prompt(current_bio: str = "", lang: str = "en") -> str:
    preview = f"\n\n<i>Current bio:</i> <blockquote>{escape(current_bio)}</blockquote>" if current_bio else ""
    return (
        _t(
            lang,
            "✍️ <b>Bio (Optional)</b>\n\n"
            "Send a short bio about yourself as a message, then tap <b>Next</b> — or tap <b>Skip</b>.",
            "✍️ <b>ባዮ (Bio — አማራጭ)</b>\n\n"
            "ስለራስዎ አጭር መግለጫ ይላኩ እና <b>Next</b> ይጫኑ — ወይም <b>Skip</b> ይጫኑ።",
        )
        + preview
    )


def format_congrats(lang: str = "en") -> str:
    return _t(
        lang,
        "🎉✨💖 <b>Congratulations!</b> 🇪🇹🔥\n\n"
        "Your Agar profile is complete! Opening your Main Menu... 🥂🌟",
        "🎉✨💖 <b>እንኳን ደስ አለዎት!</b> 🇪🇹🔥\n\n"
        "የአጋር ፕሮፋይልዎ ተጠናቋል! ዋናው ማውጫ በመከፈት ላይ... 🥂🌟",
    )


def format_main_menu(session: UserSession) -> str:
    lang = session.language
    name = escape(str(session.profile.get("name") or "Member"))
    status_line = verification_status_label(session.is_verified, lang)
    state_label = session.state.replace("_", " ").title()
    return (
        f"🏠 <b>Agar — Main Menu</b> 🇪🇹\n\n"
        f"• <b>Profile:</b> {name}\n"
        f"• <b>Status:</b> {status_line}\n"
        f"• <b>State:</b> <code>{escape(state_label)}</code>\n\n"
        + _t(
            lang,
            "<i>Choose an option below:</i>",
            "<i>ከታች ያለውን አማራጭ ይምረጡ:</i>",
        )
    )


def format_matches_empty(lang: str = "en") -> str:
    return _t(
        lang,
        "💖 <b>Matches (Top 5)</b>\n\n"
        "No profiles match your current preferences yet. "
        "Try <b>Edit Profile</b> to widen your preferences or check <b>Explore</b>.",
        "💖 <b>ተስማሚዎች (ምርጥ 5)</b>\n\n"
        "አሁን ከምርጫዎ ጋር የሚስማሙ ፕሮፋይሎች አልተገኙም። "
        "ምርጫዎን ለማስፋት <b>Edit Profile</b> ይጠቀሙ ወይም <b>Explore</b> ይመልከቱ።",
    )


def format_help(lang: str = "en") -> str:
    return _t(
        lang,
        "❓ <b>Agar Dating Bot — Help</b>\n\n"
        "<b>Commands (5 only):</b>\n"
        "• /start — Start &amp; choose language\n"
        "• /explore — Browse profiles\n"
        "• /verify — Upload photo to get Verified\n"
        "• /terms — View Terms &amp; Conditions\n"
        "• /help — Show this help guide\n\n"
        "<b>Rules:</b>\n"
        "• <b>18+ only:</b> Hard age check.\n"
        "• <b>Verification:</b> Unlocks photos &amp; grants Verified badge.\n"
        "• <b>Privacy:</b> Sensitive filters are private and never shown on profiles.\n"
        "• <b>Terms:</b> Required before Bio.\n\n"
        "<i>Profile, preferences, and matches are flow steps inside the bot.</i>",
        "❓ <b>አጋር — እገዛ (Help)</b>\n\n"
        "<b>ትዕዛዞች (5 ብቻ):</b>\n"
        "• /start — ጀምር እና ቋንቋ ምረጥ\n"
        "• /explore — ፕሮፋይሎችን አስስ\n"
        "• /verify — ፎቶ በመላክ አረጋግጥ\n"
        "• /terms — ውሎች እና መመሪያዎች\n"
        "• /help — ይህንን እገዛ አሳይ\n\n"
        "<b>ደንቦች:</b>\n"
        "• <b>18+ ብቻ:</b> የዕድሜ ማረጋገጫ አስገዳጅ ነው።\n"
        "• <b>ማረጋገጫ:</b> ፎቶዎችን ይከፍታል።\n"
        "• <b>ግላዊነት:</b> Sensitive ማጣሪያዎች በፕሮፋይል ላይ አይታዩም።\n"
        "• <b>ውሎች:</b> ከBio በፊት መስማማት ያስፈልጋል።",
    )
