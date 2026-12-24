/**
 * neon-db.js — Neon Postgres + S3 Object Storage persistence layer
 *
 * Uses DATABASE_URL (pooled) from .env.local for application queries and
 * AWS_* env vars injected by `neon deploy` for Neon Object Storage (`assets` bucket).
 */
'use strict';

const path = require('path');
require('dotenv').config({ path: path.resolve(__dirname, '../.env.local') });
require('dotenv').config({ path: path.resolve(__dirname, '.env') });

const { Pool } = require('pg');
const {
  S3Client,
  PutObjectCommand,
  GetObjectCommand,
  DeleteObjectCommand,
  HeadObjectCommand,
} = require('@aws-sdk/client-s3');
const { getSignedUrl } = require('@aws-sdk/s3-request-presigner');

// ─── Postgres Pool ───────────────────────────────────────────────────────────
const DATABASE_URL = process.env.DATABASE_URL;
if (!DATABASE_URL) {
  console.error('[NEON] DATABASE_URL not set — Postgres persistence disabled');
}

const POOL_OPTIONS = {
  connectionString: DATABASE_URL,
  ssl: { rejectUnauthorized: false },
  max: 10,
  idleTimeoutMillis: 30000,
  connectionTimeoutMillis: 2500,
  query_timeout: 4000,
  statement_timeout: 4000,
  keepAlive: true,
};
const pool = DATABASE_URL ? new Pool(POOL_OPTIONS) : null;
// Without a listener, a dropped idle connection would be an uncaught error.
pool?.on?.('error', (err) => console.warn('[NEON DB] Idle connection lost:', err?.message));

// After a connection problem, calls fail fast for a few seconds instead of each waiting to time out.
const OFFLINE_PAUSE_MS = 5000;
let neonOfflineUntil = 0;

function isConnectionProblem(err) {
  if (/^(08|53|57P)/.test(String(err?.code || ''))) return true; // Postgres: connection / resources / shutdown
  return /timeout|ECONNREFUSED|ECONNRESET|ENOTFOUND|EAI_AGAIN|ETIMEDOUT|EPIPE|terminated|not queryable|DB_PAUSED/i.test(
    `${err?.code || ''} ${err?.message || ''}`
  );
}

async function query(sql, params = []) {
  if (!pool) return null;
  if (Date.now() < neonOfflineUntil) {
    throw Object.assign(new Error('Database unreachable a moment ago'), { code: 'DB_PAUSED' });
  }
  try {
    const res = await pool.query(sql, params);
    neonOfflineUntil = 0;
    return res;
  } catch (err) {
    if (isConnectionProblem(err)) {
      console.warn('[NEON DB] Unreachable; pausing DB calls briefly:', err.message);
      neonOfflineUntil = Date.now() + OFFLINE_PAUSE_MS;
    } else {
      console.error('[NEON DB] Query error:', err?.message, '\nSQL:', sql.slice(0, 180));
    }
    throw err;
  }
}

// ─── Saves that survive a database outage ────────────────────────────────────
// Every save goes through write(). If the database can't be reached the save is kept and
// retried until it works. Saves with the same first parameter (the row's id) run strictly in
// order, so a retried old value can never overwrite a newer one.
const MAX_ATTEMPTS = 10; // for errors that are not connection problems
const lanes = new Map(); // row id -> { items: [{ sql, params, attempts, settle }], busy, timer }

function write(sql, params = []) {
  if (!pool) return Promise.resolve(false);
  const key = String(params[0]);
  let lane = lanes.get(key);
  if (!lane) lanes.set(key, (lane = { items: [], busy: false, timer: null }));
  return new Promise((resolve, reject) => {
    lane.items.push({ sql, params, attempts: 0, settle: { resolve, reject } });
    // Waiting for a retry: the save is kept, so the caller need not wait for it.
    if (lane.timer) release(lane);
    else runLane(key, lane);
  });
}

// Tells callers "kept, will be retried" (false), so requests don't hang during an outage.
function release(lane) {
  for (const item of lane.items) {
    item.settle?.resolve(false);
    item.settle = null;
  }
}

async function runLane(key, lane) {
  if (lane.busy) return;
  lane.busy = true;
  while (lane.items.length) {
    const item = lane.items[0];
    try {
      await query(item.sql, item.params);
      lane.items.shift();
      item.settle?.resolve(true);
    } catch (err) {
      item.attempts += 1;
      // 23503: the row this one belongs to is not saved yet (its own save is still waiting).
      const retry = isConnectionProblem(err) || (err?.code === '23503' && item.attempts < MAX_ATTEMPTS);
      if (retry) {
        release(lane);
        lane.busy = false;
        lane.timer = setTimeout(() => {
          lane.timer = null;
          runLane(key, lane);
        }, Math.min(30000, 1000 * 2 ** Math.min(item.attempts, 5)));
        return;
      }
      lane.items.shift();
      if (item.settle) item.settle.reject(err);
      else console.error('[NEON DB] A waiting save was refused and dropped:', err?.message);
    }
  }
  lane.busy = false;
  lanes.delete(key);
}

function pendingWrites() {
  const out = [];
  for (const lane of lanes.values()) for (const { sql, params } of lane.items) out.push({ sql, params });
  return out;
}

// Saves still waiting when the server last stopped (kept in the local file).
function restorePendingWrites(list) {
  for (const w of Array.isArray(list) ? list : []) {
    if (w?.sql && Array.isArray(w.params)) write(w.sql, w.params).catch(() => {});
  }
}

