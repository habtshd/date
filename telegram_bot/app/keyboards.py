"""Inline keyboards strictly matching the Agar dating bot flowchart."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .constants import (
    AGE_QUICK_CHOICES,
    BODY_TYPES,
    GENDERS,
    HEIGHT_PRESETS,
    LANGUAGES,
    LOCATIONS,
    PREF_AGE_OPTIONS,
    PREF_GOAL_OPTIONS,
    PREF_LOCATION_OPTIONS,
    PREF_PHYSICAL_OPTIONS,
    PREF_RELIGION_OPTIONS,
    PREF_SENSITIVE_OPTIONS,
    PREF_WORK_MONEY_OPTIONS,
    RELATIONSHIP_GOALS,
    RELIGIONS,
    SALARY_PRESETS,
    SKIN_TONES,
)


def _btn(text: str, callback_data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=callback_data)


def _chunk(buttons: list[InlineKeyboardButton], size: int) -> list[list[InlineKeyboardButton]]:
    return [buttons[i : i + size] for i in range(0, len(buttons), size)]


# ------------------------------------------------------------------
# 1. Start (Language)
# ------------------------------------------------------------------
def language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn(label, f"lang:{code}") for code, label in LANGUAGES.items()]
        ]
    )


# ------------------------------------------------------------------
# 2. Explore (Top 5 locked during onboarding / browse from home)
# ------------------------------------------------------------------
def explore_keyboard(
    *,
    index: int,
    total: int,
    onboarding: bool,
    is_verified: bool,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if total > 1:
        nav: list[InlineKeyboardButton] = []
        if index > 0:
            nav.append(_btn("◀ Prev", f"explore:nav:{'ob' if onboarding else 'home'}:{index - 1}"))
        if index + 1 < total:
            nav.append(_btn("Next ▶", f"explore:nav:{'ob' if onboarding else 'home'}:{index + 1}"))
        if nav:
            rows.append(nav)

    if onboarding:
        rows.append([_btn("📸 Verify (Upload Photo)", "flow:verify")])
        rows.append([_btn("⏭ Skip", "flow:skip_explore")])
    else:
        if not is_verified:
            rows.append([_btn("📸 Verify to Unlock Photos", "menu:verify")])
        rows.append([_btn("🏠 Main Menu", "menu:home")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


# ------------------------------------------------------------------
# 3. Verify (Upload photo)
# ------------------------------------------------------------------
def verify_keyboard(*, onboarding: bool) -> InlineKeyboardMarkup:
    if onboarding:
        return InlineKeyboardMarkup(
            inline_keyboard=[[_btn("⏭ Skip", "verify:skip")]]
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn("🏠 Main Menu", "menu:home")]]
    )


# ------------------------------------------------------------------
# 4. Profile Questions (inline buttons + Skip on each; Age 18+ hard check)
# ------------------------------------------------------------------
def profile_name_keyboard(suggested_name: str = "") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if suggested_name:
        rows.append([_btn(f"Use {suggested_name}", "prof:name:use_tg")])
    rows.append([_btn("⏭ Skip", "prof:name:skip")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_age_keyboard() -> InlineKeyboardMarkup:
    """18+ age buttons — hard 18+ check (no under-18 option)."""
    btns = [_btn(str(a), f"prof:age:{a}") for a in AGE_QUICK_CHOICES]
    return InlineKeyboardMarkup(inline_keyboard=_chunk(btns, 4))


def profile_gender_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [_btn(g, f"prof:gender:{g}") for g in GENDERS],
        [_btn("⏭ Skip", "prof:gender:skip")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_religion_keyboard() -> InlineKeyboardMarkup:
    rows = _chunk([_btn(r, f"prof:religion:{r}") for r in RELIGIONS], 2)
    rows.append([_btn("⏭ Skip", "prof:religion:skip")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_work_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("🎓 Student", "prof:work:Student"), _btn("No work", "prof:work:No work")],
            [_btn("💼 Enter Job Name", "prof:work:custom")],
            [_btn("⏭ Skip", "prof:work:skip")],
        ]
    )


def profile_work_custom_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn("⏭ Skip", "prof:work:skip")]]
    )


def profile_salary_keyboard() -> InlineKeyboardMarkup:
    btns = [_btn(f"{label} ETB", f"prof:salary:{val}") for label, val in SALARY_PRESETS]
    rows = _chunk(btns, 2)
    rows.append([_btn("✍️ Custom salary", "prof:salary:custom")])
    rows.append([_btn("⏭ Skip", "prof:salary:skip")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_salary_custom_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn("⏭ Skip", "prof:salary:skip")]]
    )


def profile_location_keyboard() -> InlineKeyboardMarkup:
    rows = _chunk([_btn(loc, f"prof:location:{loc}") for loc in LOCATIONS], 3)
    rows.append([_btn("⏭ Skip", "prof:location:skip")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_skin_keyboard() -> InlineKeyboardMarkup:
    rows = _chunk([_btn(s, f"prof:skin:{s}") for s in SKIN_TONES], 2)
    rows.append([_btn("⏭ Skip", "prof:skin:skip")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_height_keyboard() -> InlineKeyboardMarkup:
    btns = [_btn(f"{h:.1f} m", f"prof:height:{h:.1f}") for h in HEIGHT_PRESETS]
    rows = _chunk(btns, 4)
    rows.append([_btn("✍️ Custom height", "prof:height:custom")])
    rows.append([_btn("⏭ Skip", "prof:height:skip")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_height_custom_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn("⏭ Skip", "prof:height:skip")]]
    )


def profile_body_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [_btn(b, f"prof:body:{b}") for b in BODY_TYPES],
        [_btn("⏭ Skip", "prof:body:skip")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_goal_keyboard() -> InlineKeyboardMarkup:
    rows = _chunk([_btn(g, f"prof:goal:{g}") for g in RELATIONSHIP_GOALS], 2)
    rows.append([_btn("⏭ Skip", "prof:goal:skip")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ------------------------------------------------------------------
# 5. Match Preferences (6 type screens + 7th optional sensitive screen)
# ------------------------------------------------------------------
def pref_age_keyboard(selected: str = "") -> InlineKeyboardMarkup:
    btns = [
        _btn(f"{'✅ ' if selected == opt else ''}{opt}", f"pref:age:pick:{opt}")
        for opt in PREF_AGE_OPTIONS
    ]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            btns,
            [_btn("Next ➡", "pref:age:next"), _btn("⏭ Skip", "pref:age:skip")],
        ]
    )


def _pref_multi_keyboard(
    pref_key: str,
    options: tuple[str, ...],
    selected: list[str],
    *,
    columns: int = 2,
    is_last: bool = False,
    sensitive_enabled: bool = False,
) -> InlineKeyboardMarkup:
    sel_set = set(selected)
    btns = [
        _btn(f"{'✅ ' if opt in sel_set else ''}{opt}", f"pref:{pref_key}:toggle:{opt}")
        for opt in options
    ]
    rows = _chunk(btns, columns)
    if is_last:
        sens_label = (
            "🔒 Sensitive Filter (Optional: ON)"
            if sensitive_enabled
            else "🔒 Sensitive Filter (Optional: Off)"
        )
        rows.append([_btn(sens_label, "pref:sensitive:open")])
        rows.append([_btn("✅ Done", f"pref:{pref_key}:done"), _btn("⏭ Skip", f"pref:{pref_key}:skip")])
    else:
        rows.append([_btn("Next ➡", f"pref:{pref_key}:next"), _btn("⏭ Skip", f"pref:{pref_key}:skip")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def pref_physical_keyboard(selected: list[str]) -> InlineKeyboardMarkup:
    return _pref_multi_keyboard("physical", PREF_PHYSICAL_OPTIONS, selected, columns=2)


def pref_work_money_keyboard(selected: list[str]) -> InlineKeyboardMarkup:
    return _pref_multi_keyboard("work", PREF_WORK_MONEY_OPTIONS, selected, columns=2)


def pref_location_keyboard(selected: list[str]) -> InlineKeyboardMarkup:
    return _pref_multi_keyboard("location", PREF_LOCATION_OPTIONS, selected, columns=3)


def pref_goal_keyboard(selected: list[str]) -> InlineKeyboardMarkup:
    return _pref_multi_keyboard("goal", PREF_GOAL_OPTIONS, selected, columns=2)


def pref_religion_keyboard(
    selected: list[str], *, sensitive_enabled: bool = False
) -> InlineKeyboardMarkup:
    return _pref_multi_keyboard(
        "religion",
        PREF_RELIGION_OPTIONS,
        selected,
        columns=2,
        is_last=True,
        sensitive_enabled=sensitive_enabled,
    )


def pref_sensitive_keyboard(
    *,
    enabled: bool,
    selected: list[str],
    self_status: str = "",
) -> InlineKeyboardMarkup:
    toggle_label = "🔓 Sensitive Filter: ON (tap to turn Off)" if enabled else "🔒 Sensitive Filter: OFF (tap to enable)"
    rows: list[list[InlineKeyboardButton]] = [
        [_btn(toggle_label, "pref:sensitive:toggle_enable")]
    ]
    if enabled:
        sel_set = set(selected)
        rows.append(
            [
                _btn(
                    f"{'✅ ' if opt in sel_set else ''}Prefer: {opt}",
                    f"pref:sensitive:toggle:{opt}",
                )
                for opt in PREF_SENSITIVE_OPTIONS
            ]
        )
        rows.append(
            [
                _btn(
                    f"{'✅ ' if self_status == opt else ''}Mine: {opt}",
                    f"pref:sensitive:self:{opt}",
                )
                for opt in PREF_SENSITIVE_OPTIONS
            ]
        )
    rows.append([_btn("✅ Done", "pref:sensitive:done"), _btn("⏭ Skip", "pref:sensitive:skip")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ------------------------------------------------------------------
# 6. Terms (Agree continues -> Bio, Disagree goes home)
# ------------------------------------------------------------------
def terms_keyboard(*, in_flow: bool = True) -> InlineKeyboardMarkup:
    if in_flow:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [_btn("✅ Agree", "terms:agree"), _btn("❌ Disagree", "terms:disagree")]
            ]
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("✅ Agree", "terms:agree_standalone"), _btn("🏠 Main Menu", "menu:home")]
        ]
    )


# ------------------------------------------------------------------
# 7. Bio (optional, then Next or Skip)
# ------------------------------------------------------------------
def bio_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("Next ➡", "bio:next"), _btn("⏭ Skip", "bio:skip")]
        ]
    )


# ------------------------------------------------------------------
# 8. Main Menu (Home) & Matches (Top 5) & Help
# ------------------------------------------------------------------
def main_menu_keyboard(*, is_verified: bool) -> InlineKeyboardMarkup:
    verify_label = "✅ Verify (Verified)" if is_verified else "📸 Verify"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("💖 Matches (Top 5)", "menu:matches"), _btn("🔍 Explore", "menu:explore")],
            [_btn(verify_label, "menu:verify"), _btn("✏️ Edit Profile", "menu:edit_profile")],
            [_btn("❓ Help", "menu:help"), _btn("📜 Terms", "menu:terms")],
        ]
    )


def matches_keyboard(
    *,
    index: int,
    total: int,
    is_verified: bool,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if total > 1:
        nav: list[InlineKeyboardButton] = []
        if index > 0:
            nav.append(_btn("◀ Prev", f"matches:nav:{index - 1}"))
        if index + 1 < total:
            nav.append(_btn("Next ▶", f"matches:nav:{index + 1}"))
        if nav:
            rows.append(nav)
    if not is_verified:
        rows.append([_btn("📸 Verify to Unlock Photos", "menu:verify")])
    rows.append([_btn("🏠 Main Menu", "menu:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_home_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn("🏠 Main Menu", "menu:home")]]
    )
