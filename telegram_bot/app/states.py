"""aiogram FSM state groups replacing multi-screen navigation flows."""

from aiogram.fsm.state import State, StatesGroup


class AuthStates(StatesGroup):
    waiting_for_phone = State()
    waiting_for_otp = State()


class VerificationStates(StatesGroup):
    waiting_for_fayda_qr = State()
    waiting_for_photo = State()


class OnboardingStates(StatesGroup):
    # Legacy / extended template states
    waiting_for_first_name = State()
    waiting_for_dob = State()
    waiting_for_gender = State()
    waiting_for_city = State()
    waiting_for_bio = State()
    waiting_for_goal = State()
    waiting_for_pref_min_age = State()
    waiting_for_pref_max_age = State()
    waiting_for_pref_gender = State()
    waiting_for_pref_city = State()
    waiting_for_pref_goal = State()
    waiting_for_pref_education = State()
    waiting_for_education = State()
    selecting_interests = State()
    waiting_for_photo = State()
    waiting_for_photo_privacy = State()
    # Brand-new demonstration flow states
    waiting_for_language = State()
    waiting_for_contact = State()
    exploring_preview = State()
    waiting_for_name = State()
    waiting_for_age = State()
    waiting_for_religion = State()
    waiting_for_work_status = State()
    waiting_for_job_name = State()
    waiting_for_salary = State()
    waiting_for_salary_custom = State()
    waiting_for_location = State()
    waiting_for_skin = State()
    waiting_for_height = State()
    waiting_for_height_custom = State()
    waiting_for_body = State()
    waiting_for_pref_age = State()
    waiting_for_pref_physical = State()
    waiting_for_pref_work_money = State()
    waiting_for_pref_location = State()
    waiting_for_pref_religion = State()
    waiting_for_pref_sensitive = State()
    waiting_for_terms = State()


class ChatStates(StatesGroup):
    in_conversation = State()


class PaymentStates(StatesGroup):
    waiting_for_phone = State()
    waiting_for_manual_ref = State()
    waiting_for_conn_receipt = State()
    waiting_for_topup_receipt = State()


class PostStates(StatesGroup):
    choosing_category = State()
    waiting_for_content = State()
    waiting_for_photo = State()


class SafetyStates(StatesGroup):
    choosing_reason = State()
    waiting_for_description = State()


class AdminStates(StatesGroup):
    waiting_for_pin = State()