// Retries everything that is waiting now; resolves true once nothing is left.
async function flushWrites(maxMs) {
  const until = Date.now() + maxMs;
  while (lanes.size && Date.now() < until) {
    neonOfflineUntil = 0;
    for (const [key, lane] of lanes) {
      if (!lane.timer) continue;
      clearTimeout(lane.timer);
      lane.timer = null;
      runLane(key, lane);
    }
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  return lanes.size === 0;
}

// Checked before taking a payment, so nobody's receipt is used up while it can't be saved.
async function canSave() {
  if (!pool) return true;
  try {
    await query('SELECT 1');
    return true;
  } catch {
    return false;
  }
}

async function safeQuery(sql, params = []) {
  try {
    return await query(sql, params);
  } catch {
    return null;
  }
}

// ─── S3 / Neon Object Storage Client ─────────────────────────────────────────
const BUCKET = process.env.NEON_STORAGE_BUCKET || 'assets';
const S3_ENDPOINT = process.env.AWS_ENDPOINT_URL_S3;
const S3_REGION = process.env.AWS_REGION || 'us-east-2';

const s3 =
  process.env.AWS_ACCESS_KEY_ID && process.env.AWS_SECRET_ACCESS_KEY && S3_ENDPOINT
    ? new S3Client({
      region: S3_REGION,
      endpoint: S3_ENDPOINT,
      forcePathStyle: true,
      credentials: {
        accessKeyId: process.env.AWS_ACCESS_KEY_ID,
        secretAccessKey: process.env.AWS_SECRET_ACCESS_KEY,
      },
    })
    : null;

if (!s3) {
  console.warn('[NEON S3] S3 credentials or endpoint missing — object storage disabled');
}

// ─── Schema Init ─────────────────────────────────────────────────────────────
async function ensureSchema() {
  if (!pool) return;

  await query(`
    CREATE TABLE IF NOT EXISTS user_data (
      user_id             TEXT PRIMARY KEY,
      phone_number        TEXT UNIQUE NOT NULL,
      username            TEXT,
      email               TEXT,
      telegram_id         BIGINT UNIQUE,
      telegram_username   TEXT,
      telegram_first_name TEXT,
      account_status      TEXT DEFAULT 'ACTIVE',
      verification_status TEXT DEFAULT 'UNVERIFIED',
      is_verified         BOOLEAN DEFAULT FALSE,
      fayda_verified      BOOLEAN DEFAULT FALSE,
      fayda_id_number     TEXT,
      fayda_gender        TEXT,
      is_phone_verified   BOOLEAN DEFAULT TRUE,
      portal              TEXT DEFAULT '',
      has_profile         BOOLEAN DEFAULT FALSE,
      role                TEXT DEFAULT 'USER',
      photo_visibility    TEXT DEFAULT 'PUBLIC',
      created_at          TIMESTAMPTZ DEFAULT NOW(),
      updated_at          TIMESTAMPTZ DEFAULT NOW(),
      last_active_at      TIMESTAMPTZ DEFAULT NOW()
    )
  `);

  // Add new columns idempotently in case an earlier table version already exists
  await safeQuery(`ALTER TABLE user_data ADD COLUMN IF NOT EXISTS username TEXT`);
  await safeQuery(`ALTER TABLE user_data ADD COLUMN IF NOT EXISTS email TEXT`);
  await safeQuery(`ALTER TABLE user_data ADD COLUMN IF NOT EXISTS account_status TEXT DEFAULT 'ACTIVE'`);
  await safeQuery(`ALTER TABLE user_data ADD COLUMN IF NOT EXISTS is_phone_verified BOOLEAN DEFAULT TRUE`);
  await safeQuery(`ALTER TABLE user_data ADD COLUMN IF NOT EXISTS photo_visibility TEXT DEFAULT 'PUBLIC'`);
  await safeQuery(`ALTER TABLE user_data ADD COLUMN IF NOT EXISTS last_active_at TIMESTAMPTZ DEFAULT NOW()`);

  await query(`
    CREATE TABLE IF NOT EXISTS profile_data (
      user_id                TEXT PRIMARY KEY REFERENCES user_data(user_id) ON DELETE CASCADE,
      first_name             TEXT,
      middle_name            TEXT,
      last_name              TEXT,
      full_name              TEXT,
      date_of_birth          DATE,
      age                    INT,
      gender                 TEXT,
      address                TEXT,
      city                   TEXT DEFAULT 'Addis Ababa',
      nationality            TEXT DEFAULT 'Ethiopian',
      verification_reference TEXT,
      bio                    TEXT,
      relationship_goal      TEXT DEFAULT 'MARRIAGE',
      fayda_locked           BOOLEAN DEFAULT FALSE,
      extra_details          JSONB DEFAULT '{}'::jsonb,
      created_at             TIMESTAMPTZ DEFAULT NOW(),
      updated_at             TIMESTAMPTZ DEFAULT NOW()
    )
  `);

  await safeQuery(`ALTER TABLE profile_data ADD COLUMN IF NOT EXISTS middle_name TEXT`);
  await safeQuery(`ALTER TABLE profile_data ADD COLUMN IF NOT EXISTS last_name TEXT`);
  await safeQuery(`ALTER TABLE profile_data ADD COLUMN IF NOT EXISTS address TEXT`);
  await safeQuery(`ALTER TABLE profile_data ADD COLUMN IF NOT EXISTS nationality TEXT DEFAULT 'Ethiopian'`);
  await safeQuery(`ALTER TABLE profile_data ADD COLUMN IF NOT EXISTS verification_reference TEXT`);
  await safeQuery(`ALTER TABLE profile_data ADD COLUMN IF NOT EXISTS extra_details JSONB DEFAULT '{}'::jsonb`);

  await query(`
    CREATE TABLE IF NOT EXISTS user_interests_data (
      user_id           TEXT NOT NULL REFERENCES user_data(user_id) ON DELETE CASCADE,
      interest_id       TEXT NOT NULL,
      interest_name     TEXT NOT NULL,
      interest_category TEXT,
      created_at        TIMESTAMPTZ DEFAULT NOW(),
      PRIMARY KEY (user_id, interest_id)
    )
  `);

  await query(`
    CREATE TABLE IF NOT EXISTS user_preferences_data (
      user_id          TEXT PRIMARY KEY REFERENCES user_data(user_id) ON DELETE CASCADE,
      min_age          INT DEFAULT 18,
      max_age          INT DEFAULT 35,
      preferred_city   TEXT,
      preferred_gender TEXT,
      preferences_json JSONB DEFAULT '{}'::jsonb,
      updated_at       TIMESTAMPTZ DEFAULT NOW()
    )
  `);
  await safeQuery(`ALTER TABLE user_preferences_data ADD COLUMN IF NOT EXISTS preferences_json JSONB DEFAULT '{}'::jsonb`);

  await query(`
    CREATE TABLE IF NOT EXISTS photo_data (
      id           TEXT PRIMARY KEY,
      user_id      TEXT NOT NULL REFERENCES user_data(user_id) ON DELETE CASCADE,
      storage_key  TEXT UNIQUE NOT NULL,
      storage_url  TEXT,
      bucket       TEXT DEFAULT 'assets',
      mime_type    TEXT DEFAULT 'image/jpeg',
      size_bytes   INT,
      is_primary   BOOLEAN DEFAULT FALSE,
      status       TEXT DEFAULT 'APPROVED',
      metadata     JSONB DEFAULT '{}'::jsonb,
      uploaded_at  TIMESTAMPTZ DEFAULT NOW()
    )
  `);

  await safeQuery(`ALTER TABLE photo_data ADD COLUMN IF NOT EXISTS bucket TEXT DEFAULT 'assets'`);
  await safeQuery(`ALTER TABLE photo_data ADD COLUMN IF NOT EXISTS mime_type TEXT DEFAULT 'image/jpeg'`);
  await safeQuery(`ALTER TABLE photo_data ADD COLUMN IF NOT EXISTS size_bytes INT`);
  await safeQuery(`ALTER TABLE photo_data ADD COLUMN IF NOT EXISTS metadata JSONB DEFAULT '{}'::jsonb`);

  await query(`
    CREATE TABLE IF NOT EXISTS connection_requests_data (
      id                TEXT PRIMARY KEY,
      reference         TEXT NOT NULL,
      sender_id         TEXT NOT NULL REFERENCES user_data(user_id) ON DELETE CASCADE,
      receiver_id       TEXT NOT NULL REFERENCES user_data(user_id) ON DELETE CASCADE,
      sender_name       TEXT,
      target_name       TEXT,
      status            TEXT DEFAULT 'PENDING',
      amount_etb        NUMERIC(10, 2) DEFAULT 150.00,
      payment_provider  TEXT,
      payment_reference TEXT,
      created_at        TIMESTAMPTZ DEFAULT NOW(),
      responded_at      TIMESTAMPTZ,
      paid_at           TIMESTAMPTZ
    )
  `);

  await query(`
    CREATE TABLE IF NOT EXISTS conversations_data (
      id                    TEXT PRIMARY KEY,
      match_id              TEXT,
      connection_request_id TEXT,
      user_a_id             TEXT,
      user_b_id             TEXT,
      other_user_id         TEXT,
      other_user_name       TEXT,
      other_user_photo      TEXT,
      status                TEXT DEFAULT 'LOCKED',
      is_unlocked           BOOLEAN DEFAULT FALSE,
      chat_fee_etb          NUMERIC(10, 2) DEFAULT 150.00,
      last_message          TEXT,
      last_message_at       TIMESTAMPTZ DEFAULT NOW(),
      unread_count          INT DEFAULT 0,
      unlocked_contact      JSONB,
      created_at            TIMESTAMPTZ DEFAULT NOW()
    )
  `);

  await query(`
    CREATE TABLE IF NOT EXISTS messages_data (
      id                TEXT PRIMARY KEY,
      conversation_id   TEXT NOT NULL REFERENCES conversations_data(id) ON DELETE CASCADE,
      sender_id         TEXT NOT NULL,
      content           TEXT NOT NULL,
      image_storage_key TEXT,
      image_url         TEXT,
      created_at        TIMESTAMPTZ DEFAULT NOW()
    )
  `);

  await query(`
    CREATE TABLE IF NOT EXISTS payments_data (
      payment_id      TEXT PRIMARY KEY,
      conversation_id TEXT,
      user_id         TEXT,
      amount          NUMERIC(10, 2) NOT NULL,
      currency        TEXT DEFAULT 'ETB',
      provider        TEXT NOT NULL,
      phone_number    TEXT,
      transaction_ref TEXT NOT NULL,
      status          TEXT DEFAULT 'SUCCESS',
      created_at      TIMESTAMPTZ DEFAULT NOW()
    )
  `);

  await query(`
    CREATE TABLE IF NOT EXISTS photo_permissions_data (
      id           TEXT PRIMARY KEY,
      owner_id     TEXT NOT NULL REFERENCES user_data(user_id) ON DELETE CASCADE,
      requester_id TEXT NOT NULL REFERENCES user_data(user_id) ON DELETE CASCADE,
      status       TEXT DEFAULT 'PENDING',
      created_at   TIMESTAMPTZ DEFAULT NOW(),
      responded_at TIMESTAMPTZ
    )
  `);

  await query(`
    CREATE TABLE IF NOT EXISTS blocks_data (
      blocker_id   TEXT NOT NULL REFERENCES user_data(user_id) ON DELETE CASCADE,
      blocked_id   TEXT NOT NULL,
      blocked_name TEXT,
      created_at   TIMESTAMPTZ DEFAULT NOW(),
      PRIMARY KEY (blocker_id, blocked_id)
    )
  `);

  await query(`
    CREATE TABLE IF NOT EXISTS reports_data (
      id               TEXT PRIMARY KEY,
      reporter_id      TEXT,
      reported_user_id TEXT NOT NULL,
      reason           TEXT NOT NULL,
      description      TEXT,
      conversation_id  TEXT,
      status           TEXT DEFAULT 'PENDING',
      resolution_notes TEXT,
      created_at       TIMESTAMPTZ DEFAULT NOW()
    )
  `);

  await query(`
    CREATE TABLE IF NOT EXISTS posts_data (
      id                TEXT PRIMARY KEY,
      author_id         TEXT NOT NULL,
      author_name       TEXT,
      author_age        INT,
      author_city       TEXT,
      author_photo_url  TEXT,
      category          TEXT DEFAULT 'Date Idea',
      content           TEXT NOT NULL,
      image_storage_key TEXT,
      image_url         TEXT,
      likes_count       INT DEFAULT 0,
      created_at        TIMESTAMPTZ DEFAULT NOW()
    )
  `);

  await safeQuery(`CREATE INDEX IF NOT EXISTS idx_user_data_telegram ON user_data(telegram_id)`);
  await safeQuery(`CREATE INDEX IF NOT EXISTS idx_user_data_phone ON user_data(phone_number)`);
  await safeQuery(`CREATE INDEX IF NOT EXISTS idx_photo_data_user ON photo_data(user_id)`);
  await safeQuery(`CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages_data(conversation_id, created_at DESC)`);
  await safeQuery(`CREATE INDEX IF NOT EXISTS idx_conn_req_pair ON connection_requests_data(sender_id, receiver_id)`);

  // Free connection credits, and connection details that have no column of their own
  // (block / disconnect / credit state), kept as JSON.
  await safeQuery(`ALTER TABLE user_data ADD COLUMN IF NOT EXISTS connection_credits INT DEFAULT 0`);
  await safeQuery(`ALTER TABLE connection_requests_data ADD COLUMN IF NOT EXISTS extra JSONB DEFAULT '{}'::jsonb`);

  // Wallet: in-app coins (no cash-out) with a transaction log, and Agar game answers.
  await safeQuery(`ALTER TABLE user_data ADD COLUMN IF NOT EXISTS coins INT DEFAULT 0`);
  await safeQuery(`ALTER TABLE user_data ADD COLUMN IF NOT EXISTS game_answers JSONB DEFAULT '{}'::jsonb`);
  await safeQuery(`ALTER TABLE user_data ADD COLUMN IF NOT EXISTS game3d_levels JSONB DEFAULT '{}'::jsonb`);
  await query(`
    CREATE TABLE IF NOT EXISTS wallet_transactions (
      id          TEXT PRIMARY KEY,
      user_id     TEXT NOT NULL,
      delta       INT NOT NULL,
      balance     INT NOT NULL,
      type        TEXT NOT NULL,
      meta        JSONB DEFAULT '{}'::jsonb,
      created_at  TIMESTAMPTZ DEFAULT NOW()
    )
  `);
  await safeQuery(`CREATE INDEX IF NOT EXISTS idx_wallet_tx_user ON wallet_transactions(user_id, created_at)`);

  // Fayda details waiting for an admin's decision (removed once decided).
  await query(`ALTER TABLE user_data ADD COLUMN IF NOT EXISTS verification_review JSONB`);

  // Receipts of deleted accounts: only the reference, so it can't be used a second time.
  await query(`
    CREATE TABLE IF NOT EXISTS used_receipts (
      receipt_key TEXT PRIMARY KEY,
      created_at  TIMESTAMPTZ DEFAULT NOW()
    )
  `);

  await query(`
    CREATE TABLE IF NOT EXISTS game_scores (
      player_id   TEXT PRIMARY KEY,
      telegram_id BIGINT,
      player_name TEXT NOT NULL,
      total_score INT DEFAULT 0,
      last_game   TEXT,
      updated_at  TIMESTAMPTZ DEFAULT NOW()
    )
  `);

  // Explore page photo copies (clear for public photos, blurred for private ones).
  await query(`
    CREATE TABLE IF NOT EXISTS feed_photos (
      id          TEXT PRIMARY KEY,
      photo_key   TEXT UNIQUE NOT NULL,
      owner_id    TEXT,
      kind        TEXT NOT NULL,
      data        BYTEA NOT NULL,
      created_at  TIMESTAMPTZ DEFAULT NOW()
    )
  `);
  await safeQuery(`CREATE INDEX IF NOT EXISTS idx_feed_photos_owner ON feed_photos(owner_id)`);

  console.log('[NEON] Postgres schema ready');
}

// ─── User CRUD ───────────────────────────────────────────────────────────────
async function findUserByTelegramOrPhone({ telegramId, phoneNumber }) {
  if (!pool) return null;
  if (telegramId) {
    const r = await safeQuery('SELECT * FROM user_data WHERE telegram_id = $1 LIMIT 1', [String(telegramId)]);
    if (r?.rows?.[0]) return r.rows[0];
  }
  if (phoneNumber) {
    const r = await safeQuery('SELECT * FROM user_data WHERE phone_number = $1 LIMIT 1', [phoneNumber]);
    if (r?.rows?.[0]) return r.rows[0];
  }
  return null;
}

async function upsertUser(userData) {
  if (!pool) return;
  const {
    id,
    user_id,
    phoneNumber,
    phone_number,
    username,
    email,
    telegramUserId,
    telegramId,
    telegram_id,
    telegramUsername,
    telegram_username,
    telegramFirstName,
    telegram_first_name,
    accountStatus,
    verificationStatus,
    verification_status,
    isVerified,
    is_verified,
    faydaVerified,
    fayda_verified,
    faydaIdNumber,
    fayda_id_number,
    faydaGender,
    fayda_gender,
    faydaProfile,
    isPhoneVerified,
    portal,
    hasProfile,
    has_profile,
    role,
    photoVisibility,
  } = userData;

  const uid = user_id || id;
  const phone = phone_number || phoneNumber;
  if (!uid || !phone) return;

  const tgId = telegram_id || telegramId || telegramUserId || null;
  const tgUser = telegram_username || telegramUsername || null;
  const tgFirst = telegram_first_name || telegramFirstName || null;
  const gender = fayda_gender || faydaGender || faydaProfile?.gender || null;

  await write(
    `
    INSERT INTO user_data (
      user_id, phone_number, username, email, telegram_id, telegram_username, telegram_first_name,
      account_status, verification_status, is_verified, fayda_verified, fayda_id_number, fayda_gender,
      is_phone_verified, portal, has_profile, role, photo_visibility, updated_at, last_active_at
    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,NOW(),NOW())
    ON CONFLICT (user_id) DO UPDATE SET
      phone_number        = EXCLUDED.phone_number,
      username            = COALESCE(EXCLUDED.username, user_data.username),
      email               = COALESCE(EXCLUDED.email, user_data.email),
      telegram_id         = COALESCE(EXCLUDED.telegram_id, user_data.telegram_id),
      telegram_username   = COALESCE(EXCLUDED.telegram_username, user_data.telegram_username),
      telegram_first_name = COALESCE(EXCLUDED.telegram_first_name, user_data.telegram_first_name),
      account_status      = COALESCE(EXCLUDED.account_status, user_data.account_status),
      verification_status = EXCLUDED.verification_status,
      is_verified         = EXCLUDED.is_verified OR user_data.is_verified,
      fayda_verified      = EXCLUDED.fayda_verified OR user_data.fayda_verified,
      fayda_id_number     = COALESCE(EXCLUDED.fayda_id_number, user_data.fayda_id_number),
      fayda_gender        = COALESCE(EXCLUDED.fayda_gender, user_data.fayda_gender),
      is_phone_verified   = EXCLUDED.is_phone_verified OR user_data.is_phone_verified,
      portal              = CASE WHEN EXCLUDED.portal <> '' THEN EXCLUDED.portal ELSE user_data.portal END,
      has_profile         = EXCLUDED.has_profile OR user_data.has_profile,
      role                = COALESCE(EXCLUDED.role, user_data.role),
      photo_visibility    = COALESCE(EXCLUDED.photo_visibility, user_data.photo_visibility),
      updated_at          = NOW(),
      last_active_at      = NOW()
  `,
    [
      uid,
      phone,
      username || tgUser || null,
      email || null,
      tgId ? String(tgId) : null,
      tgUser,
      tgFirst,
      accountStatus || 'ACTIVE',
      verification_status || verificationStatus || 'UNVERIFIED',
      Boolean(is_verified ?? isVerified),
      Boolean(fayda_verified ?? faydaVerified),
      fayda_id_number || faydaIdNumber || null,
      gender ? String(gender).toUpperCase() : null,
      isPhoneVerified !== undefined ? Boolean(isPhoneVerified) : true,
      portal || '',
      Boolean(has_profile ?? hasProfile),
      role || 'USER',
      photoVisibility || 'PUBLIC',
    ]
  );
}

async function setVerificationReview(userId, review) {
  if (!pool || !userId) return;
  await write('UPDATE user_data SET verification_review = $2, updated_at = NOW() WHERE user_id = $1', [
    userId,
    review ? JSON.stringify(review) : null,
  ]);
}

// Removes everything that belongs to a person. Kept, without their identity: receipt references,
// payment amounts, and safety reports made about them. Every step is a queued save, so a
// database problem delays the deletion but can't leave it half done.
async function deleteUserAccount(userId, { telegramId = null, receiptKeys = [] } = {}) {
  if (!pool || !userId) return;
  const theirChats = `
    SELECT c.id FROM conversations_data c
    LEFT JOIN connection_requests_data r ON r.id = c.connection_request_id
    WHERE $1 IN (r.sender_id, r.receiver_id, c.other_user_id, c.user_a_id, c.user_b_id)
       OR EXISTS (SELECT 1 FROM messages_data m WHERE m.conversation_id = c.id AND m.sender_id = $1)`;
  const files = await query(
    `SELECT storage_key AS key FROM photo_data WHERE user_id = $1
     UNION SELECT image_storage_key FROM posts_data WHERE author_id = $1
     UNION SELECT image_storage_key FROM messages_data WHERE conversation_id IN (${theirChats})`,
    [userId]
  ).catch((err) => {
    console.error('[DELETE ACCOUNT] Could not list files:', err.message);
    return null;
  });

  const steps = receiptKeys.map((key) =>
    write('INSERT INTO used_receipts (receipt_key) VALUES ($1) ON CONFLICT DO NOTHING', [key])
  );
  for (const sql of [
    `DELETE FROM conversations_data WHERE id IN (${theirChats})`,
    'DELETE FROM posts_data WHERE author_id = $1',
    'UPDATE payments_data SET user_id = NULL, phone_number = NULL, conversation_id = NULL WHERE user_id = $1',
    'DELETE FROM wallet_transactions WHERE user_id = $1',
    'UPDATE reports_data SET reporter_id = NULL WHERE reporter_id = $1',
    'UPDATE blocks_data SET blocked_name = NULL WHERE blocked_id = $1', // the block itself stays, in case they come back
    'DELETE FROM feed_photos WHERE owner_id = $1',
    'DELETE FROM user_data WHERE user_id = $1',
  ]) steps.push(write(sql, [userId]));
  if (telegramId) steps.push(write('DELETE FROM game_scores WHERE player_id = $1', [String(telegramId)]));
  const results = await Promise.allSettled(steps);
  for (const r of results) if (r.status === 'rejected') console.error('[DELETE ACCOUNT] Step failed:', r.reason?.message);

  for (const row of files?.rows || []) {
    if (row.key) await deleteFromS3(row.key).catch((err) => console.error('[DELETE ACCOUNT] File not removed:', err?.message));
  }
}

// ─── Profile CRUD ─────────────────────────────────────────────────────────────
async function upsertProfile(profileData) {
  if (!pool) return;
  const uid = profileData.user_id || profileData.userId;
  if (!uid) return;

  const knownKeys = new Set([
    'userId', 'user_id', 'firstName', 'first_name', 'middleName', 'middle_name',
    'lastName', 'last_name', 'fullName', 'full_name', 'dateOfBirth', 'date_of_birth',
    'age', 'gender', 'address', 'city', 'nationality', 'verificationReference',
    'verification_reference', 'bio', 'relationshipGoal', 'relationship_goal',
    'faydaLocked', 'fayda_locked', 'isVerified', 'faydaVerified', 'faydaIdNumber',
    'interests', 'photos', 'primaryPhoto', 'photoVisibility', 'isPrivatePhoto',
  ]);
  const extraDetails = {};
  for (const [k, v] of Object.entries(profileData)) {
    if (!knownKeys.has(k) && v !== undefined) extraDetails[k] = v;
  }

  await write(
    `
    INSERT INTO profile_data (
      user_id, first_name, middle_name, last_name, full_name,
      date_of_birth, age, gender, address, city, nationality,
      verification_reference, bio, relationship_goal, fayda_locked, extra_details, updated_at
    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,NOW())
    ON CONFLICT (user_id) DO UPDATE SET
      first_name             = COALESCE(EXCLUDED.first_name, profile_data.first_name),
      middle_name            = COALESCE(EXCLUDED.middle_name, profile_data.middle_name),
      last_name              = COALESCE(EXCLUDED.last_name, profile_data.last_name),
      full_name              = COALESCE(EXCLUDED.full_name, profile_data.full_name),
      date_of_birth          = COALESCE(EXCLUDED.date_of_birth, profile_data.date_of_birth),
      age                    = COALESCE(EXCLUDED.age, profile_data.age),
      gender                 = COALESCE(EXCLUDED.gender, profile_data.gender),
      address                = COALESCE(EXCLUDED.address, profile_data.address),
      city                   = COALESCE(EXCLUDED.city, profile_data.city),
      nationality            = COALESCE(EXCLUDED.nationality, profile_data.nationality),
      verification_reference = COALESCE(EXCLUDED.verification_reference, profile_data.verification_reference),
      bio                    = COALESCE(EXCLUDED.bio, profile_data.bio),
      relationship_goal      = COALESCE(EXCLUDED.relationship_goal, profile_data.relationship_goal),
      fayda_locked           = EXCLUDED.fayda_locked OR profile_data.fayda_locked,
      extra_details          = COALESCE(profile_data.extra_details, '{}'::jsonb) || EXCLUDED.extra_details,
      updated_at             = NOW()
  `,
    [
      uid,
      profileData.first_name ?? profileData.firstName ?? null,
      profileData.middle_name ?? profileData.middleName ?? null,
      profileData.last_name ?? profileData.lastName ?? null,
      profileData.full_name ?? profileData.fullName ?? null,
      profileData.date_of_birth ?? profileData.dateOfBirth ?? null,
      profileData.age ?? null,
      profileData.gender ? String(profileData.gender).toUpperCase() : null,
      profileData.address ?? null,
      profileData.city ?? 'Addis Ababa',
      profileData.nationality ?? 'Ethiopian',
      profileData.verification_reference ?? profileData.verificationReference ?? null,
      profileData.bio ?? null,
      profileData.relationship_goal ?? profileData.relationshipGoal ?? 'MARRIAGE',
      Boolean(profileData.fayda_locked ?? profileData.faydaLocked),
      JSON.stringify(extraDetails),
    ]
  );
}

// ─── Interests ───────────────────────────────────────────────────────────────
async function setUserInterests(userId, interests) {
  if (!pool || !userId) return;
  await write('DELETE FROM user_interests_data WHERE user_id = $1', [userId]);
  for (const it of interests || []) {
    const id = String(typeof it === 'object' ? it.id || it.name : it);
    const name = String(typeof it === 'object' ? it.name || it.id : it);
    const category = typeof it === 'object' ? it.category || null : null;
    await write(
      `
      INSERT INTO user_interests_data (user_id, interest_id, interest_name, interest_category)
      VALUES ($1,$2,$3,$4) ON CONFLICT (user_id, interest_id) DO UPDATE SET
        interest_name = EXCLUDED.interest_name,
        interest_category = EXCLUDED.interest_category
    `,
      [userId, id, name, category]
    );
  }
}

// ─── Preferences ─────────────────────────────────────────────────────────────
async function upsertPreferences(userId, prefs) {
  if (!pool || !userId) return;
  const jsonPayload = { ...(prefs || {}) };
  await write(
    `
    INSERT INTO user_preferences_data (user_id, min_age, max_age, preferred_city, preferred_gender, preferences_json, updated_at)
    VALUES ($1,$2,$3,$4,$5,$6,NOW())
    ON CONFLICT (user_id) DO UPDATE SET
      min_age          = COALESCE(EXCLUDED.min_age, user_preferences_data.min_age),
      max_age          = COALESCE(EXCLUDED.max_age, user_preferences_data.max_age),
      preferred_city   = COALESCE(EXCLUDED.preferred_city, user_preferences_data.preferred_city),
      preferred_gender = COALESCE(EXCLUDED.preferred_gender, user_preferences_data.preferred_gender),
      preferences_json = COALESCE(user_preferences_data.preferences_json, '{}'::jsonb) || EXCLUDED.preferences_json,
      updated_at       = NOW()
  `,
    [
      userId,
      prefs.minAge ?? 18,
      prefs.maxAge ?? 35,
      prefs.preferredCity ?? null,
      prefs.preferredGender ?? null,
      JSON.stringify(jsonPayload),
    ]
  );
}

// ─── Photos & S3 Object Storage ──────────────────────────────────────────────
async function getPresignedUploadUrl(key, mimeType = 'image/jpeg') {
  if (!s3) return null;
  const cmd = new PutObjectCommand({
    Bucket: BUCKET,
    Key: key,
    ContentType: mimeType,
  });
  return getSignedUrl(s3, cmd, { expiresIn: 3600 });
}

async function getPresignedDownloadUrl(key, expiresIn = 604800) {
  if (!s3 || !key) return key ? `${S3_ENDPOINT || ''}/${BUCKET}/${key}` : null;
  const cmd = new GetObjectCommand({ Bucket: BUCKET, Key: key });
  return getSignedUrl(s3, cmd, { expiresIn });
}

// Stable photo link: points at the backend's redirect route, which signs a fresh
// short-lived URL on every view, so stored links never expire.
function publicBaseUrl() {
  if (process.env.PUBLIC_BASE_URL) return process.env.PUBLIC_BASE_URL.replace(/\/+$/, '');
  if (process.env.RAILWAY_PUBLIC_DOMAIN) return `https://${process.env.RAILWAY_PUBLIC_DOMAIN}`;
  return '';
}

async function getPhotoUrl(key) {
  if (!key) return null;
  const base = publicBaseUrl();
  if (base) return `${base}/api/v1/photos/file/${key}`;
  return getPresignedDownloadUrl(key, 604800);
}

async function uploadBufferToS3(key, buffer, mimeType = 'image/jpeg') {
  if (!s3) return null;
  await s3.send(
    new PutObjectCommand({
      Bucket: BUCKET,
      Key: key,
      Body: buffer,
      ContentType: mimeType,
    })
  );
  return getPresignedDownloadUrl(key);
}

async function objectExistsInS3(key) {
  if (!s3 || !key) return false;
  try {
    await s3.send(new HeadObjectCommand({ Bucket: BUCKET, Key: key }));
    return true;
  } catch {
    return false;
  }
}

async function deleteFromS3(key) {
  if (!s3 || !key) return;
  await s3.send(new DeleteObjectCommand({ Bucket: BUCKET, Key: key }));
}

async function savePhotoRecord(photoData) {
  if (!pool) return;
  const { id, user_id, storage_key, storage_url, mime_type, size_bytes, is_primary, metadata } = photoData;
  if (is_primary) {
    await write('UPDATE photo_data SET is_primary = FALSE WHERE user_id = $1', [user_id]);
  }
  await write(
    `
    INSERT INTO photo_data (id, user_id, storage_key, storage_url, bucket, mime_type, size_bytes, is_primary, status, metadata, uploaded_at)
    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,'APPROVED',$9,NOW())
    ON CONFLICT (id) DO UPDATE SET
      storage_url = EXCLUDED.storage_url,
      mime_type   = COALESCE(EXCLUDED.mime_type, photo_data.mime_type),
      size_bytes  = COALESCE(EXCLUDED.size_bytes, photo_data.size_bytes),
      is_primary  = EXCLUDED.is_primary,
      metadata    = photo_data.metadata || EXCLUDED.metadata,
      status      = 'APPROVED'
  `,
    [
      id,
      user_id,
      storage_key,
      storage_url || null,
      BUCKET,
      mime_type || 'image/jpeg',
      size_bytes || null,
      Boolean(is_primary),
      JSON.stringify(metadata || {}),
    ]
  );
}

async function getUserPhotos(userId) {
  if (!pool) return [];
  const r = await safeQuery('SELECT * FROM photo_data WHERE user_id = $1 ORDER BY uploaded_at DESC', [userId]);
  return r?.rows || [];
}

async function deletePhotoRecord(photoId, userId) {
  if (!pool) return null;
  const r = await safeQuery('DELETE FROM photo_data WHERE id = $1 AND user_id = $2 RETURNING storage_key', [
    photoId,
    userId,
  ]);
  const key = r?.rows?.[0]?.storage_key;
  if (key) await deleteFromS3(key).catch(() => { });
  return key || null;
}

// ─── Connections, Conversations, Messages, Payments, Safety, Posts ───────────
async function upsertConnectionRequest(reqObj) {
  if (!pool) return;
  await write(
    `
    INSERT INTO connection_requests_data (
      id, reference, sender_id, receiver_id, sender_name, target_name, status,
      amount_etb, payment_provider, payment_reference, created_at, responded_at, paid_at, extra
    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
    ON CONFLICT (id) DO UPDATE SET
      status            = EXCLUDED.status,
      extra             = EXCLUDED.extra,
      payment_provider  = COALESCE(EXCLUDED.payment_provider, connection_requests_data.payment_provider),
      payment_reference = COALESCE(EXCLUDED.payment_reference, connection_requests_data.payment_reference),
      responded_at      = COALESCE(EXCLUDED.responded_at, connection_requests_data.responded_at),
      paid_at           = COALESCE(EXCLUDED.paid_at, connection_requests_data.paid_at)
  `,
    [
      reqObj.id,
      reqObj.reference,
      reqObj.senderId,
      reqObj.receiverId,
      reqObj.senderName || null,
      reqObj.targetName || null,
      reqObj.status || 'PENDING',
      reqObj.amountEtb || 150.0,
      reqObj.paymentProvider || null,
      reqObj.paymentReference || null,
      reqObj.createdAt || new Date().toISOString(),
      reqObj.respondedAt || null,
      reqObj.paidAt || null,
      JSON.stringify(connectionExtra(reqObj)),
    ]
  );
}

const CONNECTION_EXTRA_KEYS = [
  'paymentReceiptBank', 'disconnectedAt', 'disconnectedBy', 'blockedAt', 'blockedBy',
  'creditPending', 'creditDueAt', 'creditOutcome', 'creditDecidedAt',
];
function connectionExtra(reqObj) {
  const extra = {};
  for (const key of CONNECTION_EXTRA_KEYS) {
    if (reqObj[key] !== undefined) extra[key] = reqObj[key];
  }
  return extra;
}

async function setUserCredits(userId, credits) {
  if (!userId) return;
  await write('UPDATE user_data SET connection_credits = $2, updated_at = NOW() WHERE user_id = $1', [
    userId,
    Math.max(0, Number(credits) || 0),
  ]);
}

async function recordWalletTx(tx) {
  if (!pool || !tx || !tx.userId) return;
  // Both queued at once: awaiting the first would let two transactions store their balances out of order.
  const saved = write(
    `INSERT INTO wallet_transactions (id, user_id, delta, balance, type, meta, created_at)
     VALUES ($1,$2,$3,$4,$5,$6,$7) ON CONFLICT (id) DO NOTHING`,
    [tx.id, tx.userId, tx.delta, tx.balance, tx.type, JSON.stringify(tx.meta || {}), tx.createdAt]
  );
  await Promise.all([saved, write('UPDATE user_data SET coins = $2, updated_at = NOW() WHERE user_id = $1', [tx.userId, tx.balance])]);
}

async function setGame3dProgress(userId, levels) {
  if (!pool || !userId) return;
  await write('UPDATE user_data SET game3d_levels = $2, updated_at = NOW() WHERE user_id = $1', [userId, JSON.stringify(levels || {})]);
}

async function setGameAnswers(userId, answers) {
  if (!pool || !userId) return;
  await write('UPDATE user_data SET game_answers = $2, updated_at = NOW() WHERE user_id = $1', [
    userId,
    JSON.stringify(answers || {}),
  ]);
}

async function upsertConversation(conv) {
  if (!pool) return;
  await write(
    `
    INSERT INTO conversations_data (
      id, match_id, connection_request_id, other_user_id, other_user_name, other_user_photo,
      status, is_unlocked, chat_fee_etb, last_message, last_message_at, unread_count, unlocked_contact
    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
    ON CONFLICT (id) DO UPDATE SET
      status           = EXCLUDED.status,
      is_unlocked      = EXCLUDED.is_unlocked,
      last_message     = COALESCE(EXCLUDED.last_message, conversations_data.last_message),
      last_message_at  = COALESCE(EXCLUDED.last_message_at, conversations_data.last_message_at),
      unread_count     = EXCLUDED.unread_count,
      unlocked_contact = COALESCE(EXCLUDED.unlocked_contact, conversations_data.unlocked_contact)
  `,
    [
      conv.id,
      conv.matchId || null,
      conv.connectionRequestId || null,
      conv.otherUserId || null,
      conv.otherUserName || null,
      conv.otherUserPhoto || null,
      conv.status || 'LOCKED',
      Boolean(conv.isUnlocked),
      conv.chatFeeEtb || 150.0,
      conv.lastMessage || null,
      conv.lastMessageAt || new Date().toISOString(),
      conv.unreadCount || 0,
      conv.unlockedContact ? JSON.stringify(conv.unlockedContact) : null,
    ]
  );
}

async function insertMessage(msg) {
  if (!pool) return;
  await write(
    `
    INSERT INTO messages_data (id, conversation_id, sender_id, content, image_storage_key, image_url, created_at)
    VALUES ($1,$2,$3,$4,$5,$6,$7)
    ON CONFLICT (id) DO NOTHING
  `,
    [
      msg.id,
      msg.conversationId,
      msg.senderId,
      msg.content,
      msg.imageStorageKey || null,
      msg.imageUrl || null,
      msg.createdAt || new Date().toISOString(),
    ]
  );
}

async function insertPayment(pay) {
  if (!pool) return;
  await write(
    `
    INSERT INTO payments_data (
      payment_id, conversation_id, user_id, amount, currency, provider, phone_number, transaction_ref, status, created_at
    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
    ON CONFLICT (payment_id) DO UPDATE SET status = EXCLUDED.status
  `,
    [
      pay.paymentId,
      pay.conversationId || null,
      pay.userId || null,
      pay.amount || 150.0,
      pay.currency || 'ETB',
      pay.provider || 'TELEBIRR',
      pay.phoneNumber || null,
      pay.transactionRef || '',
      pay.status || 'SUCCESS',
      pay.createdAt || new Date().toISOString(),
    ]
  );
}

async function upsertPhotoPermission(perm) {
  if (!pool) return;
  await write(
    `
    INSERT INTO photo_permissions_data (id, owner_id, requester_id, status, created_at, responded_at)
    VALUES ($1,$2,$3,$4,$5,$6)
    ON CONFLICT (id) DO UPDATE SET
      status = EXCLUDED.status,
      responded_at = EXCLUDED.responded_at
  `,
    [perm.id, perm.ownerId, perm.requesterId, perm.status, perm.createdAt, perm.respondedAt || null]
  );
}

async function upsertBlock(blockerId, blockedId, blockedName = null) {
  if (!pool || !blockerId || !blockedId) return;
  await write(
    `
    INSERT INTO blocks_data (blocker_id, blocked_id, blocked_name)
    VALUES ($1,$2,$3) ON CONFLICT (blocker_id, blocked_id) DO NOTHING
  `,
    [blockerId, blockedId, blockedName]
  );
}

async function removeBlock(blockerId, blockedId) {
  if (!pool || !blockerId || !blockedId) return;
  await write('DELETE FROM blocks_data WHERE blocker_id = $1 AND blocked_id = $2', [blockerId, blockedId]);
}

async function upsertReport(rep) {
  if (!pool) return;
  await write(
    `
    INSERT INTO reports_data (id, reporter_id, reported_user_id, reason, description, conversation_id, status, resolution_notes, created_at)
    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
    ON CONFLICT (id) DO UPDATE SET
      status = EXCLUDED.status,
      resolution_notes = EXCLUDED.resolution_notes
  `,
    [
      rep.id,
      rep.reporterId || null,
      rep.reportedUserId,
      rep.reason,
      rep.description || '',
      rep.conversationId || null,
      rep.status || 'PENDING',
      rep.resolutionNotes || '',
      rep.createdAt || new Date().toISOString(),
    ]
  );
}

async function upsertPost(post) {
  if (!pool) return;
  await write(
    `
    INSERT INTO posts_data (
      id, author_id, author_name, author_age, author_city, author_photo_url,
      category, content, image_storage_key, image_url, likes_count, created_at
    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
    ON CONFLICT (id) DO UPDATE SET
      likes_count = EXCLUDED.likes_count,
      image_url   = COALESCE(EXCLUDED.image_url, posts_data.image_url)
  `,
    [
      post.id,
      post.authorId,
      post.authorName || null,
      post.authorAge || null,
      post.authorCity || null,
      post.authorPhotoUrl || null,
      post.category || 'Date Idea',
      post.content,
      post.imageStorageKey || null,
      post.imageUrl || null,
      post.likesCount || 0,
      post.createdAt || new Date().toISOString(),
    ]
  );
}

// ─── Hydrate State from Neon on Server Startup ───────────────────────────────
// Everything is read first and only then put into memory, so a failure part-way changes nothing.
// Throws on failure: the caller must not serve anyone until this has worked.
async function readAllTables() {
  const loader = new Pool({ ...POOL_OPTIONS, max: 1, query_timeout: 60000, statement_timeout: 60000 });
  loader.on?.('error', () => {});
  try {
    const read = (sql) => loader.query(sql);
    return {
      usersRes: await read('SELECT * FROM user_data'),
      photosRes: await read('SELECT * FROM photo_data ORDER BY uploaded_at DESC'),
      profilesRes: await read('SELECT * FROM profile_data'),
      intRes: await read('SELECT * FROM user_interests_data'),
      prefsRes: await read('SELECT * FROM user_preferences_data'),
      connRes: await read('SELECT * FROM connection_requests_data'),
      convRes: await read('SELECT * FROM conversations_data'),
      msgRes: await read('SELECT * FROM messages_data ORDER BY created_at ASC'),
      payRes: await read('SELECT * FROM payments_data'),
      permRes: await read('SELECT * FROM photo_permissions_data'),
      blkRes: await read('SELECT * FROM blocks_data'),
      repRes: await read('SELECT * FROM reports_data ORDER BY created_at DESC'),
      // Top-ups are kept for good: they prove a receipt was already used.
      txRes: await read(
        `SELECT * FROM wallet_transactions WHERE type = 'TOPUP' OR created_at > NOW() - INTERVAL '30 days' ORDER BY created_at`
      ),
      postRes: await read('SELECT * FROM posts_data ORDER BY created_at DESC'),
      receiptRes: await read('SELECT receipt_key FROM used_receipts'),
    };
  } finally {
    await loader.end?.().catch(() => {});
  }
}

async function hydrateStateFromNeon(state, postsArr) {
  if (!pool) return;
  const {
    usersRes, photosRes, profilesRes, intRes, prefsRes, connRes, convRes, msgRes, payRes, permRes, blkRes, repRes, txRes,
    postRes, receiptRes,
  } = await readAllTables();
  {
    // The database is the truth; drop lists loaded from the local file so nothing appears twice.
    state.messages.clear();
    state.walletTx.clear();
    state.reports.length = 0;
    postsArr.length = 0;
    for (const row of receiptRes.rows) state.usedReceipts.add(row.receipt_key);

    for (const row of usersRes.rows) {
      const uid = row.user_id;
      state.users.set(uid, {
        id: uid,
        phoneNumber: row.phone_number,
        username: row.username || row.telegram_username || null,
        email: row.email || null,
        telegramId: row.telegram_id ? String(row.telegram_id) : null,
        telegramUserId: row.telegram_id ? String(row.telegram_id) : null,
        telegramUsername: row.telegram_username || null,
        telegramFirstName: row.telegram_first_name || null,
        accountStatus: row.account_status || 'ACTIVE',
        verificationStatus: row.verification_status || 'UNVERIFIED',
        isVerified: Boolean(row.is_verified),
        faydaVerified: Boolean(row.fayda_verified),
        faydaIdNumber: row.fayda_id_number || null,
        faydaProfile: row.fayda_gender ? { gender: row.fayda_gender } : null,
        isPhoneVerified: Boolean(row.is_phone_verified),
        portal: row.portal || '',
        hasProfile: Boolean(row.has_profile),
        role: row.role || 'USER',
        connectionCredits: Number(row.connection_credits || 0),
        coins: Math.max(0, Number(row.coins || 0)),
        verificationReview: row.verification_review || null,
        createdAt: row.created_at,
        updatedAt: row.updated_at,
      });
      if (row.game3d_levels && typeof row.game3d_levels === 'object' && Object.keys(row.game3d_levels).length) {
        state.game3d.set(uid, row.game3d_levels);
      }
      if (state.gameAnswers && row.game_answers && typeof row.game_answers === 'object' && Object.keys(row.game_answers).length) {
        state.gameAnswers.set(uid, row.game_answers);
      }
      if (row.photo_visibility) {
        state.photoPrivacy.set(uid, row.photo_visibility);
      }
    }

    const photosByUser = new Map();
    for (const ph of photosRes.rows) {
      let signedUrl = ph.storage_url || '';
      if (ph.storage_key && s3) {
        try {
          signedUrl = await getPhotoUrl(ph.storage_key);
        } catch {
          // keep stored URL as fallback
        }
      }
      const photoObj = {
        id: ph.id,
        userId: ph.user_id,
        storageKey: ph.storage_key,
        url: signedUrl,
        bucket: ph.bucket || BUCKET,
        mimeType: ph.mime_type || 'image/jpeg',
        sizeBytes: ph.size_bytes || null,
        isPrimary: Boolean(ph.is_primary),
        status: ph.status || 'APPROVED',
        uploadedAt: ph.uploaded_at,
      };
      if (!photosByUser.has(ph.user_id)) photosByUser.set(ph.user_id, []);
      photosByUser.get(ph.user_id).push(photoObj);
    }

    for (const row of profilesRes.rows) {
      const uid = row.user_id;
      const user = state.users.get(uid) || {};
      const userPhotos = photosByUser.get(uid) || [];
      const extra = row.extra_details && typeof row.extra_details === 'object' ? row.extra_details : {};
      state.profiles.set(uid, {
        ...extra,
        userId: uid,
        firstName: row.first_name || 'Member',
        middleName: row.middle_name || null,
        lastName: row.last_name || null,
        fullName: row.full_name || row.first_name || 'Member',
        dateOfBirth: row.date_of_birth ? new Date(row.date_of_birth).toISOString().slice(0, 10) : null,
        age: row.age ?? null,
        gender: row.gender || null,
        address: row.address || row.city || 'Addis Ababa',
        city: row.city || 'Addis Ababa',
        nationality: row.nationality || 'Ethiopian',
        verificationReference: row.verification_reference || null,
        bio: row.bio || '',
        relationshipGoal: row.relationship_goal || 'MARRIAGE',
        faydaLocked: Boolean(row.fayda_locked),
        isVerified: Boolean(user.isVerified),
        faydaVerified: Boolean(user.faydaVerified),
        faydaIdNumber: user.faydaIdNumber || null,
        interests: [],
        photos: userPhotos,
        primaryPhoto: userPhotos.find((p) => p.isPrimary) || userPhotos[0] || null,
      });
    }

    for (const row of intRes.rows) {
      const prof = state.profiles.get(row.user_id);
      if (prof) {
        prof.interests = prof.interests || [];
        prof.interests.push({
          id: row.interest_id,
          name: row.interest_name,
          category: row.interest_category,
        });
      }
    }

    for (const row of prefsRes.rows) {
      const extraPrefs = row.preferences_json && typeof row.preferences_json === 'object' ? row.preferences_json : {};
      state.preferences.set(row.user_id, {
        ...extraPrefs,
        minAge: row.min_age ?? 18,
        maxAge: row.max_age ?? 35,
        preferredCity: row.preferred_city || 'Addis Ababa',
        preferredGender: row.preferred_gender || null,
      });
    }

    for (const row of connRes.rows) {
      state.connectionRequests.set(row.id, {
        id: row.id,
        reference: row.reference,
        senderId: row.sender_id,
        receiverId: row.receiver_id,
        senderName: row.sender_name,
        targetName: row.target_name,
        status: row.status,
        amountEtb: Number(row.amount_etb || 150),
        paymentProvider: row.payment_provider,
        paymentReference: row.payment_reference,
        createdAt: row.created_at,
        respondedAt: row.responded_at,
        paidAt: row.paid_at,
        ...(row.extra && typeof row.extra === 'object' ? row.extra : {}),
      });
    }

    for (const row of convRes.rows) {
      state.conversations.set(row.id, {
        id: row.id,
        matchId: row.match_id,
        connectionRequestId: row.connection_request_id,
        otherUserId: row.other_user_id,
        otherUserName: row.other_user_name,
        otherUserPhoto: row.other_user_photo,
        status: row.status,
        isUnlocked: Boolean(row.is_unlocked),
        chatFeeEtb: Number(row.chat_fee_etb || 150),
        lastMessage: row.last_message,
        lastMessageAt: row.last_message_at,
        unreadCount: row.unread_count || 0,
        unlockedContact: row.unlocked_contact || null,
      });
    }

    for (const row of msgRes.rows) {
      if (!state.messages.has(row.conversation_id)) state.messages.set(row.conversation_id, []);
      state.messages.get(row.conversation_id).push({
        id: row.id,
        conversationId: row.conversation_id,
        senderId: row.sender_id,
        content: row.content,
        text: row.content,
        imageStorageKey: row.image_storage_key || null,
        imageUrl: row.image_url || null,
        createdAt: row.created_at,
      });
    }

    for (const row of payRes.rows) {
      state.payments.set(row.payment_id, {
        paymentId: row.payment_id,
        conversationId: row.conversation_id,
        userId: row.user_id,
        amount: Number(row.amount),
        currency: row.currency,
        provider: row.provider,
        phoneNumber: row.phone_number,
        transactionRef: row.transaction_ref,
        status: row.status,
        createdAt: row.created_at,
      });
    }

    for (const row of permRes.rows) {
      state.photoPermissions.set(row.id, {
        id: row.id,
        ownerId: row.owner_id,
        requesterId: row.requester_id,
        status: row.status,
        createdAt: row.created_at,
        respondedAt: row.responded_at,
      });
    }

    for (const row of blkRes.rows) {
      if (!state.blocks.has(row.blocker_id)) state.blocks.set(row.blocker_id, new Set());
      state.blocks.get(row.blocker_id).add(row.blocked_id);
    }

    for (const row of repRes.rows) {
      state.reports.push({
        id: row.id,
        reporterId: row.reporter_id,
        reportedUserId: row.reported_user_id,
        reason: row.reason,
        description: row.description,
        conversationId: row.conversation_id,
        status: row.status,
        resolutionNotes: row.resolution_notes,
        createdAt: row.created_at,
      });
    }

    if (state.walletTx) {
      for (const row of txRes.rows) {
        const list = state.walletTx.get(row.user_id) || [];
        list.push({
          id: row.id,
          userId: row.user_id,
          delta: Number(row.delta),
          balance: Number(row.balance),
          type: row.type,
          meta: row.meta || {},
          createdAt: new Date(row.created_at).toISOString(),
        });
        state.walletTx.set(row.user_id, list);
      }
    }

    for (const row of postRes.rows) {
      let imgUrl = row.image_url || null;
      if (row.image_storage_key && s3) {
        imgUrl = await getPhotoUrl(row.image_storage_key).catch(() => imgUrl);
      }
      postsArr.push({
        id: row.id,
        authorId: row.author_id,
        authorName: row.author_name || 'Member',
        authorAge: row.author_age || 25,
        authorCity: row.author_city || 'Addis Ababa',
        authorPhotoUrl: row.author_photo_url || '',
        category: row.category || 'Date Idea',
        content: row.content,
        imageStorageKey: row.image_storage_key || null,
        imageUrl: imgUrl,
        likesCount: row.likes_count || 0,
        isLiked: false,
        createdAt: row.created_at,
      });
    }

    console.log(
      `[NEON] Hydrated ${state.users.size} users, ${state.profiles.size} profiles, ${photosRes.rows.length} photos, ${postsArr.length} posts`
    );
  }
}

async function saveGameScore({ playerId, telegramId, playerName, game, points }) {
  if (!pool || !playerId) return null;
  const r = await query(
    `
    INSERT INTO game_scores (player_id, telegram_id, player_name, total_score, last_game, updated_at)
    VALUES ($1, $2, $3, $4, $5, NOW())
    ON CONFLICT (player_id) DO UPDATE SET
      telegram_id = COALESCE(EXCLUDED.telegram_id, game_scores.telegram_id),
      player_name = EXCLUDED.player_name,
      total_score = game_scores.total_score + EXCLUDED.total_score,
      last_game   = EXCLUDED.last_game,
      updated_at  = NOW()
    RETURNING *
  `,
    [String(playerId), telegramId ? String(telegramId) : null, String(playerName || 'Player'), Number(points || 0), String(game || 'arcade')]
  );
  return r?.rows?.[0] || null;
}

async function getGameLeaderboard(limit = 10) {
  if (!pool) return [];
  const r = await safeQuery(
    'SELECT player_id, player_name, total_score, last_game, updated_at FROM game_scores ORDER BY total_score DESC LIMIT $1',
    [limit]
  );
  return (r?.rows || []).map((row) => ({
    playerId: row.player_id,
    playerName: row.player_name,
    totalScore: Number(row.total_score || 0),
    lastGame: row.last_game,
    updatedAt: row.updated_at,
  }));
}

async function checkNeonHealth() {
  const status = {
    postgres: false,
    objectStorage: Boolean(s3),
    realtime: Boolean(process.env.NEON_REALTIME_URL && process.env.NEON_REALTIME_SECRET),
    bucket: BUCKET,
    branch: process.env.NEON_BRANCH || 'production',
  };
  if (pool) {
    try {
      await pool.query('SELECT 1');
      status.postgres = true;
    } catch {
      status.postgres = false;
    }
  }
  status.savesWaiting = pendingWrites().length;
  return status;
}

// ─── Explore page photo copies ──────────────────────────────────────────────
async function saveFeedPhoto({ id, key, ownerId, kind, data }) {
  await query(
    `INSERT INTO feed_photos (id, photo_key, owner_id, kind, data) VALUES ($1,$2,$3,$4,$5)
     ON CONFLICT (photo_key) DO NOTHING`,
    [id, key, ownerId || null, kind, data]
  );
}

async function getFeedPhoto({ id, key }) {
  const res = id
    ? await query('SELECT id, photo_key, owner_id, kind, data FROM feed_photos WHERE id = $1', [id])
    : await query('SELECT id, photo_key, owner_id, kind, data FROM feed_photos WHERE photo_key = $1', [key]);
  const row = res?.rows?.[0];
  return row ? { id: row.id, key: row.photo_key, ownerId: row.owner_id, kind: row.kind, data: row.data } : null;
}

async function deleteFeedPhotosOf(ownerId) {
  if (!ownerId) return;
  await write('DELETE FROM feed_photos WHERE owner_id = $1', [ownerId]);
}

module.exports = {
  write,
  pendingWrites,
  restorePendingWrites,
  flushWrites,
  canSave,
  setVerificationReview,
  setUserCredits,
  recordWalletTx,
  setGameAnswers,
  setGame3dProgress,
  saveFeedPhoto,
  getFeedPhoto,
  deleteFeedPhotosOf,
  publicBaseUrl,
  getPhotoUrl,
  pool,
  s3,
  BUCKET,
  query,
  ensureSchema,
  findUserByTelegramOrPhone,
  upsertUser,
  deleteUserAccount,
  upsertProfile,
  setUserInterests,
  upsertPreferences,
  getPresignedUploadUrl,
  getPresignedDownloadUrl,
  uploadBufferToS3,
  objectExistsInS3,
  deleteFromS3,
  savePhotoRecord,
  getUserPhotos,
  deletePhotoRecord,
  upsertConnectionRequest,
  upsertConversation,
  insertMessage,
  insertPayment,
  upsertPhotoPermission,
  upsertBlock,
  removeBlock,
  upsertReport,
  upsertPost,
  hydrateStateFromNeon,
  saveGameScore,
  getGameLeaderboard,
  checkNeonHealth,
};
