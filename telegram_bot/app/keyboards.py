"""Inline keyboard builders with Telegram Bot API 9.4 button styles, custom emojis, and swipe controls."""

from __future__ import annotations

from typing import Any, Optional

from aiogram.types import (
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from .constants import (
    AGE_QUICK_CHOICES,
    BODY_TYPES,
    CUSTOM_EMOJI_IDS,
    ETHIOPIAN_CITIES,
    FLOW_GOALS,
    GENDERS,
    HEIGHT_PRESETS,
    LANGUAGES,
    LOCATIONS,
    PHOTO_PRESETS,
    POST_CATEGORIES,
    POST_CATEGORY_ICONS,
    PREF_AGE_OPTIONS,
    PREF_GOAL_OPTIONS,
    PREF_EDUCATION_OPTIONS,
    EDUCATION_LEVELS,
    PREF_LOCATION_OPTIONS,
    PREF_PHYSICAL_OPTIONS,
    PREF_RELIGION_OPTIONS,
    PREF_SENSITIVE_OPTIONS,
    PREF_WORK_MONEY_OPTIONS,
    PREFERRED_GENDERS,
    RELATIONSHIP_GOALS,
    RELIGIONS,
    REPORT_REASONS,
    SALARY_PRESETS,
    SKIN_TONES,
    tr_label,
)


def back_button(prev_key: str) -> InlineKeyboardButton:
    """Previous-question button shown on onboarding forms."""
    return ibtn("ቀዳሚ / Previous", f"flow:back:{prev_key}", emoji="⬅️")


def ibtn(
    text: str,
    callback_data: str | None = None,
    *,
    emoji: str | None = None,
    style: str | None = None,
    copy_text: str | None = None,
    url: str | None = None,
    web_app: WebAppInfo | None = None,
) -> InlineKeyboardButton:
    """Create a styled InlineKeyboardButton with optional custom emoji icon and CopyText."""
    icon_id = CUSTOM_EMOJI_IDS.get(emoji) if emoji else None
    kwargs: dict[str, Any] = {"text": text}
    if callback_data is not None:
        kwargs["callback_data"] = callback_data
    if icon_id:
        kwargs["icon_custom_emoji_id"] = icon_id
    if style in ("primary", "success", "danger"):
        kwargs["style"] = style
    if copy_text:
        kwargs["copy_text"] = CopyTextButton(text=copy_text)
    if url:
        kwargs["url"] = url
    if web_app is not None:
        kwargs["web_app"] = web_app
    return InlineKeyboardButton(**kwargs)


def portal_selector_keyboard(show_admin: bool = False) -> InlineKeyboardMarkup:
    """Portal entry selector: Men, Women, and Admin button shown only for authorized admin IDs."""
    rows: list[list[InlineKeyboardButton]] = [
        [
            ibtn(
                "Men's Portal (Looking for Women)",
                "portal:select:MEN",
                emoji="👑",
                style="primary",
            )
        ],
        [
            ibtn(
                "Women's Portal (Looking for Men)",
                "portal:select:WOMEN",
                emoji="💖",
                style="success",
            )
        ],
    ]
    if show_admin:
        rows.append(
            [
                ibtn(
                    "Admin Command Portal",
                    "portal:select:ADMIN",
                    emoji="🛡",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_dashboard_keyboard() -> InlineKeyboardMarkup:
    """Admin Command Desk controls."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Refresh Metrics", "admin:metrics", emoji="🔄", style="primary"),
                ibtn("Verification Queue", "admin:verifications", emoji="🪪", style="success"),
            ],
            [
                ibtn("Safety Reports", "admin:reports", emoji="🛡", style="danger"),
                ibtn("Payments Ledger", "admin:payments", emoji="💰", style="primary"),
            ],
            [
                ibtn("Members List", "admin:users", emoji="👥"),
                ibtn("Reset Test Chats", "admin:reset_chats", emoji="🔄", style="danger"),
            ],
            [
                ibtn("Switch Portal", "nav:portals", emoji="🌐"),
                ibtn("Admin Log Out", "admin:logout", emoji="👋", style="danger"),
            ],
        ]
    )


def fayda_gate_keyboard(is_authenticated: bool) -> InlineKeyboardMarkup:
    """Keyboard shown when an unverified user attempts an action requiring Fayda verification."""
    verify_cb = "verify:start" if is_authenticated else "verify:gate_start"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Verify with Fayda ID", verify_cb, emoji="🪪", style="success")],
            [
                ibtn("Preview Profiles", "nav:discover", emoji="🔍", style="primary"),
                ibtn("Read Posts", "nav:posts", emoji="💡"),
            ],
            [ibtn("Home Hub", "nav:menu", emoji="🏠")],
        ]
    )


def back_to_menu_row(lang: str = "en") -> list[InlineKeyboardButton]:
    """Compact footer navigation row for sub-screens."""
    return [
        ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary"),
        ibtn(tr_label("Explore", lang), "nav:discover", emoji="🔍"),
        ibtn(tr_label("Connections", lang), "nav:chats", emoji="🤝"),
    ]


def auth_welcome_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Get Started with Phone", "auth:start", emoji="📱", style="primary")]
        ]
    )


def share_phone_keyboard() -> ReplyKeyboardMarkup:
    """Temporary one-time keyboard solely for Telegram Contact sharing."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📲 Share My Phone Number", request_contact=True)],
            [KeyboardButton(text="❌ Cancel")],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def otp_helper_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[ibtn("Cancel", "nav:cancel", emoji="❌", style="danger")]]
    )


def gender_keyboard(prefix: str = "ob_gender", include_any: bool = False) -> InlineKeyboardMarkup:
    source = PREFERRED_GENDERS if include_any else GENDERS
    buttons = [ibtn(label, f"{prefix}:{code}", style="primary") for code, label in source.items()]
    return InlineKeyboardMarkup(inline_keyboard=[buttons])


