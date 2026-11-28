"""Reply and inline keyboard builders for all Telegram bot screens."""

from __future__ import annotations

from typing import Any

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from .constants import (
    ETHIOPIAN_CITIES,
    GENDERS,
    MENU_ALERTS,
    MENU_CHATS,
    MENU_DISCOVER,
    MENU_MATCHES,
    MENU_POSTS,
    MENU_PROFILE,
    MENU_SETTINGS,
    MENU_VERIFY,
    PAYMENT_PROVIDERS,
    PHOTO_PRESETS,
    POST_CATEGORIES,
    POST_CATEGORY_ICONS,
    PREFERRED_GENDERS,
    RELATIONSHIP_GOALS,
    REPORT_REASONS,
)


def main_menu_keyboard(is_verified: bool = True) -> ReplyKeyboardMarkup:
    """Persistent bottom navigation keyboard replacing Flutter's bottom nav shell."""
    rows = [
        [KeyboardButton(text=MENU_DISCOVER), KeyboardButton(text=MENU_POSTS)],
        [KeyboardButton(text=MENU_MATCHES), KeyboardButton(text=MENU_CHATS)],
        [KeyboardButton(text=MENU_PROFILE), KeyboardButton(text=MENU_ALERTS)],
    ]
    if is_verified:
        rows.append([KeyboardButton(text=MENU_SETTINGS)])
    else:
        rows.append([KeyboardButton(text=MENU_VERIFY), KeyboardButton(text=MENU_SETTINGS)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def auth_welcome_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📱 Get Started with Phone", callback_data="auth:start")]
        ]
    )


def share_phone_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📲 Share My Phone Number", request_contact=True)],
            [KeyboardButton(text="❌ Cancel")],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def gender_keyboard(prefix: str = "ob_gender", include_any: bool = False) -> InlineKeyboardMarkup:
    source = PREFERRED_GENDERS if include_any else GENDERS
    buttons = [
        InlineKeyboardButton(text=label, callback_data=f"{prefix}:{code}")
        for code, label in source.items()
    ]
    return InlineKeyboardMarkup(inline_keyboard=[buttons])


def city_keyboard(prefix: str = "ob_city") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for idx in range(0, len(ETHIOPIAN_CITIES), 3):
        chunk = ETHIOPIAN_CITIES[idx : idx + 3]
        rows.append(
            [InlineKeyboardButton(text=c, callback_data=f"{prefix}:{c}") for c in chunk]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def relationship_goal_keyboard(prefix: str = "ob_goal") -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=label, callback_data=f"{prefix}:{code}")]
        for code, label in RELATIONSHIP_GOALS.items()
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def interests_keyboard(
    available: list[dict[str, str]],
    selected_ids: set[str],
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for idx in range(0, len(available), 2):
        row: list[InlineKeyboardButton] = []
        for item in available[idx : idx + 2]:
            iid = str(item["id"])
            prefix = "✅ " if iid in selected_ids else ""
            row.append(
                InlineKeyboardButton(
                    text=f"{prefix}{item['name']}",
                    callback_data=f"ob_int:toggle:{iid}",
                )
            )
        rows.append(row)
    count = len(selected_ids)
    done_text = f"Continue ({count} selected ✓)" if count >= 3 else f"Select at least 3 ({count}/3)"
    rows.append([InlineKeyboardButton(text=done_text, callback_data="ob_int:done")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def onboarding_photo_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⏭ Skip / Finish Setup", callback_data="ob_photo:done")]
        ]
    )


def verification_prompt_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🪪 Start Fayda Verification", callback_data="verify:start")],
            [InlineKeyboardButton(text="🔄 Check Status", callback_data="verify:status")],
            [InlineKeyboardButton(text="👀 Preview Feed (Unverified)", callback_data="verify:preview")],
        ]
    )


def discovery_card_keyboard(
    target_user_id: str,
    is_preview: bool = False,
) -> InlineKeyboardMarkup:
    if is_preview:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🪪 Verify with Fayda to Unlock", callback_data="verify:start")],
                [InlineKeyboardButton(text="➡️ Next Preview", callback_data=f"disc:pass:{target_user_id}")],
            ]
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="👎 Pass", callback_data=f"disc:pass:{target_user_id}"),
                InlineKeyboardButton(text="❤️ Like", callback_data=f"disc:like:{target_user_id}"),
            ],
            [
                InlineKeyboardButton(text="🛡 Report", callback_data=f"safety:report:{target_user_id}"),
                InlineKeyboardButton(text="🚫 Block", callback_data=f"safety:block:{target_user_id}"),
                InlineKeyboardButton(text="🔄 Refresh", callback_data="disc:refresh"),
            ],
        ]
    )


def match_celebration_keyboard(conversation_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💬 Open / Unlock Chat", callback_data=f"chat:open:{conversation_id}")],
            [InlineKeyboardButton(text="🔍 Keep Discovering", callback_data="disc:next")],
        ]
    )


