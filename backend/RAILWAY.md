# Deploying the backend to Railway

The backend runs as `backend/standalone-server.js` (Express + Neon Postgres via `neon-db.js`).
`backend/railway.json` pins the build and start commands, so Railway does not run the
Fastify `tsc` build, which does not compile at the moment.

## 1. Create the service

1. In Railway: **New Project → Deploy from GitHub repo →** `habtshd/date`.
2. Open the service **Settings → Source → Root Directory** and set it to `backend`.
3. Railway reads `backend/railway.json` automatically. Confirm under **Settings → Deploy**:
   - Start command: `node standalone-server.js`
   - Healthcheck path: `/health`
4. Branch: deploy from `claude/railway-deployment-n7hv7k` (or `main` once merged).

## 2. Environment variables (Service → Variables)

| Name | Required | Value |
| --- | --- | --- |
| `DATABASE_URL` | yes | Neon pooled connection string (`postgresql://…?sslmode=require`) |
| `AUTH_TOKEN_SECRET` | yes | Long random string used to sign login tokens. The server refuses to start in production without it. |
| `BOT_API_SECRET` | yes | Long random string. **Set the same value on the bot service.** Logins and payments are only accepted from the bot with this secret; the server refuses to start in production without it. |
| `PUBLIC_BASE_URL` | no | The backend's public address, e.g. `https://your-api.up.railway.app`. Photos on the Explore page are served from here. Railway fills in `RAILWAY_PUBLIC_DOMAIN` automatically once the service has a public domain, so this is only needed for a custom domain. |
| `INTEREST_COST_COINS` | no | Coins it costs to send one interest (default `10`). The 150 ETB unlock after acceptance is separate. |
| `GAME_DAILY_COIN_CAP` | no | Most coins a member can earn from the Agar game per day, Ethiopian time (default `10`). |
| `ADMIN_PIN` | yes | Admin login PIN. **Do not leave the default `admin123`.** |
| `OTP_DEFAULT_CODE` | no | **Leave unset in production.** If set, the same code is accepted for every phone number. |
| `NEON_STORAGE_BUCKET` | no | Default `assets` |
| `AWS_ENDPOINT_URL_S3`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` | no | Neon object storage for uploads. Without these, uploads are disabled. |
| `NEON_REALTIME_URL`, `NEON_REALTIME_SECRET`, `NEON_BRANCH` | no | Optional realtime hookup |

`PORT` is injected by Railway. The server already reads it and listens on `0.0.0.0`.

## 3. Verify

```bash
curl https://<your-service>.up.railway.app/health
# expect: {"status":"ok", ... "neon":{"postgres":true, ...}}
```

`"postgres": false` means `DATABASE_URL` is missing or unreachable.

## Known gaps before real users

- **OTP delivery:** `/auth/send-otp` does not send an SMS. It logs the code to stdout
  (`[AUTH] SMS OTP for …`). Anyone with access to the Railway logs can read a user's OTP.
  Wire an SMS provider before launch.
- **State:** much of the app state is held in process memory and hydrated from Postgres.
  Restarts can drop in-flight state that was not persisted.
- The Telegram bot is a separate service. They are not
  covered by this config.
