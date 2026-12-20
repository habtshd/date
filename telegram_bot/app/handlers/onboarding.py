"""5-step Onboarding & Profile management handlers."""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from ..api_client import ApiError, BackendApiClient
from ..constants import EFFECT_CONFETTI
from ..formatters import (
    calculate_age,
    calculate_profile_completeness,
    format_my_profile,
    pe,
)
from ..keyboards import (
    home_button_keyboard,
    city_keyboard,
    gender_keyboard,
    interests_keyboard,
    onboarding_photo_keyboard,
    profile_actions_keyboard,
    profile_incomplete_keyboard,
    relationship_goal_keyboard,
    verification_prompt_keyboard,
)
from ..states import OnboardingStates
from ..storage import SessionStore, UserSession
from .helpers import ensure_user_ready, handle_api_error, rich_answer

router = Router(name="onboarding")


async def render_my_profile(
    target: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    session: UserSession,
) -> None:
    try:
        profile = await api.get_profile(session)
        user = await api.get_me(session)
        prefs = await api.get_preferences(session)
    except ApiError as exc:
        await handle_api_error(target, exc, store, state)
        return

    if not profile:
        if session.is_verified:
            fayda = user.get("faydaProfile") if isinstance(user.get("faydaProfile"), dict) else {}
            full_name = fayda.get("fullName") or fayda.get("firstName") or "Member"
            dob = fayda.get("dateOfBirth")
            addr = fayda.get("address") or fayda.get("city") or "Addis Ababa"
            gender = fayda.get("gender") or ("MALE" if session.portal == "MEN" else "FEMALE")
            payload = {
                "fullName": full_name,
                "firstName": fayda.get("firstName") or str(full_name).split()[0],
                "gender": gender,
                "address": addr,
                "city": fayda.get("city") or addr,
                "relationshipGoal": "MARRIAGE",
                "faydaLocked": True,
            }
            if dob:
                payload["dateOfBirth"] = dob
                calc_age = calculate_age(str(dob))
                if calc_age is not None:
                    payload["age"] = calc_age
            try:
                profile = await api.save_profile(session, payload, is_update=False)
            except ApiError:
                profile = payload
            text = format_my_profile(profile, user, prefs)
            await rich_answer(target, text, reply_markup=profile_actions_keyboard(is_verified=True))
            return
        await state.set_state(OnboardingStates.waiting_for_first_name)
        await rich_answer(
            target,
            f"{pe('✏️')} <b>Create Your Profile (Step 1 of 5)</b>\n\nWhat is your <b>First Name</b>?",
        )
        return

    text = format_my_profile(profile, user, prefs)
    await rich_answer(target, text, reply_markup=profile_actions_keyboard(is_verified=session.is_verified))