def matches_list_keyboard(matches: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for m in matches[:15]:
        name = str(m.get("matchedUserName") or m.get("firstName") or "Match")
        conv_id = str(m.get("conversationId") or "")
        match_id = str(m.get("id") or "")
        convo = m.get("conversation") if isinstance(m.get("conversation"), dict) else {}
        unlocked = bool(
            m.get("isConversationUnlocked")
            or m.get("isConversationActive")
            or convo.get("isUnlocked")
        )
        icon = "💬" if unlocked else "🔒"
        row = []
        if conv_id:
            row.append(
                InlineKeyboardButton(text=f"{icon} {name}", callback_data=f"chat:open:{conv_id}")
            )
        if match_id:
            row.append(
                InlineKeyboardButton(text="💔 Unmatch", callback_data=f"match:unmatch:{match_id}")
            )
        if row:
            rows.append(row)
    rows.append([InlineKeyboardButton(text="🔄 Refresh Matches", callback_data="match:refresh")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def conversations_list_keyboard(conversations: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for c in conversations[:15]:
        cid = str(c.get("id") or "")
        name = str(c.get("otherUserName") or "Match")
        unlocked = bool(c.get("isUnlocked")) or str(c.get("status") or "").upper() == "ACTIVE"
        icon = "💬" if unlocked else "🔒"
        rows.append([InlineKeyboardButton(text=f"{icon} {name}", callback_data=f"chat:open:{cid}")])
    rows.append([InlineKeyboardButton(text="🔄 Refresh Chats", callback_data="chat:list")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def locked_conversation_keyboard(conversation_id: str, amount_etb: float = 150.0) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"💳 Pay {amount_etb:.0f} ETB with {label}",
                callback_data=f"pay:method:{conversation_id}:{code}",
            )
        ]
        for code, label in PAYMENT_PROVIDERS.items()
    ]
    rows.append([InlineKeyboardButton(text="🔄 Check Unlock Status", callback_data=f"chat:open:{conversation_id}")])
    rows.append([InlineKeyboardButton(text="⬅️ Back to Chats", callback_data="chat:list")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def active_chat_keyboard(conversation_id: str, other_user_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔄 Refresh", callback_data=f"chat:open:{conversation_id}"),
                InlineKeyboardButton(text="🚪 Exit Chat", callback_data="chat:exit"),
            ],
            [
                InlineKeyboardButton(
                    text="🛡 Report",
                    callback_data=f"safety:report:{other_user_id}:{conversation_id}",
                ),
                InlineKeyboardButton(text="🚫 Block", callback_data=f"safety:block:{other_user_id}"),
            ],
        ]
    )


def posts_keyboard(
    post_id: str,
    is_liked: bool,
    likes_count: int,
    index: int,
    total: int,
    active_category: str,
) -> InlineKeyboardMarkup:
    like_label = f"{'❤️' if is_liked else '🤍'} Like ({likes_count})"
    nav_row: list[InlineKeyboardButton] = []
    if index > 0:
        nav_row.append(InlineKeyboardButton(text="⬅️ Prev", callback_data=f"post:nav:{index - 1}"))
    nav_row.append(InlineKeyboardButton(text=like_label, callback_data=f"post:like:{post_id}:{index}"))
    if index + 1 < total:
        nav_row.append(InlineKeyboardButton(text="Next ➡️", callback_data=f"post:nav:{index + 1}"))

    filter_rows: list[list[InlineKeyboardButton]] = []
    cats = ["All", *POST_CATEGORIES]
    for i in range(0, len(cats), 3):
        filter_rows.append(
            [
                InlineKeyboardButton(
                    text=("✓ " if c == active_category else "") + c,
                    callback_data=f"post:cat:{c}",
                )
                for c in cats[i : i + 3]
            ]
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            nav_row,
            [InlineKeyboardButton(text="➕ New Post", callback_data="post:create")],
            *filter_rows,
        ]
    )


def post_category_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"{POST_CATEGORY_ICONS.get(c, '💡')} {c}",
                callback_data=f"post_new:cat:{c}",
            )
        ]
        for c in POST_CATEGORIES
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def post_photo_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=p["label"], callback_data=f"post_new:preset:{p['id']}")]
        for p in PHOTO_PRESETS
    ]
    rows.append([InlineKeyboardButton(text="⏭ Publish Without Photo", callback_data="post_new:publish")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_actions_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✏️ Edit Profile", callback_data="ob:edit_profile"),
                InlineKeyboardButton(text="🎯 Preferences", callback_data="ob:edit_prefs"),
            ],
            [
                InlineKeyboardButton(text="✨ Interests", callback_data="ob:edit_interests"),
                InlineKeyboardButton(text="📸 Upload Photo", callback_data="ob:edit_photo"),
            ],
            [InlineKeyboardButton(text="🪪 Fayda Verification", callback_data="verify:status")],
        ]
    )


def report_reasons_keyboard(target_user_id: str, conversation_id: str = "") -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=label,
                callback_data=f"safety:reason:{code}",
            )
        ]
        for code, label in REPORT_REASONS.items()
    ]
    rows.append([InlineKeyboardButton(text="❌ Cancel", callback_data="safety:cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def notifications_keyboard(has_unread: bool) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if has_unread:
        rows.append([InlineKeyboardButton(text="✅ Mark All Read", callback_data="notif:read_all")])
    rows.append([InlineKeyboardButton(text="🔄 Refresh", callback_data="notif:refresh")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def settings_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🪪 Identity Verification", callback_data="verify:status")],
            [InlineKeyboardButton(text="🚫 Blocked Users", callback_data="settings:blocks")],
            [InlineKeyboardButton(text="🔒 Privacy Policy & Terms", callback_data="settings:legal")],
            [InlineKeyboardButton(text="🚪 Log Out", callback_data="auth:logout_confirm")],
        ]
    )