def city_keyboard(prefix: str = "ob_city") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for idx in range(0, len(ETHIOPIAN_CITIES), 3):
        chunk = ETHIOPIAN_CITIES[idx : idx + 3]
        rows.append([ibtn(c, f"{prefix}:{c}") for c in chunk])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def relationship_goal_keyboard(prefix: str = "ob_goal") -> InlineKeyboardMarkup:
    rows = [
        [ibtn(label, f"{prefix}:{code}", emoji="🎯", style="primary")]
        for code, label in RELATIONSHIP_GOALS.items()
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


_INTEREST_AM: dict[str, str] = {
    "Coffee Ceremony": "የቡና ሥነ ሥርዓት",
    "Simien Mountains & Hiking": "ጉዞና ተራራ",
    "Ethio-Jazz & Music": "ሙዚቃና ጃዝ",
    "Tech & Startups": "ቴክኖሎጂ",
    "Ethiopian History": "ታሪክ",
    "Traditional Cooking": "ባህላዊ ምግብ",
    "Athletics & Running": "ሩጫና ስፖርት",
    "Visual Art & Heritage": "ስነ-ጥበብና ቅርስ",
    "World Travel": "የዓለም ጉዞ",
    "Literature & Poetry": "ስነ-ጽሁፍና ግጥም",
    "Football": "እግር ኳስ",
    "Social Impact": "ማህበራዊ አገልግሎት",
}


def interests_keyboard(
    available: list[dict[str, str]],
    selected_ids: set[str],
    lang: str = "en",
) -> InlineKeyboardMarkup:
    is_am = lang == "am"
    rows: list[list[InlineKeyboardButton]] = []
    for idx in range(0, len(available), 2):
        row: list[InlineKeyboardButton] = []
        for item in available[idx : idx + 2]:
            iid = str(item["id"])
            is_sel = iid in selected_ids
            raw_name = item["name"]
            if is_am:
                # Match ignoring leading emoji
                for en_key, am_val in _INTEREST_AM.items():
                    if en_key in raw_name:
                        prefix = raw_name.split(en_key, 1)[0]
                        raw_name = f"{prefix}{am_val}"
                        break
            row.append(
                ibtn(
                    raw_name,
                    f"ob_int:toggle:{iid}",
                    emoji="✅" if is_sel else None,
                    style="success" if is_sel else None,
                )
            )
        rows.append(row)
    count = len(selected_ids)
    if is_am:
        done_text = f"ቀጥል ({count} ተመርጠዋል)" if count >= 3 else f"ቢያንስ 3 ይምረጡ ({count}/3)"
    else:
        done_text = f"Continue ({count} selected)" if count >= 3 else f"Select at least 3 ({count}/3)"
    rows.append(
        [
            ibtn(
                done_text,
                "ob_int:done",
                emoji="✨" if count >= 3 else None,
                style="primary" if count >= 3 else None,
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def onboarding_photo_keyboard() -> InlineKeyboardMarkup:
    """Keyboard for photo upload step — uploading personal photo is mandatory."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            back_to_menu_row()
        ]
    )


def verification_prompt_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Start Fayda Verification", "verify:start", emoji="🪪", style="success")],
            [ibtn("Check Status", "verify:status", emoji="🔄", style="primary")],
            [ibtn("Preview Feed (Blurred)", "verify:preview", emoji="🔍")],
            back_to_menu_row(),
        ]
    )


def discovery_card_keyboard(
    target_user_id: str,
    *,
    is_preview: bool = False,
    photo_index: int = 0,
    photo_total: int = 1,
    is_authenticated: bool = True,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if is_preview:
        verify_cb = "verify:start" if is_authenticated else "verify:gate_start"
        rows.append(
            [
                ibtn("◀ Prev", f"disc:pass:{target_user_id}", emoji="👎"),
                ibtn("Next ▶", f"disc:pass:{target_user_id}", emoji="🔍", style="primary"),
            ]
        )
        rows.append(
            [
                ibtn("Unblur Photos & Chat (Verify Fayda)", verify_cb, emoji="🪪", style="success"),
            ]
        )
        rows.append(
            [
                ibtn("Like & Match", f"disc:like:{target_user_id}", emoji="❤️", style="primary"),
                ibtn("Photo Pack", f"disc:pack:{target_user_id}", emoji="🖼"),
            ]
        )
        rows.append(back_to_menu_row())
        return InlineKeyboardMarkup(inline_keyboard=rows)

    if photo_total > 1:
        rows.append(
            [
                ibtn("◀ Prev Photo", f"disc:photo:{photo_index - 1}", emoji="🔄"),
                ibtn(
                    f"Photo Pack ({photo_total})",
                    f"disc:pack:{target_user_id}",
                    emoji="🖼",
                    style="primary",
                ),
                ibtn("Next Photo ▶", f"disc:photo:{photo_index + 1}", emoji="🔄"),
            ]
        )
    else:
        rows.append(
            [
                ibtn(
                    "Profile Article & Photo",
                    f"disc:pack:{target_user_id}",
                    emoji="🖼",
                    style="primary",
                )
            ]
        )

    rows.extend(
        [
            [
                ibtn("Pass", f"disc:pass:{target_user_id}", emoji="👎", style="danger"),
                ibtn("Like", f"disc:like:{target_user_id}", emoji="❤️", style="success"),
            ],
            [
                ibtn("Report", f"safety:report:{target_user_id}", emoji="🛡"),
                ibtn("Block", f"safety:block:{target_user_id}", emoji="❌", style="danger"),
                ibtn("Refresh", "disc:refresh", emoji="🔄"),
            ],
            back_to_menu_row(),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def match_celebration_keyboard(conversation_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Open / Unlock Chat", f"chat:open:{conversation_id}", emoji="💬", style="success")],
            [ibtn("Keep Swiping", "disc:next", emoji="🔍", style="primary")],
            back_to_menu_row(),
        ]
    )


def matches_list_keyboard(matches: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for m in matches[:12]:
        name = str(m.get("matchedUserName") or m.get("firstName") or "Match")
        conv_id = str(m.get("conversationId") or "")
        match_id = str(m.get("id") or "")
        convo = m.get("conversation") if isinstance(m.get("conversation"), dict) else {}
        unlocked = bool(
            m.get("isConversationUnlocked")
            or m.get("isConversationActive")
            or convo.get("isUnlocked")
        )
        row: list[InlineKeyboardButton] = []
        if conv_id:
            row.append(
                ibtn(
                    name,
                    f"chat:open:{conv_id}",
                    emoji="💬" if unlocked else "💰",
                    style="success" if unlocked else "primary",
                )
            )
        if match_id:
            row.append(ibtn("Unmatch", f"match:unmatch:{match_id}", emoji="❌", style="danger"))
        if row:
            rows.append(row)
    rows.append([ibtn("Refresh Matches", "match:refresh", emoji="🔄", style="primary")])
    rows.append(back_to_menu_row())
    return InlineKeyboardMarkup(inline_keyboard=rows)


def conversations_list_keyboard(conversations: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for c in conversations[:12]:
        cid = str(c.get("id") or "")
        name = str(c.get("otherUserName") or "Match")
        unlocked = bool(c.get("isUnlocked")) or str(c.get("status") or "").upper() == "ACTIVE"
        rows.append(
            [
                ibtn(
                    f"{name}" + (" (Unlocked)" if unlocked else " (150 ETB)"),
                    f"chat:open:{cid}",
                    emoji="💬" if unlocked else "💰",
                    style="success" if unlocked else "primary",
                )
            ]
        )
    rows.append([ibtn("Refresh Chats", "chat:list", emoji="🔄", style="primary")])
    rows.append(back_to_menu_row())
    return InlineKeyboardMarkup(inline_keyboard=rows)


def locked_conversation_keyboard(conversation_id: str, amount_etb: float = 150.0) -> InlineKeyboardMarkup:
    """Locked chat: no pay buttons. Payment is only asked after the interest is accepted."""
    rows: list[list[InlineKeyboardButton]] = []
    rows.append([ibtn("Check Unlock Status", f"chat:open:{conversation_id}", emoji="🔄")])
    rows.append(
        [
            ibtn("Back to Chats", "chat:list", emoji="💬"),
            ibtn("Home Hub", "nav:menu", emoji="🌟", style="primary"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def manual_accounts_keyboard(accounts: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for acc in accounts[:4]:
        bank = str(acc.get("bank") or "Account").split("(")[0].strip()
        num = str(acc.get("accountNumber") or "")
        if num:
            rows.append([ibtn(f"Copy {bank}: {num}", copy_text=num, emoji="🏦", style="primary")])
    rows.append([ibtn("Cancel", "nav:chats", emoji="❌", style="danger")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def active_chat_keyboard(conversation_id: str, other_user_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Refresh", f"chat:open:{conversation_id}", emoji="🔄", style="primary"),
                ibtn("Exit Chat", "chat:exit", emoji="👋"),
            ],
            [
                ibtn("Report", f"safety:report:{other_user_id}:{conversation_id}", emoji="🛡"),
                ibtn("Block", f"safety:block:{other_user_id}", emoji="❌", style="danger"),
            ],
        ]
    )


_POST_CAT_AM: dict[str, str] = {
    "All": "ሁሉም",
    "Date Idea": "የቀጠሮ ሀሳብ",
    "Deep Thought": "ጥልቅ ሀሳብ",
    "Coffee & Culture": "ቡናና ባህል",
    "Weekend Plan": "የእረፍት ቀን",
    "Question": "ጥያቄ",
}


def post_category_label(cat: str, lang: str = "en") -> str:
    return _POST_CAT_AM.get(cat, cat) if lang == "am" else cat


def posts_keyboard(
    post_id: str,
    is_liked: bool,
    likes_count: int,
    index: int,
    total: int,
    active_category: str,
    lang: str = "en",
    view_url: str = "",
) -> InlineKeyboardMarkup:
    is_am = lang == "am"
    rows: list[list[InlineKeyboardButton]] = []
    if post_id != "none":
        like_label = f"ወደድኩት ({likes_count})" if is_am else f"Like ({likes_count})"
        nav_row: list[InlineKeyboardButton] = []
        if index > 0:
            nav_row.append(ibtn("◀ ቀዳሚ" if is_am else "◀ Prev", f"post:nav:{index - 1}", style="primary"))
        nav_row.append(
            ibtn(
                like_label,
                f"post:like:{post_id}:{index}",
                emoji="❤️" if is_liked else "💖",
                style="danger" if is_liked else "success",
            )
        )
        if index + 1 < total:
            nav_row.append(ibtn("ቀጣይ ▶" if is_am else "Next ▶", f"post:nav:{index + 1}", style="primary"))
        rows.append(nav_row)

    filter_rows: list[list[InlineKeyboardButton]] = []
    cats = ["All", *POST_CATEGORIES]
    for i in range(0, len(cats), 3):
        filter_rows.append(
            [
                ibtn(
                    post_category_label(c, lang),
                    f"post:cat:{c}",
                    emoji="✅" if c == active_category else None,
                    style="primary" if c == active_category else None,
                )
                for c in cats[i : i + 3]
            ]
        )

    view_btn = (
        ibtn("ልጥፎችን እይ" if is_am else "View Posts", url=view_url, emoji="👀", style="primary")
        if view_url
        else ibtn("ልጥፎችን እይ" if is_am else "View Posts", "post:view", emoji="👀", style="primary")
    )
    rows.append([
        view_btn,
        ibtn("አዲስ ልጥፍ ፍጠር" if is_am else "Create New Post", "post:create", emoji="➕", style="success"),
    ])
    rows.extend(filter_rows)
    rows.append(back_to_menu_row(lang))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def post_category_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    rows = [
        [
            ibtn(
                post_category_label(c, lang),
                f"post_new:cat:{c}",
                emoji=POST_CATEGORY_ICONS.get(c, "💡"),
                style="primary",
            )
        ]
        for c in POST_CATEGORIES
    ]
    rows.append([ibtn("ሰርዝ" if lang == "am" else "Cancel", "nav:posts", emoji="❌", style="danger")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def post_photo_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    rows = [
        [ibtn(p["label"], f"post_new:preset:{p['id']}")]
        for p in PHOTO_PRESETS
    ]
    rows.append([ibtn("ያለ ፎቶ ለጥፍ" if lang == "am" else "Publish Without Photo", "post_new:publish", emoji="🔥", style="success")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_actions_keyboard(is_verified: bool = False) -> InlineKeyboardMarkup:
    edit_label = "Edit Bio & Goal" if is_verified else "Edit Profile"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(edit_label, "ob:edit_profile", emoji="✏️", style="primary"),
                ibtn("Preferences", "ob:edit_prefs", emoji="🎯", style="primary"),
            ],
            [
                ibtn("Interests", "ob:edit_interests", emoji="✨", style="success"),
                ibtn("Upload Photo", "ob:edit_photo", emoji="📸", style="success"),
            ],
            [ibtn("Fayda Verification", "verify:status", emoji="🪪", style="primary")],
        ]
    )


def report_reasons_keyboard(target_user_id: str, conversation_id: str = "", lang: str = "en") -> InlineKeyboardMarkup:
    is_am = lang == "am"
    am_reasons = {
        "HARASSMENT": "ትንኮሳ ወይም ተገቢ ያልሆነ ባህሪ",
        "INAPPROPRIATE_CONTENT": "ተገቢ ያልሆነ ፎቶ ወይም ይዘት",
        "SPAM": "ስፓም ወይም የንግድ ማስታወቂያ",
        "FAKE_ACCOUNT": "ሀሰተኛ መለያ ወይም ማስመሰል",
        "FAKE_PROFILE": "ሀሰተኛ መለያ ወይም ማስመሰል",
        "UNDERAGE": "ከ18 ዓመት በታች መሆን",
        "OTHER": "ሌላ የደህንነት ችግር",
    }
    rows = [
        [ibtn(am_reasons.get(code, label) if is_am else label, f"safety:reason:{code}")]
        for code, label in REPORT_REASONS.items()
    ]
    rows.append([ibtn("ሰርዝ" if is_am else "Cancel", "safety:cancel", emoji="❌", style="danger")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def notifications_keyboard(has_unread: bool, lang: str = "en") -> InlineKeyboardMarkup:
    is_am = lang == "am"
    rows: list[list[InlineKeyboardButton]] = []
    if has_unread:
        rows.append([ibtn("ሁሉንም ተነብቧል በል" if is_am else "Mark All Read", "notif:read_all", emoji="✅", style="success")])
    rows.append([ibtn("ማሳወቂያዎችን አድስ" if is_am else "Refresh Alerts", "notif:refresh", emoji="🔄", style="primary")])
    rows.append([ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def settings_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    is_am = lang == "am"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("ማንነት ማረጋገጫ" if is_am else "Identity Verification", "verify:status", emoji="🪪", style="success"),
                ibtn("የታገዱ ሰዎች" if is_am else "Blocked Users", "settings:blocks", emoji="🛡", style="primary"),
            ],
            [
                ibtn("ግላዊነትና ውሎች" if is_am else "Privacy & Terms", "settings:legal", emoji="📖"),
                ibtn("ውጣ" if is_am else "Log Out", "auth:logout_confirm", emoji="👋", style="primary"),
            ],
            [
                ibtn("መለያ ሰርዝ (ውጣ)" if is_am else "Unregister Me (Leave App)", "acc:delete_prompt", emoji="🚪", style="danger"),
            ],
            [ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary")],
        ]
    )


# =============================================================================
# PROJECT SPECIFICATION KEYBOARDS
# =============================================================================


def spec_discovery_card_keyboard(
    target_user_id: str,
    has_private_photos: bool = False,
    has_photo_permission: bool = False,
) -> InlineKeyboardMarkup:
    """Action bar for profile card specified in Section 6."""
    rows: list[list[InlineKeyboardButton]] = [
        [
            ibtn("Interested", f"conn:req:{target_user_id}", emoji="❤️", style="primary"),
            ibtn("View Details", f"disc:details:{target_user_id}", emoji="👤"),
        ]
    ]
    if has_private_photos and not has_photo_permission:
        rows.append(
            [ibtn("Request Permission to View Photos", f"photo_perm:req:{target_user_id}", emoji="🔒")]
        )
    rows.append(
        [
            ibtn("Next Profile", "disc:next", emoji="➡️", style="primary"),
            ibtn("Report", f"safety:report:{target_user_id}", emoji="🚩", style="danger"),
        ]
    )
    rows.append(back_to_menu_row())
    return InlineKeyboardMarkup(inline_keyboard=rows)


def connection_request_recipient_keyboard(
    request_id: str,
    sender_id: str,
    *,
    sender_tg_id: int = 0,
    lang: str = "en",
) -> InlineKeyboardMarkup:
    """Buttons presented to recipient when receiving interest (Section 7, Step 1)."""
    suffix = f":{sender_tg_id}" if sender_tg_id else ""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(tr_label("View Profile", lang), f"conn:view:{request_id}{suffix}", emoji="👤", style="primary"),
                ibtn(tr_label("Accept", lang), f"conn:accept:{request_id}{suffix}", emoji="✅", style="success"),
            ],
            [
                ibtn(tr_label("Decline", lang), f"conn:decline:{request_id}{suffix}", emoji="❌", style="danger"),
                ibtn(tr_label("Block", lang), f"conn:blockuser:{sender_id}", emoji="🚫", style="danger"),
            ],
        ]
    )


def credit_button(request_id: str, credits: int, lang: str = "en") -> InlineKeyboardButton:
    label = (
        f"ነፃ ክሬዲት ይጠቀሙ ({credits} ቀርቷል)" if lang == "am" else f"Use free credit ({credits} left)"
    )
    return ibtn(label, f"conn:paycredit:{request_id}", emoji="🎟", style="success")


def connection_payment_keyboard(request_id: str, *, lang: str = "en", credits: int = 0) -> InlineKeyboardMarkup:
    """Payment buttons presented to requester once accepted (Section 7, Step 3 & 4)."""
    rows = []
    if credits > 0:
        rows.append([credit_button(request_id, credits, lang)])
    rows += [
        [ibtn(tr_label("Continue to Payment", lang), f"conn:pay:{request_id}", emoji="💳", style="success")],
        [ibtn(tr_label("Cancel", lang), f"conn:cancel_pay:{request_id}", emoji="❌", style="danger")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def photo_permission_ask_keyboard(owner_id: str) -> InlineKeyboardMarkup:
    """Button to request permission to view private photographs (Section 8)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Request Permission to View Photos", f"photo_perm:req:{owner_id}", emoji="🔒", style="primary")]
        ]
    )


def photo_permission_respond_keyboard(permission_id: str) -> InlineKeyboardMarkup:
    """Buttons sent to photo owner to allow or decline permission (Section 8)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Allow", f"photo_perm:grant:{permission_id}", emoji="✅", style="success"),
                ibtn("Decline", f"photo_perm:decline:{permission_id}", emoji="❌", style="danger"),
            ]
        ]
    )


def photo_privacy_toggle_keyboard(current_visibility: str = "PUBLIC") -> InlineKeyboardMarkup:
    """Toggle between Public and Private photos (Section 5)."""
    is_pub = current_visibility.upper() == "PUBLIC"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(
                    f"{'✅ ' if is_pub else ''}Public Photos",
                    "photo_privacy:set:PUBLIC",
                    emoji="🌐",
                    style="primary" if is_pub else None,
                ),
                ibtn(
                    f"{'✅ ' if not is_pub else ''}Private Photos",
                    "photo_privacy:set:PRIVATE",
                    emoji="🔒",
                    style="primary" if not is_pub else None,
                ),
            ],
            back_to_menu_row(),
        ]
    )


def my_account_keyboard(is_verified: bool = False, photo_privacy: str = "PUBLIC") -> InlineKeyboardMarkup:
    """The 13 account management options defined in Section 10."""
    privacy_label = "Private" if photo_privacy.upper() == "PRIVATE" else "Public"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("View My Profile", "acc:view_profile", emoji="👤", style="primary"),
                ibtn("Edit My Profile", "acc:edit_profile", emoji="✏️"),
            ],
            [
                ibtn("Manage Photos", "acc:manage_photos", emoji="📸"),
                ibtn(f"Photo Privacy ({privacy_label})", "acc:photo_privacy", emoji="🔒"),
            ],
            [
                ibtn("Update Preferences", "acc:preferences", emoji="⚙️"),
                ibtn("My Interests", "acc:interests", emoji="🎯"),
            ],
            [
                ibtn("Incoming Requests", "acc:incoming_requests", emoji="📥", style="primary"),
                ibtn("Sent Requests", "acc:sent_requests", emoji="📤"),
            ],
            [
                ibtn("My Connections", "acc:connections", emoji="💖", style="success"),
                ibtn("Payment History", "acc:payments", emoji="💳"),
            ],
            [
                ibtn("Privacy Settings", "acc:privacy", emoji="🛡"),
                ibtn("Blocked Users", "settings:blocks", emoji="🚫"),
            ],
            [
                ibtn("Unregister Me (Delete Account)", "acc:delete_prompt", emoji="🚪", style="danger"),
            ],
            back_to_menu_row(),
        ]
    )


_INCOMPLETE_BTN_AM: dict[str, str] = {
    "identity": "1. ፋይዳ ያረጋግጡ 🪪",
    "goal": "2. የመገለጫ ዝርዝር 📝",
    "bio": "3. መግለጫ ይጻፉ ✏️",
    "interests": "4. ፍላጎቶችን ይምረጡ ✨",
    "photo": "5. ፎቶ ይጫኑ 📸",
}


def profile_incomplete_keyboard(completeness: dict[str, Any], lang: str = "en") -> InlineKeyboardMarkup:
    """Buttons allowing the user to complete whichever items are missing to reach 100%."""
    is_am = lang == "am"
    rows: list[list[InlineKeyboardButton]] = []
    missing = completeness.get("missing", [])

    action_btns: list[InlineKeyboardButton] = []
    for it in missing:
        cb = it.get("action_cb")
        lbl = _INCOMPLETE_BTN_AM.get(str(it.get("key") or ""), it.get("action_label")) if is_am else it.get("action_label")
        if cb and lbl:
            action_btns.append(ibtn(lbl, cb, style="primary"))

    for i in range(0, len(action_btns), 2):
        rows.append(action_btns[i : i + 2])

    rows.append([
        ibtn("መገለጫዬን እይ" if is_am else "View My Profile", "nav:profile", emoji="👤"),
        ibtn(tr_label("Home", lang), "flow:home" if is_am else "nav:menu", emoji="🏠"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ---------------------------------------------------------------------------
# Brand-New Flowchart Keyboards (using template ibtn + custom emojis + styles)
# ---------------------------------------------------------------------------

def flow_language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(LANGUAGES["en"], "flow:lang:en", style="primary"),
                ibtn(LANGUAGES["am"], "flow:lang:am", style="success"),
            ]
        ]
    )


def flow_explore_keyboard(
    idx: int,
    total: int,
    *,
    onboarding_mode: bool = False,
    viewer_verified: bool = False,
    target_user_id: str = "",
    is_private_locked: bool = False,
    lang: str = "en",
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    nav_row: list[InlineKeyboardButton] = []
    if total > 1:
        nav_row.append(ibtn(tr_label("⬅️ Prev", lang), "flow:exp:prev"))
        nav_row.append(ibtn(f"{idx + 1}/{total}", "flow:noop"))
        nav_row.append(ibtn(tr_label("Next ➡️", lang), "flow:exp:next"))
        rows.append(nav_row)

    if onboarding_mode:
        rows.append([
            ibtn(tr_label("Verify with Fayda", lang), "flow:step:verify", emoji="🪪", style="success"),
            ibtn(tr_label("Continue Unverified", lang), "flow:skip:verify"),
        ])
    else:
        if not viewer_verified:
            rows.append([ibtn(tr_label("Verify with Fayda", lang), "flow:step:verify", emoji="🪪", style="success")])
        elif target_user_id:
            if is_private_locked:
                rows.append([
                    ibtn(
                        tr_label("Request Photo Permission", lang),
                        f"flow:photo_perm:req:{target_user_id}",
                        emoji="🔒",
                        style="primary",
                    )
                ])
            rows.append([ibtn(tr_label("Send Interest", lang), f"flow:like:{target_user_id}", emoji="💖", style="primary")])
        rows.append([
            ibtn(tr_label("Matches (Top 5)", lang), "flow:matches", emoji="💘"),
            ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary"),
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def flow_verify_keyboard(onboarding_mode: bool = True, lang: str = "en") -> InlineKeyboardMarkup:
    if onboarding_mode:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn(tr_label("Continue Unverified", lang), "flow:skip:verify")],
                [ibtn(tr_label("Back to Explore", lang), "flow:explore_onboarding", emoji="🔍")],
            ]
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[[ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary")]]
    )


def flow_profile_photo_keyboard(
    onboarding_mode: bool = True,
    has_photo: bool = False,
    lang: str = "en",
) -> Optional[InlineKeyboardMarkup]:
    rows: list[list[InlineKeyboardButton]] = []
    if has_photo:
        rows.append([ibtn(tr_label("Keep Current Photo ➡️", lang), "flow:photo:keep", style="primary")])
    if not onboarding_mode:
        rows.append([ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def flow_photo_privacy_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Choose whether uploaded profile photo is Public or Private (spoiler locked)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn(tr_label("🌐 Public (Visible)", lang), "flow:photo:vis:PUBLIC", style="success")],
            [ibtn(tr_label("🔒 Private (Spoiler Locked)", lang), "flow:photo:vis:PRIVATE", style="primary")],
        ]
    )


def flow_photo_permission_respond_keyboard(
    perm_id: str,
    requester_tg_id: int = 0,
    lang: str = "en",
) -> InlineKeyboardMarkup:
    """Buttons sent to photo owner to allow or decline private photo viewing."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(tr_label("Allow Photo", lang), f"flow:photo_perm:grant:{perm_id}:{requester_tg_id}", emoji="✅", style="success"),
                ibtn(tr_label("Decline Photo", lang), f"flow:photo_perm:decline:{perm_id}:{requester_tg_id}", emoji="❌", style="danger"),
            ]
        ]
    )