async def show_my_profile(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    await state.clear()
    session = await ensure_user_ready(message, store, api)
    if not session:
        return
    await render_my_profile(message, state, store, api, session)


@router.callback_query(F.data == "ob:edit_profile")
async def cb_edit_profile(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    if session.is_verified:
        profile = None
        try:
            profile = await api.get_profile(session)
        except ApiError:
            pass
        prof = profile or {}
        await state.update_data(
            edit_only="profile",
            fayda_locked=True,
            fullName=prof.get("fullName") or prof.get("firstName") or "Member",
            firstName=prof.get("firstName") or "Member",
            dateOfBirth=prof.get("dateOfBirth"),
            age=prof.get("age"),
            gender=prof.get("gender") or session.fayda_gender,
            address=prof.get("address") or prof.get("city") or "Addis Ababa",
            city=prof.get("city") or prof.get("address") or "Addis Ababa",
        )
        await state.set_state(OnboardingStates.waiting_for_bio)
        if callback.message:
            await rich_answer(
                callback.message,
                f"{pe('🔒')} <b>Fayda Details Locked</b>\n\n"
                "Full name, age, gender, and address come from your Fayda card and cannot be edited.\n\n"
                f"{pe('✏️')} Send your updated <b>Bio</b> (or send <code>-</code> to keep it empty):",
            )
        await callback.answer("Fayda identity locked")
        return

    await state.update_data(edit_only="profile")
    await state.set_state(OnboardingStates.waiting_for_first_name)
    if callback.message:
        await rich_answer(callback.message, f"{pe('✏️')} <b>Update Profile</b>\n\nEnter your <b>First Name</b>:")
    await callback.answer()


@router.callback_query(F.data == "ob:edit_prefs")
async def cb_edit_prefs(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    await state.update_data(edit_only="prefs")
    await state.set_state(OnboardingStates.waiting_for_pref_min_age)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('🎯')} <b>Update Dating Preferences</b>\n\nEnter <b>minimum preferred age</b> (18–65):",
        )
    await callback.answer()


@router.callback_query(F.data == "ob:edit_interests")
async def cb_edit_interests(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    available = await api.get_interests(session)
    selected: set[str] = set()
    try:
        profile = await api.get_profile(session)
        if profile:
            selected = {
                str(i.get("id") if isinstance(i, dict) else i)
                for i in (profile.get("interests") or [])
            }
    except ApiError:
        pass
    await state.update_data(
        edit_only="interests",
        available_interests=available,
        selected_interests=list(selected),
    )
    await state.set_state(OnboardingStates.selecting_interests)
    if callback.message:
        await rich_answer(
            callback.message,
            (
                f"{pe('✨')} <b>ደረጃ 4 ከ 5: ፍላጎቶችዎን ይምረጡ</b>\nቢያንስ 3 ፍላጎቶችን ይምረጡና <b>ቀጥል</b> ይጫኑ:"
                if session.language == "am"
                else f"{pe('✨')} <b>Step 4 of 5: Select Your Interests</b>\nChoose at least 3 passions, then tap <b>Continue</b>:"
            ),
            reply_markup=interests_keyboard(available, selected, lang=session.language),
        )
    await callback.answer()


@router.callback_query(F.data == "ob:edit_photo")
async def cb_edit_photo(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    await state.update_data(edit_only="photo")
    await state.set_state(OnboardingStates.waiting_for_photo)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('📸')} <b>Step 5 of 5: Upload Your Image (Mandatory)</b>\n\n"
            "Send a clear photo of yourself right here in Telegram.\n\n"
            "<blockquote>⚠️ <b>Personal photo is required:</b> Your profile must have a verified personal photo before you can explore matches.</blockquote>",
            reply_markup=onboarding_photo_keyboard(),
        )
    await callback.answer()


@router.callback_query(F.data == "ob:edit_bio")
async def cb_edit_bio(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    await state.update_data(edit_only="bio")
    await state.set_state(OnboardingStates.waiting_for_bio)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('✏️')} <b>Step 3 of 5: Write Your Personal Bio</b>\n\n"
            "Tell potential matches about who you are, what you do, and what you're looking for (at least 5 characters):\n\n"
            "<i>(Type your bio and send it as a message)</i>",
        )
    await callback.answer()


@router.callback_query(F.data == "ob:edit_goal")
async def cb_edit_goal(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    await state.update_data(edit_only="goal")
    await state.set_state(OnboardingStates.waiting_for_goal)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('📝')} <b>Step 2 of 5: Profile Details</b>\n\n"
            "Select your relationship intention — what kind of connection are you hoping to find?",
            reply_markup=relationship_goal_keyboard("ob_goal"),
        )
    await callback.answer()


# ------------------------------------------------------------------
# Step 1: Basic Profile
# ------------------------------------------------------------------
@router.message(OnboardingStates.waiting_for_first_name, F.text)
async def step_first_name(
    message: Message, state: FSMContext, store: SessionStore
) -> None:
    if message.from_user:
        session = await store.get(message.from_user.id)
        if session.is_verified:
            await state.update_data(fayda_locked=True)
            await state.set_state(OnboardingStates.waiting_for_bio)
            await rich_answer(
                message,
                f"{pe('🔒')} Your Name, Age, Gender &amp; City are locked from Fayda.\n"
                "Send your <b>Bio</b> (or send <code>-</code> to skip):",
            )
            return
    name = (message.text or "").strip()
    if len(name) < 2 or len(name) > 50:
        await message.answer("⚠️ Please enter a valid first name (2–50 characters).")
        return
    await state.update_data(firstName=name)
    await state.set_state(OnboardingStates.waiting_for_dob)
    await rich_answer(
        message,
        "🎂 Enter your <b>Date of Birth</b> in <code>YYYY-MM-DD</code> format\n"
        "<blockquote>Example: <code>1999-05-14</code> — must be 18+</blockquote>",
    )


