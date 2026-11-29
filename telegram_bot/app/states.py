"""aiogram FSM state groups replacing multi-screen navigation flows."""

from aiogram.fsm.state import State, StatesGroup


class AuthStates(StatesGroup):
    waiting_for_phone = State()
    waiting_for_otp = State()


class VerificationStates(StatesGroup):
    waiting_for_fayda_qr = State()


class OnboardingStates(StatesGroup):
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
    selecting_interests = State()
    waiting_for_photo = State()


class ChatStates(StatesGroup):
    in_conversation = State()


class PaymentStates(StatesGroup):
    waiting_for_phone = State()
    waiting_for_manual_ref = State()


class PostStates(StatesGroup):
    choosing_category = State()
    waiting_for_content = State()
    waiting_for_photo = State()


class SafetyStates(StatesGroup):
    choosing_reason = State()
    waiting_for_description = State()


class AdminStates(StatesGroup):
    waiting_for_pin = State()
