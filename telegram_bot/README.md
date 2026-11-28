# Sovereign Date — Telegram Bot

Python (`aiogram 3`) Telegram bot replacing the Flutter mobile client for the **Identity-Verified Ethiopian Dating Platform**.

## Features
- **Phone + OTP Authentication** (`/start`, Telegram Contact sharing or `+251...` entry)
- **5-Step Onboarding & Profile Editor** (`/profile`: Bio, DOB 18+ check, Gender, Ethiopian City, Relationship Goal, Preferences, Curated Interests, Telegram Photo Upload)
- **Fayda National ID Verification** (`/verify`: status check, initiation, unverified preview mode)
- **Discovery Feed** (`/discover`: photo cards, Like, Pass, mutual match celebration)
- **Matches & Private Chat** (`/matches`, `/chats`: locked 150 ETB paywall, live message sending, real-time WebSocket push notifications)
- **Ethiopian Payments** (`Chapa`, `Telebirr`, `CBE Birr`, `Manual Bank Transfer` with CBE/Telebirr/BOA/Awash account info)
- **Community Posts / Date Ideas** (`/posts`: category filters, likes, create post with Telegram photo or Ethiopian presets)
- **Trust & Safety** (Report user with categorized reasons, bidirectional Block/Unblock, Notification Center `/notifications`, Settings `/settings`)

## Quick Start

```bash
cd telegram_bot
copy .env.example .env
# Edit .env and set BOT_TOKEN from @BotFather

.venv\Scripts\python.exe -m app.bot
```

## Run Tests

```bash
cd telegram_bot
.venv\Scripts\pytest.exe
```
