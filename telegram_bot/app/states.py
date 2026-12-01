"""FSM states strictly following the Agar dating bot flowchart."""

from aiogram.fsm.state import State, StatesGroup


class FlowStates(StatesGroup):
    # 1. Start (welcome, language)
    choosing_language = State()

    # 2. Explore (top 5 photos, locked during onboarding)
    exploring_onboarding = State()

    # 3. Verify (upload photo -> Verified)
    verifying_photo = State()

    # 4. Profile questions (basic, religion, work, salary, location, skin, height, goal)
    profile_name = State()
    profile_age = State()
    profile_gender = State()
    profile_religion = State()
    profile_work = State()
    profile_work_custom = State()
    profile_salary = State()
    profile_salary_custom = State()
    profile_location = State()
    profile_skin = State()
    profile_height = State()
    profile_height_custom = State()
    profile_body = State()
    profile_goal = State()

    # 5. Match preferences (6 type screens + optional 7th sensitive off by default)
    pref_age = State()
    pref_physical = State()
    pref_work_money = State()
    pref_location = State()
    pref_goal = State()
    pref_religion = State()
    pref_sensitive = State()

    # 6. Terms (agree continues, disagree goes home)
    terms = State()

    # 7. Bio (optional, then Next or Skip)
    bio = State()