def flow_name_keyboard(tg_first_name: str = "", lang: str = "en") -> Optional[InlineKeyboardMarkup]:
    rows: list[list[InlineKeyboardButton]] = []
    clean = tg_first_name.strip()
    if clean:
        lbl = f'"{clean[:24]}" ይጠቀሙ' if lang == "am" else f'Use "{clean[:24]}"'
        rows.append([ibtn(lbl, "flow:prof:name_tg", emoji="👤", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def flow_age_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(AGE_QUICK_CHOICES), 4):
        rows.append([ibtn(str(a), f"flow:prof:age:{a}") for a in AGE_QUICK_CHOICES[i : i + 4]])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def flow_gender_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(tr_label("👨 Male", lang), "flow:prof:gender:Male", style="primary"),
                ibtn(tr_label("👩 Female", lang), "flow:prof:gender:Female", style="success"),
            ],
        ]
    )


def flow_religion_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(RELIGIONS), 2):
        rows.append([ibtn(tr_label(r, lang), f"flow:prof:religion:{r}") for r in RELIGIONS[i : i + 2]])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def flow_work_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(tr_label("🎓 Student", lang), "flow:prof:work:Student", style="primary"),
                ibtn(tr_label("💼 Has work (Job)", lang), "flow:prof:work:Has work", style="success"),
            ],
            [
                ibtn(tr_label("🏠 No work", lang), "flow:prof:work:No work"),
                ibtn(tr_label("Custom Work", lang), "flow:prof:job_custom", emoji="✏️", style="primary"),
            ],
        ]
    )