@router.message(OnboardingStates.waiting_for_dob, F.text)
async def step_dob(
    message: Message, state: FSMContext, store: SessionStore
) -> None:
    dob = (message.text or "").strip()
    age = calculate_age(dob)
    if age is None:
        await message.answer("⚠️ Invalid format. Please use <code>YYYY-MM-DD</code> (e.g. <code>1999-05-14</code>).")
        return
    if age < 18:
        await message.answer("🔞 You must be at least <b>18 years old</b> to join Agar.")
        return

    await state.update_data(dateOfBirth=dob)
    if message.from_user:
        session = await store.get(message.from_user.id)
        if session.portal in ("MEN", "WOMEN"):
            locked_gender = "MALE" if session.portal == "MEN" else "FEMALE"
            await state.update_data(gender=locked_gender)
            await state.set_state(OnboardingStates.waiting_for_city)
            await rich_answer(
                message,
                "📍 Select your <b>Ethiopian City</b>:",
                reply_markup=city_keyboard("ob_city"),
            )
            return

    await state.set_state(OnboardingStates.waiting_for_gender)
    await rich_answer(message, "⚧ Select your <b>Gender</b>:", reply_markup=gender_keyboard("ob_gender"))


@router.callback_query(OnboardingStates.waiting_for_gender, F.data.startswith("ob_gender:"))
async def step_gender(callback: CallbackQuery, state: FSMContext) -> None:
    gender = callback.data.split(":", 1)[1]
    await state.update_data(gender=gender)
    await state.set_state(OnboardingStates.waiting_for_city)
    if callback.message:
        await rich_answer(callback.message, "📍 Select your <b>Ethiopian City</b>:", reply_markup=city_keyboard("ob_city"))
    await callback.answer()


@router.callback_query(OnboardingStates.waiting_for_city, F.data.startswith("ob_city:"))
async def step_city(callback: CallbackQuery, state: FSMContext) -> None:
    city = callback.data.split(":", 1)[1]
    await state.update_data(city=city)
    await state.set_state(OnboardingStates.waiting_for_bio)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('✏️')} Write a short <b>Bio</b> about yourself (or send <code>-</code> to skip):",
        )
    await callback.answer()


