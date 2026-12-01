"""Exact domain constants for the Agar dating bot flowchart."""

from __future__ import annotations

# 5 commands only — Profile, preferences and matches are flow steps, not commands.
BOT_COMMANDS: tuple[tuple[str, str], ...] = (
    ("start", "Start & choose language"),
    ("explore", "Browse profiles"),
    ("verify", "Upload photo to verify"),
    ("terms", "View Terms & Conditions"),
    ("help", "Help & instructions"),
)

# User lifecycle states
STATE_NEW = "new"
STATE_VERIFIED = "verified"
STATE_PROFILE_COMPLETE = "profile_complete"

# Languages
LANGUAGES: dict[str, str] = {
    "en": "🇬🇧 English",
    "am": "🇪🇹 አማርኛ",
}

# Hard age rule
MIN_AGE = 18
MAX_AGE = 99

# Profile basic options
GENDERS: tuple[str, ...] = ("Male", "Female")

# Religion options (Profile & Match Preferences #6)
RELIGIONS: tuple[str, ...] = (
    "Orthodox",
    "Protestant",
    "Muslim",
    "Catholic",
    "None",
    "Other",
)

# Work status options
WORK_STATUS_STUDENT = "Student"
WORK_STATUS_NO_WORK = "No work"
WORK_STATUS_HAS_WORK = "Has work"

# Salary presets (1,000+ up to 100,000, or custom)
SALARY_PRESETS: tuple[tuple[str, int], ...] = (
    ("1,000+", 1000),
    ("5,000+", 5000),
    ("10,000+", 10000),
    ("25,000+", 25000),
    ("50,000+", 50000),
    ("100,000", 100000),
)

# Location options (Profile & Match Preferences #4)
ETHIOPIAN_CITIES: tuple[str, ...] = (
    "Addis Ababa",
    "Adama",
    "Bahir Dar",
    "Gondar",
    "Jimma",
    "Hawassa",
    "Harar",
    "Dire Dawa",
    "Tigray",
)

LOCATIONS: tuple[str, ...] = (
    *ETHIOPIAN_CITIES,
    "All Ethiopia",
    "Not Ethiopia",
)

# Skin options (Profile & Match Preferences #2)
SKIN_TONES: tuple[str, ...] = (
    "Dark",
    "Light",
    "Intermediate",
    "White",
)

# Height presets in meters (1.5 to 2.1 m, or custom)
HEIGHT_PRESETS: tuple[float, ...] = (1.5, 1.6, 1.7, 1.8, 1.9, 2.0, 2.1)
MIN_HEIGHT_M = 1.0
MAX_HEIGHT_M = 2.5

# Body options (optional, supports Physical Fat/Skinny preference)
BODY_TYPES: tuple[str, ...] = (
    "Skinny",
    "Average",
    "Fat",
)

# Relationship goal options (Profile & Match Preferences #5)
RELATIONSHIP_GOALS: tuple[str, ...] = (
    "Long term",
    "Friends",
    "Marriage",
    "Partner",
    "Available for all",
)

# Match Preferences — exact 6 type screens + 7th optional sensitive screen
PREF_AGE_OPTIONS: tuple[str, ...] = (
    "Above my age",
    "Under my age",
    "Any",
)

PREF_PHYSICAL_OPTIONS: tuple[str, ...] = (
    "Taller than me",
    "Shorter than me",
    "Dark",
    "Light",
    "Intermediate",
    "White",
    "Fat",
    "Skinny",
)

PREF_WORK_MONEY_OPTIONS: tuple[str, ...] = (
    "Has work",
    "No work",
    "Student",
    "Above my salary",
    "Below my salary",
)

PREF_LOCATION_OPTIONS: tuple[str, ...] = LOCATIONS

PREF_GOAL_OPTIONS: tuple[str, ...] = RELATIONSHIP_GOALS

PREF_RELIGION_OPTIONS: tuple[str, ...] = RELIGIONS

PREF_SENSITIVE_OPTIONS: tuple[str, ...] = (
    "Virgin",
    "Not virgin",
)

# Quick age buttons (always 18+)
AGE_QUICK_CHOICES: tuple[int, ...] = (
    18, 19, 20, 21, 22, 23, 24, 25,
    26, 27, 28, 29, 30, 32, 35, 40,
)

# Maximum top profiles for onboarding Explore & Matches
TOP_LIMIT = 5