def flow_job_name_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    presets = ("Engineer", "Teacher", "Doctor", "Business", "Designer", "Developer")
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(presets), 2):
        rows.append([ibtn(tr_label(j, lang), f"flow:prof:job:{j}") for j in presets[i : i + 2]])
    rows.append([
        ibtn(tr_label("Custom Job", lang), "flow:prof:job_custom", emoji="✏️", style="primary"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def flow_salary_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(SALARY_PRESETS), 2):
        rows.append([ibtn(lbl, f"flow:prof:salary:{val}") for lbl, val in SALARY_PRESETS[i : i + 2]])
    rows.append([
        ibtn(tr_label("Custom Amount", lang), "flow:prof:salary_custom", emoji="✏️", style="primary"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def flow_location_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(LOCATIONS), 3):
        rows.append([ibtn(tr_label(loc, lang), f"flow:prof:loc:{loc}") for loc in LOCATIONS[i : i + 3]])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def flow_skin_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(SKIN_TONES), 2):
        rows.append([ibtn(tr_label(s, lang), f"flow:prof:skin:{s}") for s in SKIN_TONES[i : i + 2]])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def flow_height_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(HEIGHT_PRESETS), 4):
        unit = "ሜ" if lang == "am" else "m"
        rows.append([ibtn(f"{h:.1f}{unit}", f"flow:prof:height:{h}") for h in HEIGHT_PRESETS[i : i + 4]])
    rows.append([
        ibtn(tr_label("Custom Height", lang), "flow:prof:height_custom", emoji="✏️", style="primary"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def flow_body_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn(tr_label(b, lang), f"flow:prof:body:{b}") for b in BODY_TYPES],
        ]
    )


def flow_goal_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(FLOW_GOALS), 2):
        rows.append([ibtn(tr_label(g, lang), f"flow:prof:goal:{g}", emoji="🎯") for g in FLOW_GOALS[i : i + 2]])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def pref_skip_button(step: str, lang: str = "en") -> InlineKeyboardButton:
    """Skip a partner-preference question (no filter for that type)."""
    return ibtn(tr_label("Skip ⏭", lang), f"flow:pref:skip:{step}")


def flow_pref_age_keyboard(selected: str = "", lang: str = "en") -> InlineKeyboardMarkup:
    """Partner age range: pick one, or Skip."""
    buttons = [
        ibtn(
            f"{'✅ ' if selected == opt else ''}{tr_label(opt, lang)}",
            f"flow:pref:age:{opt}",
            style="success" if selected == opt else None,
        )
        for opt in PREF_AGE_OPTIONS
    ]
    rows = [buttons[i : i + 3] for i in range(0, len(buttons), 3)]
    rows.append([pref_skip_button("age", lang)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


_PREF_PREV: dict[str, str] = {
    "flow:pref:loc": "pref_age",
    "flow:pref:rel": "pref_location",
    "flow:pref:goal": "pref_religion",
    "flow:pref:edu": "pref_goal",
}


def _build_multi_pref_keyboard(
    options: tuple[str, ...],
    selected: set[str],
    prefix: str,
    next_cb: str,
    *,
    cols: int = 2,
    next_label: str = "Next ➡️",
    extra_rows: list[list[InlineKeyboardButton]] | None = None,
    lang: str = "en",
    am_overrides: dict[str, str] | None = None,
    skip_step: str | None = None,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(options), cols):
        row: list[InlineKeyboardButton] = []
        for idx, opt in enumerate(options[i : i + cols], start=i):
            is_sel = opt in selected
            row.append(
                ibtn(
                    f"{'✅ ' if is_sel else ''}{(am_overrides or {}).get(opt) if lang == 'am' and opt in (am_overrides or {}) else tr_label(opt, lang)}",
                    f"{prefix}:{idx}",
                    style="success" if is_sel else None,
                )
            )
        rows.append(row)
    if extra_rows:
        rows.extend(extra_rows)
    prev = _PREF_PREV.get(prefix)
    if prev:
        rows.append([back_button(prev)])
    last = [ibtn(tr_label(next_label, lang), next_cb, style="primary")]
    if skip_step:
        last.insert(0, pref_skip_button(skip_step, lang))
    rows.append(last)
    return InlineKeyboardMarkup(inline_keyboard=rows)


# Amharic wording for partner-facing options depends on the user's own gender:
# a man is looking for a woman (feminine forms), a woman for a man (masculine forms).
_AM_PARTNER_FEMALE: dict[str, str] = {
    "Taller than me": "ከኔ የምትረዝም",
    "Shorter than me": "ከኔ የምታጥር",
    "Not virgin": "ድንግል ያልሆነች",
    "Divorced": "የተፋታች",
    "Have baby": "ልጅ ያላት",
    "Has work": "ስራ ያላት",
    "No work": "ስራ የሌላት",
    "Student": "ተማሪ የሆነች",
}
_AM_PARTNER_MALE: dict[str, str] = {
    "Taller than me": "ከኔ የሚረዝም",
    "Shorter than me": "ከኔ የሚያጥር",
    "Not virgin": "ድንግል ያልሆነ",
    "Divorced": "የተፋታ",
    "Have baby": "ልጅ ያለው",
    "Has work": "ስራ ያለው",
    "No work": "ስራ የሌለው",
    "Student": "ተማሪ የሆነ",
}


def _partner_overrides(user_gender: str | None) -> dict[str, str] | None:
    """Gender-aware Amharic labels: men see female-partner forms, women see male-partner forms."""
    g = str(user_gender or "").strip().lower()
    if g == "male":
        return _AM_PARTNER_FEMALE
    if g == "female":
        return _AM_PARTNER_MALE
    return None  # unknown/other: keep the neutral labels from AM_LABELS


def flow_pref_physical_keyboard(
    selected: set[str], lang: str = "en", user_gender: str | None = None
) -> InlineKeyboardMarkup:
    return _build_multi_pref_keyboard(
        PREF_PHYSICAL_OPTIONS,
        selected,
        "flow:pref:phys",
        "flow:pref:phys_next",
        cols=2,
        lang=lang,
        skip_step="physical",
        am_overrides=_partner_overrides(user_gender),
    )


def flow_pref_work_money_keyboard(
    selected: set[str], lang: str = "en", user_gender: str | None = None
) -> InlineKeyboardMarkup:
    return _build_multi_pref_keyboard(
        PREF_WORK_MONEY_OPTIONS,
        selected,
        "flow:pref:work",
        "flow:pref:work_next",
        cols=2,
        lang=lang,
        skip_step="work",
        am_overrides=_partner_overrides(user_gender),
    )


def flow_pref_location_keyboard(selected: set[str], lang: str = "en") -> InlineKeyboardMarkup:
    return _build_multi_pref_keyboard(
        PREF_LOCATION_OPTIONS,
        selected,
        "flow:pref:loc",
        "flow:pref:loc_next",
        cols=3,
        lang=lang,
        skip_step="location",
    )


def flow_pref_goal_keyboard(selected: set[str], lang: str = "en") -> InlineKeyboardMarkup:
    return _build_multi_pref_keyboard(
        PREF_GOAL_OPTIONS,
        selected,
        "flow:pref:goal",
        "flow:pref:goal_next",
        cols=2,
        lang=lang,
        skip_step="goal",
    )


def flow_pref_religion_keyboard(selected: set[str], lang: str = "en") -> InlineKeyboardMarkup:
    return _build_multi_pref_keyboard(
        PREF_RELIGION_OPTIONS,
        selected,
        "flow:pref:rel",
        "flow:pref:rel_next",
        cols=2,
        lang=lang,
        skip_step="religion",
    )


def flow_pref_sensitive_keyboard(
    selected: set[str], lang: str = "en", user_gender: str | None = None
) -> InlineKeyboardMarkup:
    return _build_multi_pref_keyboard(
        PREF_SENSITIVE_OPTIONS,
        selected,
        "flow:pref:sens",
        "flow:pref:sens_next",
        cols=2,
        next_label="Done ✅",
        lang=lang,
        skip_step="sensitive",
        am_overrides=_partner_overrides(user_gender),
    )


def flow_pref_education_keyboard(selected: set[str], lang: str = "en") -> InlineKeyboardMarkup:
    return _build_multi_pref_keyboard(
        PREF_EDUCATION_OPTIONS,
        selected,
        "flow:pref:edu",
        "flow:pref:done",
        cols=2,
        next_label="Done ✅",
        lang=lang,
        skip_step="education",
    )


def flow_education_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Your own education level (optional)."""
    rows = [
        [ibtn(tr_label(e, lang), f"flow:prof:edu:{i}", emoji="🎓") for i, e in enumerate(EDUCATION_LEVELS[j : j + 2], start=j)]
        for j in range(0, len(EDUCATION_LEVELS), 2)
    ]
    rows.append([ibtn(tr_label("Skip ⏭", lang), "flow:prof:edu:skip")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def edit_profile_menu_keyboard(lang: str = "en", *, age_locked: bool = False) -> InlineKeyboardMarkup:
    """Edit Profile: one button per field; each edits only that field."""
    age_label = tr_label("Age", lang) + (" 🔒" if age_locked else "")
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(tr_label("Photo", lang), "flow:ed:photo", emoji="📸"),
                ibtn(tr_label("Bio", lang), "flow:ed:bio", emoji="📝"),
            ],
            [
                ibtn(age_label, "flow:ed:age", emoji="🎂"),
                ibtn(tr_label("City", lang), "flow:ed:city", emoji="📍"),
            ],
            [
                ibtn(tr_label("Education", lang), "flow:ed:edu", emoji="🎓"),
                ibtn(tr_label("Preferences", lang), "flow:ed:prefs", emoji="💞", style="primary"),
            ],
            [ibtn(tr_label("Home", lang), "flow:home", emoji="🏠")],
        ]
    )


EDIT_PREF_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("age", "Age range", "🎂"),
    ("location", "Location", "📍"),
    ("religion", "Religion", "⛪"),
    ("goal", "Relationship goal", "🎯"),
    ("education", "Education", "🎓"),
    ("physical", "Physical", "📏"),
    ("work", "Work & money", "💼"),
    ("sensitive", "Background", "✨"),
)


def edit_prefs_menu_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Preferences sub-menu: one button per preference."""
    buttons = [ibtn(tr_label(label, lang), f"flow:ed:pref:{step}", emoji=emoji) for step, label, emoji in EDIT_PREF_FIELDS]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append([ibtn(tr_label("Back", lang), "flow:edit_profile", emoji="⬅️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def flow_terms_keyboard(show_agree: bool = True, lang: str = "en") -> InlineKeyboardMarkup:
    if show_agree:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    ibtn(tr_label("Agree & Continue", lang), "flow:terms:agree", emoji="✅", style="success"),
                    ibtn(tr_label("Disagree (Home)", lang), "flow:terms:disagree", emoji="❌", style="danger"),
                ]
            ]
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[[ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary")]]
    )


def flow_bio_keyboard(has_bio: bool = False, lang: str = "en") -> Optional[InlineKeyboardMarkup]:
    if has_bio:
        return InlineKeyboardMarkup(
            inline_keyboard=[[ibtn(tr_label("Keep Current & Next ➡️", lang), "flow:bio:next", style="primary")]]
        )
    return None


def flow_main_menu_keyboard(
    is_verified: bool = False,
    lang: str = "en",
    explore_url: str = "",
    game_url: str = "",
) -> InlineKeyboardMarkup:
    """The one main menu every screen returns to."""
    verify_btn = (
        ibtn(tr_label("Verified", lang), "verify:status", emoji="✅", style="success")
        if is_verified
        else ibtn(tr_label("Verify Now", lang), "flow:step:verify", emoji="🪪", style="danger")
    )
    # With a page URL, አጋር ፈልግ opens the Instant View straight away (a URL button);
    # without one it falls back to the callback, which builds the page first.
    explore_btn = (
        ibtn(tr_label("Explore", lang), url=explore_url, emoji="🔍", style="primary")
        if explore_url
        else ibtn(tr_label("Explore", lang), "flow:explore", emoji="🔍", style="primary")
    )
    # Open the dating game Mini App directly on tap when configured (no second step).
    games_btn = (
        ibtn(tr_label("Dating Games", lang), emoji="🎮", web_app=WebAppInfo(url=game_url))
        if game_url.startswith("https://")
        else ibtn(tr_label("Dating Games", lang), "nav:games", emoji="🎮")
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(tr_label("Matches (Top 5)", lang), "flow:matches", emoji="💘", style="primary"),
                explore_btn,
            ],
            [
                ibtn(tr_label("Connections", lang), "nav:chats", emoji="🤝", style="success"),
                ibtn(tr_label("Notifications", lang), "nav:notifications", emoji="🔔"),
            ],
            [
                ibtn(tr_label("Posts & Ideas", lang), "nav:posts", emoji="💡"),
                games_btn,
            ],
            [
                ibtn(tr_label("Edit Profile", lang), "flow:edit_profile", emoji="✏️"),
                ibtn(tr_label("Settings", lang), "flow:settings", emoji="⚙️"),
            ],
            [verify_btn, ibtn(tr_label("Wallet", lang), "wallet:open", emoji="🪙")],
        ]
    )


def flow_settings_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Settings submenu: help, terms, language, privacy & safety, delete account."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(tr_label("Help", lang), "flow:help", emoji="❓"),
                ibtn(tr_label("Terms", lang), "flow:terms_view", emoji="📜"),
            ],
            [ibtn(tr_label("Language", lang), "flow:lang_menu", emoji="🌐")],
            [ibtn(tr_label("Privacy & Safety", lang), "nav:settings", emoji="🛡")],
            [ibtn(tr_label("Delete Account", lang), "flow:delete_prompt", emoji="🗑", style="danger")],
            [ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary")],
        ]
    )


def home_button_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """A single 🏠 Home button back to the main menu."""
    return InlineKeyboardMarkup(
        inline_keyboard=[[ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary")]]
    )


def flow_delete_confirm_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn(tr_label("Yes, Delete My Account", lang), "flow:delete_confirm", emoji="🗑", style="danger")],
            [ibtn(tr_label("Cancel", lang), "flow:home", emoji="🏠", style="primary")],
        ]
    )