@router.message(OnboardingStates.waiting_for_bio, F.text)
async def step_bio(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    raw = (message.text or "").strip()
    bio = None if raw in ("-", "skip", "Skip", "/skip") else raw[:500]
    await state.update_data(bio=bio)

    session = await store.get(message.from_user.id if message.from_user else 0)
    data = await state.get_data()

    if bio and session:
        try:
            await api.save_profile(session, {"bio": bio}, is_update=True)
        except ApiError:
            pass

    if data.get("edit_only") in ("profile", "bio"):
        await state.clear()
        prof = await api.get_profile(session)
        user_info = await api.get_me(session)
        completeness = calculate_profile_completeness(prof, user_info, session)
        if completeness["is_complete"]:
            await rich_answer(
                message,
                f"{pe('🎉')} <b>Bio Saved! Your profile is now 100% complete!</b>\n\n"
                f"<code>{completeness['progress_bar']}</code>\n\n"
                "You can now explore girls freely!",
                reply_markup=home_button_keyboard(session.language),
                message_effect_id=EFFECT_CONFETTI,
            )
        else:
            await rich_answer(
                message,
                f"{pe('✅')} <b>Bio saved!</b> (Profile: {completeness['percentage']}%)\n\n"
                f"<code>{completeness['progress_bar']}</code>\n\n"
                "<i>Complete the remaining items below to reach 100% and explore girls:</i>",
                reply_markup=profile_incomplete_keyboard(completeness),
            )
        return

    # Move to Step 3: Interests
    try:
        available = await api.get_interests(session)
    except Exception:
        available = []

    await state.update_data(available_interests=available, selected_interests=[])
    await state.set_state(OnboardingStates.selecting_interests)
    await rich_answer(
        message,
        (
            f"{pe('✅')} <b>መግለጫ ተቀምጧል!</b>\n\n"
            f"📊 <b>የመገለጫ ሙላት: 70%</b>\n"
            f"<code>[███████░░░] 70%</code>\n\n"
            f"{pe('✨')} <b>ደረጃ 4 ከ 5: ፍላጎቶችዎን ይምረጡ</b>\n"
            "ተዛማጆችን እንድናገኝ ቢያንስ <b>3 ፍላጎቶችን</b> ይምረጡና <b>ቀጥል</b> ይጫኑ:"
            if session.language == "am"
            else f"{pe('✅')} <b>Bio Saved!</b>\n\n"
            f"📊 <b>Profile Completion: 70%</b>\n"
            f"<code>[███████░░░] 70%</code>\n\n"
            f"{pe('✨')} <b>Step 4 of 5: Select Your Interests &amp; Passions</b>\n"
            "Tap at least <b>3 interests</b> below so we can find compatible matches, then tap <b>Continue</b>:"
        ),
        reply_markup=interests_keyboard(available, set(), lang=session.language),
    )


@router.callback_query(OnboardingStates.waiting_for_goal, F.data.startswith("ob_goal:"))
async def step_goal(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    goal = callback.data.split(":", 1)[1]
    data = await state.get_data()
    payload: dict[str, object] = {"relationshipGoal": goal}
    if data.get("bio") is not None:
        payload["bio"] = data["bio"]

    try:
        existing = await api.get_profile(session)
        await api.save_profile(session, payload, is_update=existing is not None)
    except ApiError as exc:
        await handle_api_error(callback, exc, store, state)
        return

    if data.get("edit_only") in ("profile", "goal"):
        await state.clear()
        prof = await api.get_profile(session)
        user_info = await api.get_me(session)
        completeness = calculate_profile_completeness(prof, user_info, session)
        if callback.message:
            if completeness["is_complete"]:
                await rich_answer(
                    callback.message,
                    f"{pe('🎉')} <b>Profile Details Saved! Profile 100% complete!</b>\n\n"
                    f"<code>{completeness['progress_bar']}</code>\n\n"
                    "You can now explore girls freely!",
                    reply_markup=home_button_keyboard(session.language),
                    message_effect_id=EFFECT_CONFETTI,
                )
            else:
                await rich_answer(
                    callback.message,
                    f"{pe('✅')} <b>Profile details saved!</b> (Profile: {completeness['percentage']}%)\n\n"
                    f"<code>{completeness['progress_bar']}</code>\n\n"
                    "<i>Complete the remaining items below to reach 100% and explore girls:</i>",
                    reply_markup=profile_incomplete_keyboard(completeness),
                )
        await callback.answer("Saved")
        return

    # Move to Step 3: Bio
    await state.set_state(OnboardingStates.waiting_for_bio)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('✅')} <b>Profile Details Saved!</b>\n\n"
            f"📊 <b>Profile Completion: 55%</b>\n"
            f"<code>[█████░░░░░] 55%</code>\n\n"
            f"{pe('✍️')} <b>Step 3 of 5: Tell matches about yourself (Bio)</b>\n"
            "Write a few sentences describing your personality, passions, or what you are looking for.\n\n"
            "<i>(Type your bio below, or send <code>/skip</code> to add it later)</i>",
        )
    await callback.answer()


# ------------------------------------------------------------------
# Step 2: Dating Preferences
# ------------------------------------------------------------------
@router.message(OnboardingStates.waiting_for_pref_min_age, F.text)
async def step_pref_min_age(message: Message, state: FSMContext) -> None:
    try:
        min_age = int((message.text or "").strip())
    except ValueError:
        await message.answer("⚠️ Please enter a number between 18 and 65.")
        return
    if min_age < 18 or min_age > 65:
        await message.answer("⚠️ Minimum age must be between 18 and 65.")
        return
    await state.update_data(pref_min_age=min_age)
    await state.set_state(OnboardingStates.waiting_for_pref_max_age)
    await message.answer(f"Enter your <b>maximum preferred age</b> ({min_age}–80):")


