/**
 * neon-db.js — Minimal Neon Postgres + S3 Object Storage layer for the Agar dating bot flowchart.
 *
 * Strictly additive schema (no destructive DROP/TRUNCATE) storing only:
 * user state (new | verified | profile_complete), verification photo, profile, and preferences.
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
} = require('@aws-sdk/client-s3');
const { getSignedUrl } = require('@aws-sdk/s3-request-presigner');

const DATABASE_URL = process.env.DATABASE_URL;
const pool = DATABASE_URL
  ? new Pool({
      connectionString: DATABASE_URL,
      ssl: { rejectUnauthorized: false },
      max: 10,
      idleTimeoutMillis: 30000,
      connectionTimeoutMillis: 10000,
    })
  : null;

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

async function ensureSchema() {
  if (!pool) return;
  await pool.query(`
    CREATE TABLE IF NOT EXISTS agar_users (
      user_id           TEXT PRIMARY KEY,
      telegram_id       TEXT UNIQUE,
      language          TEXT DEFAULT 'en',
      state             TEXT DEFAULT 'new',
      is_verified       BOOLEAN DEFAULT FALSE,
      terms_accepted    BOOLEAN DEFAULT FALSE,
      photo_file_id     TEXT,
      photo_storage_key TEXT,
      photo_url         TEXT,
      profile           JSONB DEFAULT '{}'::jsonb,
      preferences       JSONB DEFAULT '{}'::jsonb,
      created_at        TIMESTAMPTZ DEFAULT NOW(),
      updated_at        TIMESTAMPTZ DEFAULT NOW()
    )
  `);
  console.log('[NEON] agar_users schema ready');
}

async function upsertAgarUser(user) {
  if (!pool || !user?.userId) return;
  await pool.query(
    `
    INSERT INTO agar_users (
      user_id, telegram_id, language, state, is_verified, terms_accepted,
      photo_file_id, photo_storage_key, photo_url, profile, preferences, updated_at
    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,NOW())
    ON CONFLICT (user_id) DO UPDATE SET
      telegram_id       = COALESCE(EXCLUDED.telegram_id, agar_users.telegram_id),
      language          = EXCLUDED.language,
      state             = EXCLUDED.state,
      is_verified       = EXCLUDED.is_verified,
      terms_accepted    = EXCLUDED.terms_accepted,
      photo_file_id     = COALESCE(EXCLUDED.photo_file_id, agar_users.photo_file_id),
      photo_storage_key = COALESCE(EXCLUDED.photo_storage_key, agar_users.photo_storage_key),
      photo_url         = COALESCE(EXCLUDED.photo_url, agar_users.photo_url),
      profile           = EXCLUDED.profile,
      preferences       = EXCLUDED.preferences,
      updated_at        = NOW()
    `,
    [
      user.userId,
      user.telegramId ? String(user.telegramId) : null,
      user.language || 'en',
      user.state || 'new',
      Boolean(user.isVerified),
      Boolean(user.termsAccepted),
      user.photoFileId || null,
      user.photoStorageKey || null,
      user.photoUrl || null,
      JSON.stringify(user.profile || {}),
      JSON.stringify(user.preferences || {}),
    ]
  );
}

async function getPresignedDownloadUrl(key, expiresIn = 604800) {
  if (!s3 || !key) return key ? `${S3_ENDPOINT || ''}/${BUCKET}/${key}` : '';
  const cmd = new GetObjectCommand({ Bucket: BUCKET, Key: key });
  return getSignedUrl(s3, cmd, { expiresIn });
}

async function uploadBufferToS3(key, buffer, mimeType = 'image/jpeg') {
  if (!s3 || !buffer || buffer.length === 0) return '';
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

async function hydrateAgarUsers(usersMap) {
  if (!pool) return;
  try {
    const res = await pool.query('SELECT * FROM agar_users');
    for (const row of res.rows) {
      let photoUrl = row.photo_url || '';
      if (row.photo_storage_key && s3) {
        try {
          photoUrl = await getPresignedDownloadUrl(row.photo_storage_key, 604800);
        } catch {
          // keep stored url
        }
      }
      usersMap.set(row.user_id, {
        userId: row.user_id,
        telegramId: row.telegram_id ? String(row.telegram_id) : null,
        language: row.language || 'en',
        state: row.state || 'new',
        isVerified: Boolean(row.is_verified),
        termsAccepted: Boolean(row.terms_accepted),
        photoFileId: row.photo_file_id || '',
        photoStorageKey: row.photo_storage_key || '',
        photoUrl,
        profile: row.profile && typeof row.profile === 'object' ? row.profile : {},
        preferences: row.preferences && typeof row.preferences === 'object' ? row.preferences : {},
      });
    }
    console.log(`[NEON] Hydrated ${usersMap.size} Agar users`);
  } catch (err) {
    console.error('[NEON] Hydration error:', err.message);
  }
}

async function checkNeonHealth() {
  const status = {
    postgres: false,
    objectStorage: Boolean(s3),
    bucket: BUCKET,
  };
  if (pool) {
    try {
      await pool.query('SELECT 1');
      status.postgres = true;
    } catch {
      status.postgres = false;
    }
  }
  return status;
}

module.exports = {
  BUCKET,
  ensureSchema,
  upsertAgarUser,
  hydrateAgarUsers,
  uploadBufferToS3,
  getPresignedDownloadUrl,
  checkNeonHealth,
};