def flow_matches_keyboard(
    idx: int,
    total: int,
    *,
    viewer_verified: bool = False,
    target_user_id: str = "",
    is_private_locked: bool = False,
    lang: str = "en",
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if total > 1:
        rows.append([
            ibtn(tr_label("⬅️ Prev", lang), "flow:match:prev"),
            ibtn(f"{idx + 1}/{total}", "flow:noop"),
            ibtn(tr_label("Next ➡️", lang), "flow:match:next"),
        ])
    if not viewer_verified:
        rows.append([ibtn(tr_label("Verify with Fayda", lang), "flow:step:verify", emoji="🪪", style="success")])
    elif target_user_id:
        if is_private_locked:
            rows.append([
                ibtn(
                    tr_label("Request Photo Permission", lang),
                    f"flow:photo_perm:req:{target_user_id}",
                    emoji="🔒",
                    style="primary",
                )
            ])
        rows.append([ibtn(tr_label("Send Interest", lang), f"flow:like:{target_user_id}", emoji="💖", style="primary")])
    rows.append([
        ibtn(tr_label("Explore", lang), "flow:explore", emoji="🔍"),
        ibtn(tr_label("Home", lang), "flow:home", emoji="🏠", style="primary"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)





CONTACT_SKIP_LABELS = ("⏭ Skip for now", "⏭ ለአሁን እለፍ")


def flow_share_contact_keyboard(lang: str = "en") -> ReplyKeyboardMarkup:
    """Reply keyboard with Telegram's native Share Contact button."""
    share = "📲 ስልክ ቁጥሬን አጋራ" if lang == "am" else "📲 Share my phone number"
    skip = CONTACT_SKIP_LABELS[1] if lang == "am" else CONTACT_SKIP_LABELS[0]
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=share, request_contact=True)], [KeyboardButton(text=skip)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