@router.message(OnboardingStates.waiting_for_pref_max_age, F.text)
async def step_pref_max_age(
    message: Message, state: FSMContext, store: SessionStore
) -> None:
    data = await state.get_data()
    min_age = int(data.get("pref_min_age", 18))
    try:
        max_age = int((message.text or "").strip())
    except ValueError:
        await message.answer("⚠️ Please enter a valid number.")
        return
    if max_age < min_age or max_age > 100:
        await message.answer(f"⚠️ Maximum age must be between {min_age} and 100.")
        return
    await state.update_data(pref_max_age=max_age)

    if message.from_user:
        session = await store.get(message.from_user.id)
        if session.fayda_gender in ("MALE", "FEMALE") or session.portal in ("MEN", "WOMEN"):
            locked_pref = (
                "FEMALE"
                if (session.fayda_gender == "MALE" or session.portal == "MEN")
                else "MALE"
            )
            await state.update_data(pref_gender=locked_pref)
            await state.set_state(OnboardingStates.waiting_for_pref_city)
            await rich_answer(
                message,
                "📍 Select your <b>preferred city</b>:",
                reply_markup=city_keyboard("ob_pref_city"),
            )
            return

    await state.set_state(OnboardingStates.waiting_for_pref_gender)
    await rich_answer(
        message,
        f"{pe('💘')} Who are you <b>interested in</b>?",
        reply_markup=gender_keyboard("ob_pref_gender", include_any=False),
    )


@router.callback_query(
    OnboardingStates.waiting_for_pref_gender, F.data.startswith("ob_pref_gender:")
)
async def step_pref_gender(callback: CallbackQuery, state: FSMContext) -> None:
    pref_gender = callback.data.split(":", 1)[1]
    await state.update_data(pref_gender=None if pref_gender == "ANY" else pref_gender)
    await state.set_state(OnboardingStates.waiting_for_pref_city)
    if callback.message:
        await rich_answer(
            callback.message,
            "📍 Select your <b>preferred city</b>:",
            reply_markup=city_keyboard("ob_pref_city"),
        )
    await callback.answer()


@router.callback_query(
    OnboardingStates.waiting_for_pref_city, F.data.startswith("ob_pref_city:")
)
async def step_pref_city(callback: CallbackQuery, state: FSMContext) -> None:
    pref_city = callback.data.split(":", 1)[1]
    await state.update_data(pref_city=pref_city)
    await state.set_state(OnboardingStates.waiting_for_pref_goal)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('🎯')} Preferred <b>relationship goal</b>?",
            reply_markup=relationship_goal_keyboard("ob_pref_goal"),
        )
    await callback.answer()


