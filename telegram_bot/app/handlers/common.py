"""Common navigation commands: /menu, /help, /cancel."""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from ..keyboards import auth_welcome_keyboard, main_menu_keyboard
from ..storage import SessionStore

router = Router(name="common")


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext, store: SessionStore) -> None:
    await state.clear()
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    session.active_conversation_id = None
    await store.save(session)
    if session.is_authenticated:
        await message.answer(
            "✅ Cancelled current action.",
            reply_markup=main_menu_keyboard(session.is_verified),
        )
    else:
        await message.answer("Cancelled. Send /start to sign in.", reply_markup=auth_welcome_keyboard())


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext, store: SessionStore) -> None:
    await state.clear()
    if message.from_user is None:
        return
    session = await store.get(message.from_user.id)
    if not session.is_authenticated:
        await message.answer("Please sign in first:", reply_markup=auth_welcome_keyboard())
        return
    await message.answer(
        "📱 <b>Main Menu</b>",
        reply_markup=main_menu_keyboard(session.is_verified),
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "🇪🇹 <b>Sovereign Date — Telegram Bot Commands</b>\n\n"
        "/start — Welcome & Sign In\n"
        "/discover — Browse verified profiles & swipe\n"
        "/posts — Community posts & date ideas\n"
        "/matches — Your mutual matches\n"
        "/chats — Private conversations & 150 ETB unlock\n"
        "/profile — View & edit your profile, preferences, interests, photos\n"
        "/verify — Fayda National ID verification\n"
        "/notifications — Notification center\n"
        "/settings — Account, blocked users, privacy, logout\n"
        "/cancel — Exit current chat or form"
    )