@router.callback_query(
    OnboardingStates.waiting_for_pref_goal, F.data.startswith("ob_pref_goal:")
)
async def step_pref_goal(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    pref_goal = callback.data.split(":", 1)[1]
    data = await state.get_data()
    payload: dict[str, object] = {
        "minAge": data.get("pref_min_age", 18),
        "maxAge": data.get("pref_max_age", 35),
        "preferredCity": data.get("pref_city", "Addis Ababa"),
        "relationshipGoal": pref_goal,
    }
    if session.fayda_gender in ("MALE", "FEMALE") or session.portal in ("MEN", "WOMEN"):
        payload["preferredGender"] = (
            "FEMALE"
            if (session.fayda_gender == "MALE" or session.portal == "MEN")
            else "MALE"
        )
    elif data.get("pref_gender"):
        payload["preferredGender"] = data["pref_gender"]

    try:
        await api.save_preferences(session, payload)
    except ApiError as exc:
        await handle_api_error(callback, exc, store, state)
        return

    if data.get("edit_only") == "prefs":
        await state.clear()
        if callback.message:
            await rich_answer(
                callback.message,
                f"{pe('✅')} <b>Preferences updated!</b>",
                reply_markup=home_button_keyboard(session.language),
            )
        await callback.answer("Saved")
        return

    available = await api.get_interests(session)
    await state.update_data(available_interests=available, selected_interests=[])
    await state.set_state(OnboardingStates.selecting_interests)
    if callback.message:
        await rich_answer(
            callback.message,
            (
                f"{pe('✅')} ምርጫዎች ተቀምጠዋል!\n\n"
                "<b>ደረጃ 4 ከ 5: ፍላጎቶች</b>\nቢያንስ <b>3 ፍላጎቶችን</b> ይምረጡና ቀጥል ይጫኑ:"
                if session.language == "am"
                else f"{pe('✅')} Preferences saved!\n\n"
                "<b>Step 4 of 5: Interests</b>\nTap at least <b>3 passions</b> below, then press Continue:"
            ),
            reply_markup=interests_keyboard(available, set(), lang=session.language),
        )
    await callback.answer()


# ------------------------------------------------------------------
# Step 3: Interests Multi-Select
# ------------------------------------------------------------------
@router.callback_query(
    OnboardingStates.selecting_interests, F.data.startswith("ob_int:toggle:")
)
async def toggle_interest(callback: CallbackQuery, state: FSMContext, store: SessionStore | None = None) -> None:
    lang = "en"
    if store is not None and callback.from_user is not None:
        lang = (await store.get(callback.from_user.id)).language or "en"
    iid = callback.data.split(":", 2)[2]
    data = await state.get_data()
    available = data.get("available_interests") or []
    selected = set(data.get("selected_interests") or [])
    if iid in selected:
        selected.remove(iid)
    else:
        selected.add(iid)
    await state.update_data(selected_interests=list(selected))
    if callback.message:
        try:
            await callback.message.edit_reply_markup(
                reply_markup=interests_keyboard(available, selected, lang=lang)
            )
        except Exception:
            pass
    await callback.answer()


@router.callback_query(OnboardingStates.selecting_interests, F.data == "ob_int:done")
async def save_interests(
    callback: CallbackQuery,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(callback, store, api)
    if not session:
        return
    data = await state.get_data()
    selected = list(data.get("selected_interests") or [])
    if len(selected) < 3:
        await callback.answer("Please select at least 3 interests!", show_alert=True)
        return

    try:
        await api.set_interests(session, selected)
    except ApiError as exc:
        await handle_api_error(callback, exc, store, state)
        return

    if data.get("edit_only") == "interests":
        await state.clear()
        prof = await api.get_profile(session)
        user_info = await api.get_me(session)
        completeness = calculate_profile_completeness(prof, user_info, session)
        if callback.message:
            if completeness["is_complete"]:
                await rich_answer(
                    callback.message,
                    f"{pe('🎉')} <b>Interests Saved! Profile 100% complete!</b>\n\n"
                    f"<code>{completeness['progress_bar']}</code>\n\n"
                    "You can now explore girls freely!",
                    reply_markup=home_button_keyboard(session.language),
                    message_effect_id=EFFECT_CONFETTI,
                )
            else:
                await rich_answer(
                    callback.message,
                    f"{pe('✅')} <b>Interests updated!</b> (Profile: {completeness['percentage']}%)\n\n"
                    f"<code>{completeness['progress_bar']}</code>\n\n"
                    "<i>Complete the remaining items below to reach 100% and explore girls:</i>",
                    reply_markup=profile_incomplete_keyboard(completeness),
                )
        await callback.answer("Saved")
        return

    await state.set_state(OnboardingStates.waiting_for_photo)
    if callback.message:
        await rich_answer(
            callback.message,
            f"{pe('✅')} <b>Interests Saved!</b>\n\n"
            f"📊 <b>Profile Completion: 85%</b>\n"
            f"<code>[████████░░] 85%</code>\n\n"
            f"{pe('📸')} <b>Step 5 of 5: Upload Your Image (Mandatory)</b>\n\n"
            "Send a clear, smiling photo of yourself to reach <b>100% Completion</b> and start matching!\n\n"
            "<blockquote>⚠️ <b>Photo upload is mandatory:</b> A real personal image is required to ensure community trust and safety.</blockquote>",
            reply_markup=onboarding_photo_keyboard(),
        )
    await callback.answer()


# ------------------------------------------------------------------
# Step 4 & 5: Photo Upload & Completion
# ------------------------------------------------------------------
@router.message(OnboardingStates.waiting_for_photo, F.photo)
async def upload_profile_photo(
    message: Message,
    state: FSMContext,
    bot: Bot,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session or not message.photo:
        return

    photo = message.photo[-1]
    file = await bot.get_file(photo.file_id)
    buf = await bot.download_file(file.file_path)
    image_bytes = buf.read()

    try:
        await api.upload_photo(session, image_bytes, mime_type="image/jpeg", is_primary=True)
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return

    await _finish_onboarding(message, state, store, api)


@router.message(
    OnboardingStates.waiting_for_photo,
    F.document & F.document.mime_type.startswith("image/"),
)
async def upload_profile_photo_document(
    message: Message,
    state: FSMContext,
    bot: Bot,
    store: SessionStore,
    api: BackendApiClient,
) -> None:
    session = await ensure_user_ready(message, store, api)
    if not session or not message.document:
        return

    doc = message.document
    file = await bot.get_file(doc.file_id)
    buf = await bot.download_file(file.file_path)
    image_bytes = buf.read()
    mime = doc.mime_type or "image/jpeg"

    try:
        await api.upload_photo(session, image_bytes, mime_type=mime, is_primary=True)
    except ApiError as exc:
        await handle_api_error(message, exc, store, state)
        return

    await _finish_onboarding(message, state, store, api)


@router.callback_query(OnboardingStates.waiting_for_photo, F.data == "ob_photo:done")
async def skip_profile_photo(callback: CallbackQuery) -> None:
    await callback.answer(
        "⚠️ Uploading a personal image is mandatory to complete your profile.",
        show_alert=True,
    )


@router.message(OnboardingStates.waiting_for_photo)
async def non_photo_in_photo_step(message: Message) -> None:
    await rich_answer(
        message,
        f"{pe('⚠️')} <b>Personal Photo Required</b>\n\n"
        "Uploading a personal image is <b>mandatory</b> and cannot be skipped.\n\n"
        "Please send a clear photo of yourself from your camera or photo gallery 📸 to complete your profile.",
        reply_markup=onboarding_photo_keyboard(),
    )


async def _finish_onboarding(
    message: Message,
    state: FSMContext,
    store: SessionStore,
    api: BackendApiClient,
    user_id: int | None = None,
) -> None:
    uid = user_id or (message.from_user.id if message.from_user else 0)
    session = await store.get(uid)
    data = await state.get_data()
    await state.clear()

    profile = await api.get_profile(session)
    user = await api.get_me(session)
    prefs = await api.get_preferences(session)
    completeness = calculate_profile_completeness(profile, user, session)

    if data.get("edit_only") == "photo":
        if completeness["is_complete"]:
            await rich_answer(
                message,
                f"{pe('🎉')} <b>Photo Uploaded! Profile 100% Complete!</b>\n\n"
                f"<code>{completeness['progress_bar']}</code>\n\n"
                "You can now explore girls freely!",
                reply_markup=home_button_keyboard(session.language),
                message_effect_id=EFFECT_CONFETTI,
            )
        else:
            await rich_answer(
                message,
                f"{pe('✅')} <b>Photo uploaded!</b> (Profile: {completeness['percentage']}%)\n\n"
                f"<code>{completeness['progress_bar']}</code>\n\n"
                "<i>Complete the remaining items below to reach 100% and explore girls:</i>",
                reply_markup=profile_incomplete_keyboard(completeness),
            )
        return

    summary = format_my_profile(profile or {}, user or {}, prefs or {})
    if completeness["is_complete"]:
        await rich_answer(
            message,
            f"{pe('🎉')} <b>Profile 100% Complete!</b>\n"
            f"<code>[██████████] 100%</code>\n\n"
            f"{pe('✨')} <b>Your Verified Profile is Live & Ready to Explore Girls!</b>\n\n{summary}",
            reply_markup=home_button_keyboard(session.language),
            message_effect_id=EFFECT_CONFETTI,
        )
    else:
        await rich_answer(
            message,
            f"{pe('⚠️')} <b>Profile Setup ({completeness['percentage']}%)</b>\n"
            f"<code>{completeness['progress_bar']}</code>\n\n"
            f"<blockquote>Note: Your profile must be <b>100% fulfilled</b> before you can explore girls.</blockquote>\n\n{summary}",
            reply_markup=profile_incomplete_keyboard(completeness),
        )

    if not session.is_verified:
        await rich_answer(
            message,
            f"{pe('🪪')} <b>One Last Step: Fayda ID Verification</b>\n\n"
            "<blockquote>Verify your Ethiopian Fayda ID to unlock full Discovery, Likes, and Matches.</blockquote>",
            reply_markup=verification_prompt_keyboard(),
        )
