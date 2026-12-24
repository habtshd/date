const fs = require('fs');
const path = require('path');
require('dotenv').config({ path: path.resolve(__dirname, '../.env.local') });
require('dotenv').config({ path: path.resolve(__dirname, '.env') });
const express = require('express');
const cors = require('cors');
const neonDb = require('./neon-db');

process.on('uncaughtException', (err) => {
  console.error('[UNCAUGHT EXCEPTION]', err);
});
process.on('unhandledRejection', (reason, promise) => {
  console.error('[UNHANDLED REJECTION]', reason);
});

const app = express();

// Logs only show the last 4 digits of a phone number.
function maskPhone(phone) {
  const digits = String(phone || '').replace(/\D/g, '');
  return digits.length >= 4 ? `***${digits.slice(-4)}` : '***';
}
const PORT = process.env.PORT || 3001;

app.use(cors({ origin: '*' }));
// Size limits: photos come as base64 JSON (about 1.33x the file size), so 12 MB fits a 9 MB photo.
// Raw bodies are only needed for direct photo uploads.
app.use(express.json({ limit: '12mb' }));
app.use(express.urlencoded({ limit: '1mb', extended: true }));
app.use('/upload', express.raw({ type: '*/*', limit: '10mb' }));

// Telegram IDs let people find and message each other directly, skipping the paid unlock.
// Only the bot (which sends notifications) may receive them; every other reply has them removed.
const TELEGRAM_ID_KEYS = new Set([
  'telegramId', 'telegram_id', 'telegramUserId', 'senderTelegramId', 'receiverTelegramId',
  'otherTelegramId', 'ownerTelegramId', 'requesterTelegramId', 'targetTelegramId', 'payerTelegramId',
]);
// Many member ids contain the Telegram ID ("usr-tg-<id>"), so callers other than the bot see a
// stand-in instead ("mbr_…") and may send it back; it is turned into the real id on arrival.
const memberIdByPublicId = new Map();
function standInFor(id) {
  return `mbr_${require('crypto').createHmac('sha256', AUTH_TOKEN_SECRET).update(`member|${id}`).digest('base64url').slice(0, 22)}`;
}
function publicMemberId(id) {
  const publicId = standInFor(id);
  memberIdByPublicId.set(publicId, String(id));
  return publicId;
}
function fromPublicIds(text) {
  return String(text).replace(/mbr_[A-Za-z0-9_-]{22}/g, (publicId) => memberIdByPublicId.get(publicId) || publicId);
}
// Only these body fields carry an id. Translating free text would let someone put a stand-in in
// their bio and read the real id in the bot.
const BODY_ID_KEYS = ['reportedUserId', 'storageKey'];
// The caller's own login token and signed upload link must reach them unchanged.
const OWN_SECRET_KEYS = new Set(['accessToken', 'refreshToken', 'uploadUrl']);
function withoutTelegramIds(value, depth = 0) {
  if (typeof value === 'string') {
    if (/^\+tg-\d+$/.test(value)) return null; // placeholder phone of someone who shared none
    return value.replace(/usr-tg-\d+/g, publicMemberId);
  }
  if (depth > 12 || value === null || typeof value !== 'object') return value;
  if (Array.isArray(value)) return value.map((v) => withoutTelegramIds(v, depth + 1));
  if (value instanceof Date || Buffer.isBuffer(value)) return value;
  const out = {};
  for (const [k, v] of Object.entries(value)) {
    if (TELEGRAM_ID_KEYS.has(k)) continue;
    if (OWN_SECRET_KEYS.has(k)) {
      out[k] = v;
      continue;
    }
    out[k] = withoutTelegramIds(v, depth + 1);
  }
  return out;
}
app.use((req, res, next) => {
  if (!isBotRequest(req)) {
    const sendJson = res.json.bind(res);
    res.json = (body) => sendJson(withoutTelegramIds(body));
    req.url = fromPublicIds(req.url);
    for (const k of BODY_ID_KEYS) if (typeof req.body?.[k] === 'string') req.body[k] = fromPublicIds(req.body[k]);
  }
  next();
});

// Route rewrite middleware: rewrite /discovery, /matches, /posts to /api/v1/*
app.use((req, res, next) => {
  if (req.url.includes('/api/v1/api/v1')) {
    req.url = req.url.replace(/\/api\/v1\/api\/v1/g, '/api/v1');
  }
  if (
    !req.url.startsWith('/api/v1') &&
    !req.url.startsWith('/health') &&
    !req.url.startsWith('/upload') &&
    !req.url.startsWith('/game')
  ) {
    req.url = '/api/v1' + (req.url.startsWith('/') ? req.url : '/' + req.url);
  }
  console.log(`[HTTP ${req.method}] ${req.url}`);
  next();
});

// Nobody is served until the members have been loaded: with an empty memory a returning member
// would look new, with no coins, and used receipts would look unused.
app.use((req, res, next) => {
  if (neonHydrated || !req.url.startsWith('/api/v1')) return next();
  res.set('Retry-After', '10');
  return res.status(503).json({
    success: false,
    error: 'BACKEND_UNAVAILABLE',
    message: 'Agar is starting up. Please try again in a minute. / አጋር በመጀመር ላይ ነው፤ እባክዎ ከአንድ ደቂቃ በኋላ ይሞክሩ።',
  });
});

// In-memory State Store
const state = {
  users: new Map(),
  profiles: new Map(),
  preferences: new Map(),
  otps: new Map(),
  otpMeta: new Map(), // phone -> { expiresAt, attempts }
  likes: new Set(),
  matches: new Map(),
  conversations: new Map(),
  messages: new Map(),
  photos: new Map(),
  verification: new Map(),
  payments: new Map(),
  reports: [],
  blocks: new Map(),
  connectionRequests: new Map(),
  photoPermissions: new Map(),
  feedPhotos: new Map(), // id -> { id, key, ownerId, kind, data } (memory cache; Neon keeps them)
  feedPhotoKeys: new Map(), // photo key -> id
  photoPrivacy: new Map(),
  notifications: new Map(),
  walletTx: new Map(), // userId -> [{ id, userId, delta, balance, type, meta, createdAt }]
  gameAnswers: new Map(), // userId -> { questionId: 'a' | 'b' }
  usedReceipts: new Set(), // receipt references of deleted accounts
  game3d: new Map(), // userId -> { coffee: '32…', house: '…' }: one digit of stars per finished level
};

function calculateAgeFromDob(dobStr) {
  if (!dobStr) return null;
  const parsed = new Date(String(dobStr).slice(0, 10) + 'T00:00:00Z');
  if (Number.isNaN(parsed.getTime())) return null;
  const now = new Date();
  let age = now.getUTCFullYear() - parsed.getUTCFullYear();
  const mDiff = now.getUTCMonth() - parsed.getUTCMonth();
  if (mDiff < 0 || (mDiff === 0 && now.getUTCDate() < parsed.getUTCDate())) {
    age -= 1;
  }
  return age >= 18 && age <= 120 ? age : null;
}

function oppositeGender(gender) {
  const g = String(gender || '').toUpperCase();
  if (g === 'MALE') return 'FEMALE';
  if (g === 'FEMALE') return 'MALE';
  return null;
}

function getLockedFaydaGender(userId) {
  const u = userId ? state.users.get(userId) : null;
  const p = userId ? state.profiles.get(userId) : null;
  const g = String(u?.faydaProfile?.gender || p?.gender || '').toUpperCase();
  return g === 'MALE' || g === 'FEMALE' ? g : null;
}

// Conversations start empty; only real matches and accepted requests create conversations.
function resetLockedConversations() {
  state.conversations.clear();
}

// ─── Signed access tokens ────────────────────────────────────────────────────
// Format: token-<userId>.<hmac>. The HMAC proves the backend issued the token, so a
// client can no longer act as another user by writing "token-<their id>".
const AUTH_TOKEN_SECRET =
  process.env.AUTH_TOKEN_SECRET || require('crypto').randomBytes(32).toString('hex');
if (!process.env.AUTH_TOKEN_SECRET && (process.env.NODE_ENV === 'production' || process.env.RAILWAY_ENVIRONMENT)) {
  throw new Error('AUTH_TOKEN_SECRET must be set in production.');
}
if (!process.env.AUTH_TOKEN_SECRET) {
  console.warn('[AUTH] AUTH_TOKEN_SECRET not set — using a random secret; tokens reset on every restart.');
}

function signUserToken(userId) {
  const id = String(userId);
  const sig = require('crypto').createHmac('sha256', AUTH_TOKEN_SECRET).update(id).digest('base64url');
  return `token-${id}.${sig}`;
}

function verifyUserToken(token) {
  const raw = String(token || '').trim();
  if (!raw.startsWith('token-')) return '';
  const body = raw.slice('token-'.length);
  const dot = body.lastIndexOf('.');
  if (dot <= 0) return '';
  const id = body.slice(0, dot);
  const expected = signUserToken(id);
  const a = Buffer.from(raw);
  const b = Buffer.from(expected);
  if (a.length !== b.length || !require('crypto').timingSafeEqual(a, b)) return '';
  // A deleted account's token stops working; only a new login through the bot makes an account.
  if (id !== 'admin:standalone' && !state.users.has(id)) return '';
  return id;
}

// Bot-only login routes: the Telegram bot proves itself with a shared secret header,
// so nobody else can get a token just by sending someone's Telegram ID.
const BOT_API_SECRET = process.env.BOT_API_SECRET || '';
if ((process.env.NODE_ENV === 'production' || process.env.RAILWAY_ENVIRONMENT) && ['admin123', '1234', '0000', '123456'].includes(String(process.env.ADMIN_PIN || ''))) {
  throw new Error('ADMIN_PIN is a default/guessable value. Set a long, unique ADMIN_PIN in production.');
}
if (!BOT_API_SECRET) {
  if (process.env.NODE_ENV === 'production' || process.env.RAILWAY_ENVIRONMENT) {
    throw new Error('BOT_API_SECRET must be set in production (the bot sends it on every request).');
  }
  console.warn('[AUTH] BOT_API_SECRET not set — bot-only routes are open to any caller (development only).');
}
function isBotRequest(req) {
  if (!BOT_API_SECRET) return true;
  const got = Buffer.from(String(req.headers['x-bot-secret'] || ''));
  const want = Buffer.from(BOT_API_SECRET);
  return got.length === want.length && require('crypto').timingSafeEqual(got, want);
}

// Payments are only accepted from the bot, because the bot is what checks the receipt
// with the bank. A user calling the API directly must not be able to unlock for free.
function rejectUnlessBot(req, res) {
  if (isBotRequest(req)) return false;
  res.status(403).json({ success: false, error: 'BOT_ONLY', message: 'Payments must be made through the Agar bot.' });
  return true;
}

// Money, credits and deletions are refused while the database is down, before anything changes,
// so a receipt is never used up for something that isn't saved.
async function refuseIfNotSaving(res) {
  if (await neonDb.canSave()) return false;
  res.status(503).json({
    success: false,
    error: 'SAVE_UNAVAILABLE',
    message: 'We can\'t save this right now, so nothing was changed. Please send it again in a few minutes. / አሁን ማስቀመጥ አልተቻለም፤ ምንም አልተቀየረም። እባክዎ ከጥቂት ደቂቃዎች በኋላ እንደገና ይላኩ።',
  });
  return true;
}

// The two people in a conversation (conversations hold both people's phone numbers).
function conversationMemberIds(conv) {
  const ids = new Set();
  const cr = state.connectionRequests.get(conv.connectionRequestId || conv.matchId || '');
  if (cr) { ids.add(cr.senderId); ids.add(cr.receiverId); }
  for (const k of ['userId', 'otherUserId', 'user1Id', 'user2Id', 'senderId', 'receiverId']) {
    if (conv[k]) ids.add(String(conv[k]));
  }
  if (Array.isArray(conv.participantIds)) conv.participantIds.forEach((x) => ids.add(String(x)));
  ids.delete(undefined); ids.delete('');
  return ids;
}

function canSeeConversation(req, conv) {
  const uid = getAuthUserId(req);
  if (!uid) return false;
  if (uid === 'admin:standalone') return true;
  return conversationMemberIds(conv).has(uid);
}

const OTP_TTL_MS = 10 * 60 * 1000;
const OTP_MAX_ATTEMPTS = 5;

// Keeps login codes from being guessed or used to spam someone's Telegram.
const OTP_SEND_RULES = { perPhone: 3, perAddress: 10, windowMs: 15 * 60 * 1000 };
const OTP_WRONG_RULES = { perPhone: 10, perAddress: 20, windowMs: 60 * 60 * 1000 };
const otpHits = new Map(); // "send|phone|…" -> timestamps
function recentOtpHits(key, windowMs) {
  const hits = (otpHits.get(key) || []).filter((t) => Date.now() - t < windowMs);
  if (hits.length) otpHits.set(key, hits);
  else otpHits.delete(key);
  return hits;
}
function otpKeys(kind, req, phoneNumber) {
  const keys = [[`${kind}|phone|${String(phoneNumber).replace(/\D/g, '')}`, 'perPhone']];
  // Every request from the bot has the bot's address, so only the phone counts there.
  if (!isBotRequest(req)) keys.push([`${kind}|address|${clientAddress(req)}`, 'perAddress']);
  return keys;
}
function otpLimitReached(kind, rules, req, phoneNumber) {
  return otpKeys(kind, req, phoneNumber).some(([key, rule]) => recentOtpHits(key, rules.windowMs).length >= rules[rule]);
}
function countOtp(kind, rules, req, phoneNumber) {
  for (const [key] of otpKeys(kind, req, phoneNumber)) {
    otpHits.set(key, [...recentOtpHits(key, rules.windowMs), Date.now()]);
  }
  if (otpHits.size > 5000) for (const key of [...otpHits.keys()]) recentOtpHits(key, OTP_WRONG_RULES.windowMs);
}
const TOO_MANY_CODES = {
  success: false,
  error: 'TOO_MANY_CODES',
  message: 'Too many attempts. Please wait a while and try again, or log in through the bot.',
};

// One fixed code for everybody is only for testing, never on the live server.
const IS_LIVE = process.env.NODE_ENV === 'production' || Boolean(process.env.RAILWAY_ENVIRONMENT);
const OTP_FIXED_CODE = IS_LIVE ? '' : process.env.OTP_DEFAULT_CODE || '';
if (IS_LIVE && process.env.OTP_DEFAULT_CODE) console.warn('[AUTH] OTP_DEFAULT_CODE is ignored in production.');

async function sendOtp(req, res) {
  const phoneNumber = String(req.body?.phoneNumber || '').trim();
  if (!phoneNumber) return res.status(400).json({ success: false, message: 'phoneNumber is required.' });
  if (
    otpLimitReached('send', OTP_SEND_RULES, req, phoneNumber) ||
    otpLimitReached('wrong', OTP_WRONG_RULES, req, phoneNumber)
  ) {
    return res.status(429).json(TOO_MANY_CODES);
  }
  countOtp('send', OTP_SEND_RULES, req, phoneNumber);
  const otpCode = OTP_FIXED_CODE || String(require('crypto').randomInt(100000, 1000000));
  rememberOtp(phoneNumber, otpCode);
  if (!OTP_FIXED_CODE && !(await deliverOtp(phoneNumber, otpCode))) {
    forgetOtp(phoneNumber);
    return res.status(503).json({
      success: false,
      message: 'Could not send the code. Please log in with Telegram (share your contact in the bot).',
    });
  }
  return res.json({ success: true, message: 'Verification code sent successfully.' });
}

function rememberOtp(phoneNumber, code) {
  state.otps.set(phoneNumber, code);
  state.otpMeta.set(phoneNumber, { expiresAt: Date.now() + OTP_TTL_MS, attempts: 0 });
}
function forgetOtp(phoneNumber) {
  state.otps.delete(phoneNumber);
  state.otpMeta.delete(phoneNumber);
}

function getAuthUserId(req) {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace(/^Bearer\s+/i, '').trim();
  return token ? verifyUserToken(token) : '';
}

function resolveUserTelegramId(userId) {
  if (!userId) return null;
  const u = state.users.get(userId);
  if (u?.telegramId) return String(u.telegramId);
  if (u?.telegramUserId) return String(u.telegramUserId);
  const p = state.profiles.get(userId);
  if (p?.telegramId) return String(p.telegramId);
  if (String(userId).startsWith('usr-tg-')) {
    const suffix = String(userId).slice(7);
    if (/^\d+$/.test(suffix)) return suffix;
  }
  return null;
}

function addNotification(userId, { type = 'INFO', title = 'Notification', body = '', data = {} } = {}) {
  if (!userId) return null;
  const list = state.notifications.get(userId) || [];
  const notif = {
    id: `notif-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    userId,
    type,
    title,
    body,
    data,
    readAt: null,
    createdAt: new Date().toISOString(),
  };
  list.unshift(notif);
  if (list.length > 50) list.length = 50;
  state.notifications.set(userId, list);
  scheduleLocalDbSave();
  return notif;
}

let neonHydrated = !neonDb.pool; // true once the members are loaded (or there is no database)
const LOCAL_DB_PATH = process.env.LOCAL_DB_PATH || path.resolve(__dirname, 'data', 'db.json');
let localSaveTimer = null;
let unsavedFromLastRun = []; // saves that were still waiting for the database when the server stopped

function saveLocalDbNow() {
  try {
    fs.mkdirSync(path.dirname(LOCAL_DB_PATH), { recursive: true });
    const snapshot = {
      users: Array.from(state.users.entries()),
      profiles: Array.from(state.profiles.entries()),
      preferences: Array.from(state.preferences.entries()),
      photos: Array.from(state.photos.entries()),
      photoPrivacy: Array.from(state.photoPrivacy.entries()),
      photoPermissions: Array.from(state.photoPermissions.entries()),
      conversations: Array.from(state.conversations.entries()),
      messages: Array.from(state.messages.entries()),
      connectionRequests: Array.from(state.connectionRequests.entries()).filter(([, r]) => r.status !== 'ACCOUNT_DELETED'),
      usedReceipts: Array.from(state.usedReceipts),
      pendingWrites: neonDb.pendingWrites(),
      payments: Array.from(state.payments.entries()),
      notifications: Array.from(state.notifications.entries()),
      blocks: Array.from(state.blocks.entries()).map(([k, s]) => [k, Array.from(s)]),
      reports: state.reports,
      likes: Array.from(state.likes),
      walletTx: Array.from(state.walletTx.entries()),
      gameAnswers: Array.from(state.gameAnswers.entries()),
      game3d: Array.from(state.game3d.entries()),
      posts,
    };
    const tmp = `${LOCAL_DB_PATH}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(snapshot), 'utf8');
    fs.renameSync(tmp, LOCAL_DB_PATH);
  } catch (err) {
    console.error('[LOCAL DB] Save error:', err?.message || err);
  }
}

function scheduleLocalDbSave() {
  if (localSaveTimer) return;
  localSaveTimer = setTimeout(() => {
    localSaveTimer = null;
    saveLocalDbNow();
  }, 50);
}

function loadLocalDb() {
  try {
    if (!fs.existsSync(LOCAL_DB_PATH)) return;
    const raw = fs.readFileSync(LOCAL_DB_PATH, 'utf8');
    if (!raw) return;
    const data = JSON.parse(raw);
    const loadMap = (arr, target) => {
      if (Array.isArray(arr)) {
        for (const [k, v] of arr) {
          if (k !== undefined) target.set(k, v);
        }
      }
    };
    loadMap(data.users, state.users);
    loadMap(data.profiles, state.profiles);
    loadMap(data.preferences, state.preferences);
    loadMap(data.photos, state.photos);
    loadMap(data.photoPrivacy, state.photoPrivacy);
    loadMap(data.photoPermissions, state.photoPermissions);
    loadMap(data.conversations, state.conversations);
    loadMap(data.messages, state.messages);
    loadMap(data.connectionRequests, state.connectionRequests);
    loadMap(data.payments, state.payments);
    loadMap(data.notifications, state.notifications);
    loadMap(data.walletTx, state.walletTx);
    loadMap(data.gameAnswers, state.gameAnswers);
    loadMap(data.game3d, state.game3d);
    for (const key of Array.isArray(data.usedReceipts) ? data.usedReceipts : []) state.usedReceipts.add(key);
    unsavedFromLastRun = data.pendingWrites || [];
    if (Array.isArray(data.blocks)) {
      for (const [k, list] of data.blocks) {
        if (k !== undefined) state.blocks.set(k, new Set(Array.isArray(list) ? list : []));
      }
    }
    if (Array.isArray(data.reports)) {
      state.reports.push(...data.reports);
    }
    if (Array.isArray(data.likes)) {
      for (const l of data.likes) state.likes.add(l);
    }
    if (Array.isArray(data.posts) && posts.length === 0) {
      posts.push(...data.posts);
    }
    console.log(`[LOCAL DB] Loaded ${state.users.size} users, ${state.profiles.size} profiles from disk`);
  } catch (err) {
    console.error('[LOCAL DB] Load error:', err?.message || err);
  }
}

function persistAsync(label, promise) {
  scheduleLocalDbSave();
  Promise.resolve(promise).catch((err) => {
    console.error(`[NEON ASYNC] ${label}:`, err?.message || err);
  });
}

async function ensureUserInMemoryAndNeon(userId, defaults = {}) {
  if (!userId) return null;
  let u = state.users.get(userId);
  if (!u) {
    u = {
      id: userId,
      phoneNumber: defaults.phoneNumber || `+251000${userId.slice(-6)}`,
      username: defaults.username || null,
      email: defaults.email || null,
      telegramId: defaults.telegramId || null,
      telegramUserId: defaults.telegramId || null,
      telegramUsername: defaults.telegramUsername || null,
      telegramFirstName: defaults.telegramFirstName || null,
      accountStatus: 'ACTIVE',
      verificationStatus: 'UNVERIFIED',
      isVerified: false,
      faydaVerified: false,
      faydaIdNumber: null,
      isPhoneVerified: true,
      hasProfile: false,
      portal: defaults.portal || '',
      role: 'USER',
    };
    state.users.set(userId, u);
    persistAsync('upsertUser', neonDb.upsertUser(u));
  }
  return u;
}

// Health check
app.get('/health', async (req, res) => {
  const neon = await neonDb.checkNeonHealth();
  // "loading" fails the check, so a new version only goes live once it has the members.
  res.status(neonHydrated ? 200 : 503).json({ status: neonHydrated ? 'ok' : 'loading', timestamp: new Date().toISOString(), neon });
});

// Telegram Instant View / Mini App HTML5 Game
// The 3D games: modules, models and styles the game page loads on demand.
const game3dFiles = path.resolve(__dirname, 'public', 'game3d');
app.use('/game3d', require('./gzip-static')(game3dFiles));
app.use('/game3d', express.static(game3dFiles, { maxAge: '10m' }));
app.get(['/game', '/games'], (req, res) => {
  res.sendFile(path.resolve(__dirname, 'public', 'agar-game.html'));
});
app.get('/game/arcade', (req, res) => {
  res.sendFile(path.resolve(__dirname, 'public', 'game.html'));
});

// Telegram signs the Mini App launch data with the bot token. A score only counts for a
// Telegram account when that signature checks out; anything else is saved as a guest.
function verifyTelegramInitData(initData) {
  const botToken = process.env.TELEGRAM_BOT_TOKEN || process.env.BOT_TOKEN || '';
  if (!botToken || !initData || typeof initData !== 'string' || initData.length > 4096) return null;
  try {
    const params = new URLSearchParams(initData);
    const hash = params.get('hash') || '';
    params.delete('hash');
    const checkString = Array.from(params.entries())
      .map(([k, v]) => `${k}=${v}`)
      .sort()
      .join('\n');
    const crypto = require('crypto');
    const secret = crypto.createHmac('sha256', 'WebAppData').update(botToken).digest();
    const expected = crypto.createHmac('sha256', secret).update(checkString).digest('hex');
    if (hash.length !== expected.length || !crypto.timingSafeEqual(Buffer.from(hash), Buffer.from(expected))) return null;
    const authDate = Number(params.get('auth_date') || 0);
    if (!authDate || Date.now() / 1000 - authDate > 24 * 60 * 60) return null;
    const user = JSON.parse(params.get('user') || 'null');
    return user && user.id ? user : null;
  } catch (_) {
    return null;
  }
}

const GAME_SCORE_WINDOW_MS = 60 * 1000;
const GAME_SCORES_PER_WINDOW = 20;
const gameScoreHits = new Map();
function tooManyGameScores(key) {
  const now = Date.now();
  const hits = (gameScoreHits.get(key) || []).filter((t) => now - t < GAME_SCORE_WINDOW_MS);
  hits.push(now);
  gameScoreHits.set(key, hits);
  if (gameScoreHits.size > 5000) {
    for (const [k, v] of gameScoreHits) if (!v.some((t) => now - t < GAME_SCORE_WINDOW_MS)) gameScoreHits.delete(k);
  }
  return hits.length > GAME_SCORES_PER_WINDOW;
}

app.post('/api/v1/games/score', async (req, res) => {
  const { playerId, game, points, initData } = req.body || {};
  const tgUser = verifyTelegramInitData(initData);
  let pid;
  let name;
  let tgId = null;
  if (tgUser) {
    pid = String(tgUser.id);
    tgId = String(tgUser.id);
    name = String(tgUser.first_name || 'Member').slice(0, 40);
  } else {
    // Guests can't claim a Telegram account's row on the leaderboard.
    const raw = String(playerId || '').replace(/[^a-z0-9-]/gi, '').slice(0, 24);
    pid = raw.startsWith('guest-') ? raw : 'guest-anon';
    name = 'Guest Player';
  }
  if (tooManyGameScores(`${pid}|${clientAddress(req)}`)) {
    return res.status(429).json({ success: false, error: 'TOO_MANY_SCORES', message: 'Slow down a little.' });
  }
  const pts = Math.max(0, Math.min(5000, Math.floor(Number(points) || 0)));
  const saved = await neonDb
    .saveGameScore({
      playerId: pid,
      telegramId: tgId,
      playerName: name,
      game: String(game || 'arcade').replace(/[^a-z0-9_-]/gi, '').slice(0, 24) || 'arcade',
      points: pts,
    })
    .catch(() => null);
  res.json({ success: true, score: saved ? { totalScore: Number(saved.total_score || 0) } : null });
});

app.get('/api/v1/games/leaderboard', async (req, res) => {
  const leaderboard = await neonDb.getGameLeaderboard(10).catch(() => []);
  // Public page: the row's own id is a Telegram ID, and older names still end in "(@username)".
  res.json({
    success: true,
    leaderboard: leaderboard.map((row) => ({
      ...row,
      playerId: standInFor(`score|${row.playerId}`),
      playerName: String(row.playerName || 'Member').replace(/\s*\(@[^)]*\)\s*$/, ''),
    })),
  });
});

// OTP delivery: there is no SMS provider, so the code goes to the user's Telegram chat
// through the bot (TELEGRAM_BOT_TOKEN). Returns false when it can't be delivered.
async function deliverOtp(phoneNumber, otpCode) {
  const botToken = process.env.TELEGRAM_BOT_TOKEN || process.env.BOT_TOKEN || '';
  const user = Array.from(state.users.values()).find((u) => u.phoneNumber === phoneNumber);
  const chatId = user ? resolveUserTelegramId(user.id) : null;
  if (!botToken || !chatId) return false;
  try {
    const resp = await fetch(`https://api.telegram.org/bot${botToken}/sendMessage`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat_id: chatId, text: `Your Agar verification code: ${otpCode}` }),
    });
    return resp.ok;
  } catch {
    return false;
  }
}

// Auth: Send OTP
app.post('/api/v1/auth/send-otp', sendOtp);

// Auth: Seamless Telegram User Init (no phone OTP required to start onboarding)
app.post('/api/v1/auth/telegram-init', async (req, res) => {
  if (!isBotRequest(req)) return res.status(401).json({ success: false, message: 'Unauthorized' });
  const { telegramUserId, telegramId, username, firstName, language } = req.body || {};
  const tgId = telegramUserId || telegramId;
  if (!tgId) {
    return res.status(400).json({ success: false, message: 'telegramId is required' });
  }
  const tgStr = String(tgId);
  const syntheticPhone = `+tg-${tgStr}`;

  let user = Array.from(state.users.values()).find(
    (u) => (u.telegramId && String(u.telegramId) === tgStr) || u.phoneNumber === syntheticPhone
  );
  if (!user && !neonHydrated) {
    const dbUser = await Promise.race([
      neonDb.findUserByTelegramOrPhone({ telegramId: tgStr, phoneNumber: syntheticPhone }).catch(() => null),
      new Promise((resolve) => setTimeout(() => resolve(null), 800)),
    ]);
    if (dbUser) {
      user = state.users.get(dbUser.user_id) || {
        id: dbUser.user_id,
        phoneNumber: dbUser.phone_number,
        username: dbUser.username,
        email: dbUser.email,
        telegramId: dbUser.telegram_id ? String(dbUser.telegram_id) : tgStr,
        telegramUserId: dbUser.telegram_id ? String(dbUser.telegram_id) : tgStr,
        telegramUsername: dbUser.telegram_username,
        telegramFirstName: dbUser.telegram_first_name,
        accountStatus: dbUser.account_status || 'ACTIVE',
        verificationStatus: dbUser.verification_status || 'UNVERIFIED',
        isVerified: Boolean(dbUser.is_verified),
        faydaVerified: Boolean(dbUser.fayda_verified),
        faydaIdNumber: dbUser.fayda_id_number || null,
        faydaProfile: dbUser.fayda_gender ? { gender: dbUser.fayda_gender } : null,
        isPhoneVerified: Boolean(dbUser.is_phone_verified),
        hasProfile: Boolean(dbUser.has_profile),
        portal: dbUser.portal || '',
        role: dbUser.role || 'USER',
      };
      state.users.set(user.id, user);
    }
  }

  if (!user) {
    user = {
      id: `usr-tg-${tgStr}`,
      phoneNumber: syntheticPhone,
      username: username || null,
      email: null,
      telegramId: tgStr,
      telegramUserId: tgStr,
      telegramUsername: username || null,
      telegramFirstName: firstName || null,
      accountStatus: 'ACTIVE',
      verificationStatus: 'UNVERIFIED',
      isVerified: false,
      faydaVerified: false,
      faydaIdNumber: null,
      isPhoneVerified: true,
      hasProfile: false,
      portal: '',
      role: 'USER',
    };
    state.users.set(user.id, user);
  } else {
    if (username) {
      user.telegramUsername = username;
      user.username = user.username || username;
    }
    if (firstName) user.telegramFirstName = firstName;
  }

  persistAsync('telegram-init upsertUser', neonDb.upsertUser(user));

  const profile = state.profiles.get(user.id) || null;
  const preferences = state.preferences.get(user.id) || null;
  const token = signUserToken(user.id);
  res.json({
    accessToken: token,
    refreshToken: `refresh-${user.id}`,
    user,
    profile,
    preferences,
    language: language || profile?.language || 'en',
  });
});

// Auth: Instant Telegram Contact Verification (No SMS required)
app.post(['/api/v1/auth/telegram-verify', '/api/v1/auth/telegram-contact-verify'], async (req, res) => {
  if (!isBotRequest(req)) return res.status(401).json({ success: false, message: 'Unauthorized' });
  const { phoneNumber, telegramUserId, telegramId, username, firstName, email } = req.body || {};
  const tgId = telegramUserId || telegramId || null;
  if (!phoneNumber) {
    return res.status(400).json({ success: false, message: 'Phone number required' });
  }

  let user = Array.from(state.users.values()).find(
    (u) => (tgId && String(u.telegramId) === String(tgId)) || u.phoneNumber === phoneNumber
  );
  if (!user && !neonHydrated) {
    const dbUser = await neonDb.findUserByTelegramOrPhone({ telegramId: tgId, phoneNumber }).catch(() => null);
    if (dbUser) {
      user = state.users.get(dbUser.user_id) || {
        id: dbUser.user_id,
        phoneNumber: dbUser.phone_number,
        username: dbUser.username,
        email: dbUser.email,
        telegramId: dbUser.telegram_id ? String(dbUser.telegram_id) : null,
        telegramUserId: dbUser.telegram_id ? String(dbUser.telegram_id) : null,
        telegramUsername: dbUser.telegram_username,
        telegramFirstName: dbUser.telegram_first_name,
        verificationStatus: dbUser.verification_status,
        isVerified: dbUser.is_verified,
        faydaVerified: dbUser.fayda_verified,
        faydaIdNumber: dbUser.fayda_id_number,
        faydaProfile: dbUser.fayda_gender ? { gender: dbUser.fayda_gender } : null,
        isPhoneVerified: dbUser.is_phone_verified,
        hasProfile: dbUser.has_profile,
        portal: dbUser.portal || '',
        role: dbUser.role || 'USER',
      };
      state.users.set(user.id, user);
    }
  }

  if (!user) {
    user = {
      id: `usr-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      phoneNumber,
      username: username || null,
      email: email || null,
      telegramId: tgId ? String(tgId) : null,
      telegramUserId: tgId ? String(tgId) : null,
      telegramUsername: username || null,
      telegramFirstName: firstName || null,
      accountStatus: 'ACTIVE',
      verificationStatus: 'UNVERIFIED',
      isVerified: false,
      faydaVerified: false,
      faydaIdNumber: null,
      isPhoneVerified: true,
      hasProfile: false,
      portal: '',
      role: 'USER',
    };
    state.users.set(user.id, user);
  } else {
    user.phoneNumber = phoneNumber || user.phoneNumber;
    user.isPhoneVerified = true;
    if (tgId) {
      user.telegramId = String(tgId);
      user.telegramUserId = String(tgId);
    }
    if (username) {
      user.telegramUsername = username;
      user.username = user.username || username;
    }
    if (firstName) user.telegramFirstName = firstName;
    if (email) user.email = email;
  }

  persistAsync('telegram-verify upsertUser', neonDb.upsertUser(user));

  console.log(`[AUTH] Telegram contact verified for ${maskPhone(phoneNumber)} (User: ${user.id})`);
  const token = signUserToken(user.id);
  const lockedGender = getLockedFaydaGender(user.id);
  res.json({
    accessToken: token,
    refreshToken: `refresh-${user.id}`,
    user: lockedGender ? { ...user, faydaGender: lockedGender, gender: lockedGender } : user,
  });
});

// Auth: Register (alias)
app.post('/api/v1/auth/register', sendOtp);

// Auth: Verify OTP
app.post('/api/v1/auth/verify-otp', async (req, res) => {
  const { code, telegramUserId, telegramId, username, firstName, email } = req.body || {};
  const phoneNumber = String(req.body?.phoneNumber || '').trim();
  if (otpLimitReached('wrong', OTP_WRONG_RULES, req, phoneNumber)) return res.status(429).json(TOO_MANY_CODES);
  // A Telegram ID is only trusted from the bot (Telegram itself vouches for it there).
  // From anyone else it is ignored, so a code for your own phone can't open someone else's account.
  const fromBot = isBotRequest(req);
  const tgId = fromBot ? (telegramUserId || telegramId || null) : null;
  const expected = state.otps.get(phoneNumber);
  const meta = state.otpMeta.get(phoneNumber) || { expiresAt: 0, attempts: 0 };
  if (expected && Date.now() > meta.expiresAt) forgetOtp(phoneNumber);
  if (!state.otps.has(phoneNumber) || String(code || '').trim() !== String(expected)) {
    countOtp('wrong', OTP_WRONG_RULES, req, phoneNumber);
    if (state.otps.has(phoneNumber)) {
      meta.attempts += 1;
      // Too many wrong guesses: cancel the code so it can't be brute-forced.
      if (meta.attempts >= OTP_MAX_ATTEMPTS) forgetOtp(phoneNumber);
      else state.otpMeta.set(phoneNumber, meta);
    }
    return res.status(401).json({
      success: false,
      error: 'INVALID_OTP',
      message: 'Invalid or expired verification code.',
    });
  }
  forgetOtp(phoneNumber);
  console.log(`[AUTH] Verified OTP for ${maskPhone(phoneNumber)}`);

  let user = Array.from(state.users.values()).find(
    (u) => (tgId && String(u.telegramId) === String(tgId)) || u.phoneNumber === phoneNumber
  );
  if (!user && !neonHydrated) {
    const dbUser = await neonDb.findUserByTelegramOrPhone({ telegramId: tgId, phoneNumber }).catch(() => null);
    if (dbUser) {
      user = {
        id: dbUser.user_id,
        phoneNumber: dbUser.phone_number,
        username: dbUser.username,
        email: dbUser.email,
        telegramId: dbUser.telegram_id ? String(dbUser.telegram_id) : null,
        telegramUserId: dbUser.telegram_id ? String(dbUser.telegram_id) : null,
        telegramUsername: dbUser.telegram_username,
        telegramFirstName: dbUser.telegram_first_name,
        verificationStatus: dbUser.verification_status,
        isVerified: dbUser.is_verified,
        faydaVerified: dbUser.fayda_verified,
        faydaIdNumber: dbUser.fayda_id_number,
        faydaProfile: dbUser.fayda_gender ? { gender: dbUser.fayda_gender } : null,
        isPhoneVerified: dbUser.is_phone_verified,
        hasProfile: dbUser.has_profile,
        portal: dbUser.portal || '',
        role: dbUser.role || 'USER',
      };
      state.users.set(user.id, user);
    }
  }

  if (!user) {
    user = {
      id: `usr-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      phoneNumber: phoneNumber || '+251911223344',
      username: username || null,
      email: email || null,
      telegramId: tgId ? String(tgId) : null,
      telegramUserId: tgId ? String(tgId) : null,
      telegramUsername: username || null,
      telegramFirstName: firstName || null,
      accountStatus: 'ACTIVE',
      verificationStatus: 'UNVERIFIED',
      isVerified: false,
      faydaVerified: false,
      faydaIdNumber: null,
      isPhoneVerified: true,
      hasProfile: false,
      portal: '',
      role: 'USER',
    };
    state.users.set(user.id, user);
  } else {
    user.isPhoneVerified = true;
    // Link a Telegram account only if it's the bot telling us, and no one else already owns it.
    const tgOwner = tgId
      ? Array.from(state.users.values()).find((u) => u.id !== user.id && String(u.telegramId || '') === String(tgId))
      : null;
    if (tgId && !tgOwner) {
      user.telegramId = String(tgId);
      user.telegramUserId = String(tgId);
    }
    if (username) {
      user.telegramUsername = username;
      user.username = user.username || username;
    }
    if (firstName) user.telegramFirstName = firstName;
    if (email) user.email = email;
  }

  persistAsync('verify-otp upsertUser', neonDb.upsertUser(user));

  const token = signUserToken(user.id);
  const lockedGender = getLockedFaydaGender(user.id);
  res.json({
    accessToken: token,
    refreshToken: `refresh-${user.id}`,
    user: lockedGender ? { ...user, faydaGender: lockedGender, gender: lockedGender } : user,
  });
});

// Current User Me
app.get(['/api/v1/users/me', '/api/v1/auth/me'], async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });
  processConnectionCredits();
  const user = await ensureUserInMemoryAndNeon(userId);
  const lockedGender = getLockedFaydaGender(user.id);
  const responseUser = lockedGender
    ? { ...user, faydaGender: lockedGender, gender: lockedGender }
    : { ...user };
  responseUser.connectionCredits = Number(user.connectionCredits) || 0;
  responseUser.coins = walletBalance(user.id);

  res.json(responseUser);
});

app.patch(['/api/v1/users/me', '/api/v1/auth/me'], async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });
  const user = await ensureUserInMemoryAndNeon(userId);
  const { username, email, portal, telegramUsername, telegramFirstName } = req.body || {};
  if (username !== undefined) user.username = username;
  if (email !== undefined) user.email = email;
  if (portal !== undefined) user.portal = portal;
  if (telegramUsername !== undefined) user.telegramUsername = telegramUsername;
  if (telegramFirstName !== undefined) user.telegramFirstName = telegramFirstName;
  await neonDb.upsertUser(user);
  res.json(user);
});

// Profile endpoints
app.get('/api/v1/profile', async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });
  const user = await ensureUserInMemoryAndNeon(userId);
  let profile = state.profiles.get(userId);
  if (!profile) {
    profile = {
      userId,
      firstName: user?.telegramFirstName || user?.firstName || 'Member',
      age: null,
      dateOfBirth: null,
      gender: null,
      city: 'Addis Ababa',
      bio: '',
      relationshipGoal: 'MARRIAGE',
      interests: [],
      isVerified: Boolean(user?.isVerified),
      faydaVerified: Boolean(user?.faydaVerified),
      faydaLocked: Boolean(user?.isVerified),
      faydaIdNumber: user?.faydaIdNumber || null,
      photos: [],
    };
    state.profiles.set(userId, profile);
    persistAsync('get profile upsertProfile', neonDb.upsertProfile(profile));
  } else if (user) {
    profile.isVerified = Boolean(user.isVerified);
    profile.faydaVerified = Boolean(user.faydaVerified);
    profile.faydaLocked = Boolean(user.isVerified || profile.faydaLocked);
    profile.faydaIdNumber = user.faydaIdNumber || profile.faydaIdNumber || null;
  }
  res.json({ profile });
});

app.post('/api/v1/profile', async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });

  const user = await ensureUserInMemoryAndNeon(userId);
  const existing = state.profiles.get(userId);
  const isLocked = Boolean(user?.isVerified || existing?.faydaLocked);
  const fayda = user?.faydaProfile || {};

  const body = stripVerificationFields({ ...(req.body || {}) });
  if (body.email !== undefined) user.email = body.email;
  if (body.username !== undefined) user.username = body.username;
  maybeLinkTelegramId(req, user, body.telegramId);
  delete body.telegramId;

  if (isLocked) {
    // Prevent editing Fayda-verified identity fields
    body.firstName = fayda.firstName || existing?.firstName || body.firstName;
    body.fullName = fayda.fullName || existing?.fullName || body.fullName;
    body.dateOfBirth = fayda.dateOfBirth || existing?.dateOfBirth || body.dateOfBirth;
    body.gender = fayda.gender || existing?.gender || body.gender;
    body.address = fayda.address || existing?.address || body.address || fayda.city || existing?.city;
    body.city = fayda.city || existing?.city || body.city || body.address;
  }

  const dob = body.dateOfBirth || existing?.dateOfBirth || null;
  const computedAge = calculateAgeFromDob(dob) ?? body.age ?? existing?.age ?? null;

  const profile = {
    ...(existing || {}),
    userId,
    ...body,
    age: computedAge,
    isVerified: Boolean(user?.isVerified),
    faydaVerified: Boolean(user?.faydaVerified),
    faydaLocked: isLocked,
    faydaIdNumber: user?.faydaIdNumber || existing?.faydaIdNumber || null,
    photos: body.photos || existing?.photos || [],
  };

  state.profiles.set(userId, profile);
  if (body.photoVisibility) {
    const validVis = String(body.photoVisibility).toUpperCase() === 'PRIVATE' ? 'PRIVATE' : 'PUBLIC';
    state.photoPrivacy.set(userId, validVis);
    if (user) user.photoVisibility = validVis;
  }
  if (user) user.hasProfile = true;

  persistAsync('post profile upsert', Promise.all([neonDb.upsertUser(user), neonDb.upsertProfile(profile)]));

  console.log(`[PROFILE] Saved profile for user ${userId}:`, profile.fullName || profile.firstName);
  res.json({ profile });
});

app.patch('/api/v1/profile', async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });

  const user = await ensureUserInMemoryAndNeon(userId);
  const existing = state.profiles.get(userId) || { userId };
  const isLocked = Boolean(user?.isVerified || existing?.faydaLocked);
  const fayda = user?.faydaProfile || {};

  const incoming = stripVerificationFields({ ...(req.body || {}) });
  if (incoming.email !== undefined) user.email = incoming.email;
  if (incoming.username !== undefined) user.username = incoming.username;
  maybeLinkTelegramId(req, user, incoming.telegramId);
  delete incoming.telegramId;

  if (isLocked) {
    // Strip attempts to modify Fayda-verified identity fields (Full Name, Age/DOB, Gender, Address)
    delete incoming.firstName;
    delete incoming.fullName;
    delete incoming.dateOfBirth;
    delete incoming.age;
    delete incoming.gender;
    delete incoming.address;
    if (fayda.city || existing.city) {
      delete incoming.city;
    }
    delete incoming.faydaIdNumber;
    delete incoming.isVerified;
    delete incoming.faydaVerified;
  }

  const merged = { ...existing, ...incoming, userId };
  if (isLocked) {
    if (fayda.firstName || existing.firstName) merged.firstName = fayda.firstName || existing.firstName;
    if (fayda.fullName || existing.fullName) merged.fullName = fayda.fullName || existing.fullName;
    if (fayda.dateOfBirth || existing.dateOfBirth) merged.dateOfBirth = fayda.dateOfBirth || existing.dateOfBirth;
    if (fayda.gender || existing.gender) merged.gender = fayda.gender || existing.gender;
    if (fayda.address || existing.address) merged.address = fayda.address || existing.address;
    if (fayda.city || existing.city) merged.city = fayda.city || existing.city;
    merged.faydaLocked = true;
    merged.isVerified = true;
    merged.faydaVerified = true;
  } else {
    // The badge always mirrors the real account, whatever an old profile row says.
    merged.isVerified = Boolean(user?.isVerified);
    merged.faydaVerified = Boolean(user?.faydaVerified);
    merged.faydaLocked = false;
  }
  const computedAge = calculateAgeFromDob(merged.dateOfBirth);
  if (computedAge !== null) merged.age = computedAge;

  state.profiles.set(userId, merged);
  if (incoming.photoVisibility) {
    const validVis = String(incoming.photoVisibility).toUpperCase() === 'PRIVATE' ? 'PRIVATE' : 'PUBLIC';
    state.photoPrivacy.set(userId, validVis);
    if (user) user.photoVisibility = validVis;
  }
  if (user) user.hasProfile = true;

  persistAsync('patch profile upsert', Promise.all([neonDb.upsertUser(user), neonDb.upsertProfile(merged)]));

  res.json({ profile: merged });
});

app.get('/api/v1/profile/preferences', (req, res) => {
  const userId = getAuthUserId(req);
  const lockedGender = getLockedFaydaGender(userId);
  const forcedPref = oppositeGender(lockedGender);
  const saved = state.preferences.get(userId) || {
    minAge: 18,
    maxAge: 35,
    preferredCity: state.profiles.get(userId)?.city || 'Addis Ababa',
  };
  const prefs = forcedPref ? { ...saved, preferredGender: forcedPref } : saved;
  res.json({ success: true, preferences: prefs });
});

app.put('/api/v1/profile/preferences', async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });

  await ensureUserInMemoryAndNeon(userId);
  const lockedGender = getLockedFaydaGender(userId);
  const forcedPref = oppositeGender(lockedGender);
  const prev = state.preferences.get(userId) || {};
  const next = { ...prev, ...(req.body || {}) };
  if (forcedPref) {
    next.preferredGender = forcedPref;
  }
  state.preferences.set(userId, next);
  persistAsync('upsertPreferences', neonDb.upsertPreferences(userId, next));
  res.json({ success: true, preferences: next });
});

const DEFAULT_INTERESTS = [
  { id: '1', name: '☕ Coffee Ceremony', category: 'Culture' },
  { id: '2', name: '🏔️ Simien Mountains', category: 'Travel' },
  { id: '3', name: '🎵 Ethio-Jazz & Music', category: 'Art' },
  { id: '4', name: '💻 Tech & Startups', category: 'Professional' },
  { id: '5', name: '📚 Ethiopian History', category: 'Education' },
  { id: '6', name: '🍲 Traditional Cooking', category: 'Lifestyle' },
  { id: '7', name: '🏃 Athletics & Running', category: 'Fitness' },
  { id: '8', name: '🎨 Visual Art & Heritage', category: 'Culture' },
  { id: '9', name: '✈️ World Travel', category: 'Lifestyle' },
  { id: '10', name: '📖 Literature & Poetry', category: 'Education' },
  { id: '11', name: '⚽ Football', category: 'Sports' },
  { id: '12', name: '🌱 Social Impact', category: 'Community' },
];

app.get('/api/v1/profile/interests', (req, res) => {
  res.json({ success: true, interests: DEFAULT_INTERESTS });
});

app.post('/api/v1/profile/interests', async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });

  const rawIds = Array.isArray(req.body?.interestIds)
    ? req.body.interestIds
    : Array.isArray(req.body?.interests)
      ? req.body.interests
      : [];

  const resolvedInterests = rawIds.map((raw) => {
    const id = String(typeof raw === 'object' && raw !== null ? raw.id ?? raw.name ?? '' : raw);
    const match = DEFAULT_INTERESTS.find((item) => item.id === id || item.name === id);
    return match || { id, name: id };
  });

  const user = await ensureUserInMemoryAndNeon(userId);
  let profile = state.profiles.get(userId);
  if (!profile) {
    profile = {
      userId,
      firstName: user?.telegramFirstName || user?.firstName || 'Member',
      age: null,
      dateOfBirth: null,
      gender: null,
      city: 'Addis Ababa',
      bio: '',
      relationshipGoal: 'MARRIAGE',
      interests: [],
      isVerified: Boolean(user?.isVerified),
      faydaVerified: Boolean(user?.faydaVerified),
      faydaLocked: Boolean(user?.isVerified),
      faydaIdNumber: user?.faydaIdNumber || null,
      photos: [],
    };
  }
  profile.interests = resolvedInterests;
  state.profiles.set(userId, profile);
  if (user) user.hasProfile = true;

  try {
    await neonDb.upsertUser(user);
    await neonDb.upsertProfile(profile);
    await neonDb.setUserInterests(userId, resolvedInterests);
  } catch (err) {
    console.error('[INTERESTS] Neon persist error:', err.message);
    return res.status(500).json({ success: false, message: 'Failed to save interests to Neon.' });
  }

  console.log(`[PROFILE] Saved ${resolvedInterests.length} interests for user ${userId}`);
  res.json({ success: true, interests: resolvedInterests, profile });
});

// Presigned S3 upload URL (Neon Object Storage)
app.post('/api/v1/profile/photos/upload-url', async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });
  const mimeType = String(req.body?.mimeType || 'image/jpeg');
  const ext = mimeType.includes('png') ? 'png' : mimeType.includes('webp') ? 'webp' : 'jpg';
  const key = `profiles/${userId}/${Date.now()}-${Math.random().toString(36).slice(2, 8)}.${ext}`;

  try {
    const s3UploadUrl = await neonDb.getPresignedUploadUrl(key, mimeType);
    const uploadUrl = s3UploadUrl || `http://localhost:${PORT}/upload/${key}`;
    res.json({
      uploadUrl,
      storageKey: key,
      bucket: neonDb.BUCKET,
    });
  } catch (err) {
    console.error('[PHOTO UPLOAD URL] S3 error:', err.message);
    res.status(500).json({ success: false, message: 'Failed to create Object Storage upload URL.' });
  }
});

// Fallback direct photo upload -> forwards buffer straight to Neon Object Storage (S3)
app.put('/upload/*', async (req, res) => {
  const key = req.params[0];
  if (!key) return res.status(400).send('Missing key');
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).send('Unauthorized');
  if (!key.startsWith(`profiles/${userId}/`)) return res.status(403).send('Forbidden');
  const mimeType = req.headers['content-type'] || 'image/jpeg';
  const buf = Buffer.isBuffer(req.body) ? req.body : Buffer.from(req.body || '');
  try {
    await neonDb.uploadBufferToS3(key, buf, mimeType);
    res.status(200).send('OK');
  } catch (err) {
    console.error('[S3 PUT FALLBACK] Error:', err.message);
    res.status(500).send('Upload failed');
  }
});

// Complete photo upload -> saves S3 object metadata & URL in Neon Postgres
app.post('/api/v1/profile/photos/complete', async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });
  const { storageKey, isPrimary = true, mimeType = 'image/jpeg', sizeBytes = null, base64Data = null } = req.body || {};

  if (!storageKey && !base64Data) {
    return res.status(400).json({ success: false, message: 'storageKey is required.' });
  }

  let finalKey = storageKey ? String(storageKey) : `profiles/${userId}/${Date.now()}.jpg`;
  if (!finalKey.startsWith(`profiles/${userId}/`)) {
    return res.status(403).json({ success: false, message: 'storageKey must belong to the current user.' });
  }
  if (finalKey.startsWith('data:')) {
    return res.status(400).json({ success: false, message: 'Raw Base64 cannot be stored as storageKey.' });
  }

  try {
    if (base64Data && typeof base64Data === 'string') {
      const cleaned = base64Data.replace(/^data:image\/\w+;base64,/, '');
      const buf = Buffer.from(cleaned, 'base64');
      await neonDb.uploadBufferToS3(finalKey, buf, mimeType);
    }

    const signedUrl = await neonDb.getPhotoUrl(finalKey);
    const photoId = `photo-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    const newPhoto = {
      id: photoId,
      userId,
      storageKey: finalKey,
      url: signedUrl,
      bucket: neonDb.BUCKET,
      mimeType,
      sizeBytes,
      isPrimary: Boolean(isPrimary),
      status: 'APPROVED',
      uploadedAt: new Date().toISOString(),
    };

    const user = await ensureUserInMemoryAndNeon(userId);
    let prof = state.profiles.get(userId);
    if (!prof) {
      prof = {
        userId,
        firstName: user?.telegramFirstName || 'Member',
        city: 'Addis Ababa',
        bio: '',
        relationshipGoal: 'MARRIAGE',
        interests: [],
        photos: [],
      };
      state.profiles.set(userId, prof);
    }
    if (!prof.photos) prof.photos = [];
    if (isPrimary) {
      prof.photos = prof.photos.map((p) => ({ ...p, isPrimary: false }));
      prof.primaryPhoto = newPhoto;
    }
    prof.photos.unshift(newPhoto);
    if (user) {
      user.hasProfile = true;
    }

    persistAsync(
      'photo complete persist',
      Promise.all([
        user ? neonDb.upsertUser(user) : Promise.resolve(),
        neonDb.upsertProfile(prof),
        neonDb.savePhotoRecord({
          id: photoId,
          user_id: userId,
          storage_key: finalKey,
          storage_url: signedUrl,
          mime_type: mimeType,
          size_bytes: sizeBytes,
          is_primary: Boolean(isPrimary),
          metadata: { source: 'telegram_or_web' },
        }),
      ])
    );

    console.log(`[PHOTO] Stored ${finalKey} in Neon S3 & photo_data for ${userId}`);
    res.json({
      ...newPhoto,
      photo: newPhoto,
    });
  } catch (err) {
    console.error('[PHOTO COMPLETE] Error:', err.message);
    res.status(500).json({ success: false, message: 'Failed to save photo record in Neon.' });
  }
});

// ─── Explore page photos ──────────────────────────────────────────────────────
// The Explore page is a public Telegraph page, which can only show images with a web
// address. The bot makes a small copy of each photo (clear if the owner made it public,
// pixelated and blurred if private) and stores it here under a random address.
const FEED_PHOTO_MAX_BYTES = 1.5 * 1024 * 1024;
const FEED_PHOTO_KINDS = new Set(['public', 'blurred']);

function feedPhotoUrl(id) {
  const base = neonDb.publicBaseUrl();
  return base ? `${base}/api/v1/feed-photos/${id}.jpg` : '';
}

function rememberFeedPhoto(photo) {
  state.feedPhotos.set(photo.id, photo);
  state.feedPhotoKeys.set(photo.key, photo.id);
  if (state.feedPhotos.size > 2000) {
    const oldest = state.feedPhotos.keys().next().value; // Neon still has it
    const old = state.feedPhotos.get(oldest);
    state.feedPhotos.delete(oldest);
    if (old) state.feedPhotoKeys.delete(old.key);
  }
}

function forgetFeedPhotosOf(ownerId) {
  for (const [id, photo] of state.feedPhotos) {
    if (photo.ownerId === ownerId) {
      state.feedPhotos.delete(id);
      state.feedPhotoKeys.delete(photo.key);
    }
  }
  neonDb.deleteFeedPhotosOf(ownerId).catch(() => {});
}

async function findFeedPhoto({ id, key }) {
  const cachedId = id || state.feedPhotoKeys.get(key);
  if (cachedId && state.feedPhotos.has(cachedId)) return state.feedPhotos.get(cachedId);
  const row = await neonDb.getFeedPhoto(id ? { id } : { key }).catch(() => null);
  if (row) rememberFeedPhoto(row);
  return row;
}

// Bot only: look up (no image) or store (with image) a photo copy by its key.
app.post('/api/v1/feed-photos', async (req, res) => {
  if (rejectUnlessBot(req, res)) return;
  const key = String(req.body?.key || '');
  const kind = String(req.body?.kind || '');
  if (!/^[a-f0-9]{32,64}$/.test(key) || !FEED_PHOTO_KINDS.has(kind)) {
    return res.status(400).json({ success: false, error: 'BAD_REQUEST', message: 'key and kind are required.' });
  }
  if (!neonDb.publicBaseUrl()) {
    return res.status(503).json({ success: false, error: 'NO_PUBLIC_URL', message: 'Set PUBLIC_BASE_URL so photos can be linked.' });
  }
  const existing = await findFeedPhoto({ key });
  if (existing) return res.json({ success: true, url: feedPhotoUrl(existing.id) });
  if (!req.body?.imageBase64) return res.status(404).json({ success: false, error: 'NOT_FOUND' });

  const data = Buffer.from(String(req.body.imageBase64), 'base64');
  const isJpeg = data.length > 3 && data[0] === 0xff && data[1] === 0xd8 && data[2] === 0xff;
  if (!isJpeg || data.length > FEED_PHOTO_MAX_BYTES) {
    return res.status(400).json({ success: false, error: 'BAD_IMAGE', message: 'Send a JPEG under 1.5 MB.' });
  }
  const photo = {
    id: require('crypto').randomBytes(16).toString('hex'),
    key,
    ownerId: req.body?.ownerId ? String(req.body.ownerId).slice(0, 80) : null,
    kind,
    data,
  };
  rememberFeedPhoto(photo);
  await neonDb.saveFeedPhoto(photo).catch(() => {});
  res.json({ success: true, url: feedPhotoUrl(photo.id) });
});

app.get('/api/v1/feed-photos/:file', async (req, res) => {
  const match = /^([a-f0-9]{32})\.jpg$/.exec(String(req.params.file || ''));
  const photo = match ? await findFeedPhoto({ id: match[1] }) : null;
  if (!photo) return res.status(404).json({ success: false, error: 'NOT_FOUND' });
  res.set('Content-Type', 'image/jpeg');
  res.set('Cache-Control', 'public, max-age=604800');
  res.send(Buffer.isBuffer(photo.data) ? photo.data : Buffer.from(photo.data));
});

// Serve fresh S3 presigned redirect for any stored object key
app.get('/api/v1/photos/file/*', async (req, res) => {
  const key = req.params[0];
  if (!key) return res.status(400).json({ error: 'Missing key' });
  if (!/^(profiles|posts)\//.test(key) || key.includes('..')) return res.status(404).json({ error: 'Not found' });
  try {
    const url = await neonDb.getPresignedDownloadUrl(key, 3600);
    res.redirect(302, url);
  } catch (err) {
    res.status(500).json({ error: err.message });
  }
});

app.delete('/api/v1/profile/photos/:id', async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });
  await neonDb.deletePhotoRecord(req.params.id, userId);
  const prof = state.profiles.get(userId);
  if (prof && Array.isArray(prof.photos)) {
    prof.photos = prof.photos.filter((p) => p.id !== req.params.id);
    prof.primaryPhoto = prof.photos.find((p) => p.isPrimary) || prof.photos[0] || null;
  }
  res.json({ success: true });
});

app.patch('/api/v1/profile/photos/:id/primary', async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });
  await neonDb.write('UPDATE photo_data SET is_primary = (id = $1) WHERE user_id = $2', [req.params.id, userId]);
  const prof = state.profiles.get(userId);
  if (prof && Array.isArray(prof.photos)) {
    prof.photos = prof.photos.map((p) => ({ ...p, isPrimary: p.id === req.params.id }));
    prof.primaryPhoto = prof.photos.find((p) => p.isPrimary) || null;
  }
  res.json({ success: true });
});

// Verification endpoints (supports both Photo Upload verification and Fayda QR verification)
// Real Fayda numbers are 16 digits; the bot also sends placeholders ("FAYDA-<tg id>",
// "PHOTO-<user>") when re-syncing after a restart. Only real numbers are unique per account.
// Verification is only set by /verification/start, never by a profile edit.
const VERIFICATION_FIELDS = ['isVerified', 'faydaVerified', 'faydaLocked', 'faydaIdNumber', 'verificationStatus', 'is_verified', 'fayda_verified'];
function stripVerificationFields(obj) {
  for (const k of VERIFICATION_FIELDS) delete obj[k];
  return obj;
}

// A Telegram ID can only be linked by the bot, and never one that belongs to someone else.
function maybeLinkTelegramId(req, user, tgId) {
  if (!tgId || !user || user.telegramId || !isBotRequest(req)) return;
  const owner = Array.from(state.users.values()).find((u) => u.id !== user.id && String(u.telegramId || '') === String(tgId));
  if (owner) return;
  user.telegramId = String(tgId);
  user.telegramUserId = String(tgId);
}

function realFaydaNumber(fan) {
  const digits = String(fan || '').replace(/\D/g, '');
  return /^(FAYDA|PHOTO)-/i.test(String(fan || '')) || digits.length < 10 ? '' : digits;
}

// One Fayda ID can only verify one account.
const FAYDA_ALREADY_USED = {
  success: false,
  error: 'FAYDA_ALREADY_USED',
  message: 'This Fayda ID is already used by another account. If it is yours, please contact support.',
};
function faydaOwner(fan, exceptUserId) {
  const real = realFaydaNumber(fan);
  if (!real) return null;
  return Array.from(state.users.values()).find((x) => x.id !== exceptUserId && realFaydaNumber(x.faydaIdNumber) === real) || null;
}

const REVIEW_FIELDS = [
  'fullName', 'firstName', 'middleName', 'lastName', 'dateOfBirth', 'age', 'gender', 'address', 'city', 'nationality',
  'phoneNumber', 'verificationReference',
];

// Marks someone verified and copies the card's details into their profile.
function applyVerification(u, { extracted = {}, faydaIdNumber, isPhotoFlow = false, photoFileId = '', photoUrl = '' }) {
  const userId = u.id;
  u.verificationStatus = 'VERIFIED';
  u.isVerified = true;
  u.faydaVerified = !isPhotoFlow ? true : u.faydaVerified;
  u.faydaIdNumber = faydaIdNumber;
  if (Object.keys(extracted).length > 0) {
    u.faydaProfile = extracted;
  }

  const extractedDob = extracted.dateOfBirth || null;
  const extractedAge = calculateAgeFromDob(extractedDob) ?? (extracted.age ? Number(extracted.age) : null);
  const resolvedGender = oppositeGender(oppositeGender(extracted.gender)); // normalizes MALE/FEMALE or null
  const extractedAddress = extracted.address || extracted.city || null;

  let p = state.profiles.get(userId);
  if (p) {
    p.isVerified = true;
    if (!isPhotoFlow) {
      p.faydaVerified = true;
      p.faydaLocked = true;
    }
    p.faydaIdNumber = faydaIdNumber;
    if (photoFileId) p.photoFileId = photoFileId;
    if (photoUrl) {
      p.photoUrl = photoUrl;
      p.photos = [{ id: `photo-${Date.now()}`, url: photoUrl, isPrimary: true }, ...(p.photos || [])];
    }
    if (extracted.firstName) p.firstName = extracted.firstName;
    if (extracted.middleName) p.middleName = extracted.middleName;
    if (extracted.lastName) p.lastName = extracted.lastName;
    if (extracted.fullName) p.fullName = extracted.fullName;
    if (extractedDob) p.dateOfBirth = extractedDob;
    if (extractedAge !== null) p.age = extractedAge;
    if (resolvedGender) p.gender = resolvedGender;
    if (extractedAddress) p.address = extractedAddress;
    if (extracted.city || extractedAddress) p.city = extracted.city || extractedAddress;
    if (extracted.nationality) p.nationality = extracted.nationality;
    if (extracted.verificationReference) p.verificationReference = extracted.verificationReference;
  } else {
    p = {
      userId,
      firstName: extracted.firstName || extracted.fullName || u.telegramFirstName || 'Member',
      middleName: extracted.middleName || null,
      lastName: extracted.lastName || null,
      fullName: extracted.fullName || extracted.firstName || u.telegramFirstName || 'Member',
      dateOfBirth: extractedDob,
      age: extractedAge,
      gender: resolvedGender,
      address: extractedAddress || 'Addis Ababa',
      city: extracted.city || extractedAddress || 'Addis Ababa',
      nationality: extracted.nationality || 'Ethiopian',
      verificationReference: extracted.verificationReference || null,
      bio: '',
      relationshipGoal: 'MARRIAGE',
      interests: [],
      isVerified: true,
      faydaVerified: !isPhotoFlow,
      faydaLocked: !isPhotoFlow,
      faydaIdNumber,
      photoFileId: photoFileId || undefined,
      photoUrl: photoUrl || undefined,
      photos: photoUrl ? [{ id: `photo-${Date.now()}`, url: photoUrl, isPrimary: true }] : [],
    };
    state.profiles.set(userId, p);
  }
  if (!isPhotoFlow) {
    u.hasProfile = true;
  }

  const finalGender = resolvedGender || (p?.gender ? String(p.gender).toUpperCase() : null);
  if (finalGender) {
    u.faydaGender = finalGender;
    u.portal = finalGender === 'MALE' ? 'MEN' : 'WOMEN';
  }
  const forcedPrefGender = oppositeGender(finalGender);
  if (forcedPrefGender) {
    const prevPrefs = state.preferences.get(userId) || {
      minAge: 18,
      maxAge: 35,
      preferredCity: p.city || 'Addis Ababa',
    };
    const nextPrefs = { ...prevPrefs, preferredGender: forcedPrefGender };
    state.preferences.set(userId, nextPrefs);
    persistAsync('verification upsertPreferences', neonDb.upsertPreferences(userId, nextPrefs));
  }

  persistAsync('verification upsert', Promise.all([neonDb.upsertUser(u), neonDb.upsertProfile(p)]));

  return finalGender;
}

app.post('/api/v1/verification/start', async (req, res) => {
  // Only the bot may verify people: it is the one that reads the card.
  if (rejectUnlessBot(req, res)) return;
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });
  const provider = String(req.body?.provider || 'PHOTO').toUpperCase();
  const submittedFan = req.body?.faydaIdNumber ? String(req.body.faydaIdNumber).trim() : '';
  const photoFileId = req.body?.photoFileId ? String(req.body.photoFileId).trim() : '';
  const photoUrl = req.body?.photoUrl ? String(req.body.photoUrl).trim() : '';

  const isPhotoFlow = provider === 'PHOTO' || provider === 'TELEGRAM_PHOTO' || Boolean(photoFileId || photoUrl);
  if (!isPhotoFlow && !submittedFan) {
    return res.status(400).json({
      success: false,
      error: 'VERIFICATION_REQUIRED',
      message: 'Please upload a photo to verify your account.',
    });
  }
  const extracted = {};
  if (req.body?.extractedData && typeof req.body.extractedData === 'object') {
    for (const k of REVIEW_FIELDS) {
      const value = req.body.extractedData[k];
      if (value !== undefined && value !== null && value !== '') extracted[k] = String(value).slice(0, 200);
    }
  }
  if (extracted.age !== undefined) extracted.age = Number(extracted.age);
  const age = extracted.dateOfBirth ? calculateAgeFromDob(extracted.dateOfBirth) : extracted.age;
  if ((extracted.dateOfBirth && age === null) || (Number.isFinite(age) && age < 18)) {
    return res.status(403).json({ success: false, error: 'UNDERAGE', message: 'You must be at least 18 years old to use Agar.' });
  }
  if (faydaOwner(submittedFan, userId)) {
    console.warn(`[VERIFY] Fayda ID ending ${realFaydaNumber(submittedFan).slice(-4)} already used by another account`);
    return res.status(409).json(FAYDA_ALREADY_USED);
  }

  const u = await ensureUserInMemoryAndNeon(userId);
  // The bot re-sends verified members after a restart, with a placeholder number: nothing to do.
  // Someone verified earlier by photo only can still send their card, and stays verified meanwhile.
  const needsReview = !u.isVerified || (!u.faydaVerified && realFaydaNumber(submittedFan));
  if (isPhotoFlow) {
    // A photo alone proves nothing, so it never verifies anyone new.
    if (u.isVerified && (photoFileId || photoUrl)) {
      applyVerification(u, { extracted, faydaIdNumber: u.faydaIdNumber || `PHOTO-${userId}`, isPhotoFlow: true, photoFileId, photoUrl });
    }
  } else if (needsReview) {
    // The card's signature can't be checked without the key of the Fayda issuer (NIDP), and anyone
    // can make a QR code, so a person decides.
    const alreadyWaiting = u.verificationReview;
    if (!alreadyWaiting || realFaydaNumber(submittedFan) || !realFaydaNumber(alreadyWaiting.faydaIdNumber)) {
      u.verificationReview = {
        faydaIdNumber: submittedFan.slice(0, 80),
        extracted,
        cardFileId: String(req.body?.cardFileId || '').slice(0, 200) || null,
        submittedAt: new Date().toISOString(),
      };
    }
    if (!u.isVerified) u.verificationStatus = 'PENDING_REVIEW';
    persistAsync('verification review', Promise.all([neonDb.upsertUser(u), neonDb.setVerificationReview(userId, u.verificationReview)]));
    console.log(`[VERIFICATION] ${userId} is waiting for review`);
  }

  res.json({
    verificationId: `ver-${Date.now()}`,
    status: u.isVerified ? 'VERIFIED' : u.verificationStatus || 'UNVERIFIED',
    isVerified: Boolean(u.isVerified),
    reviewPending: Boolean(u.verificationReview),
    faydaVerified: Boolean(u.faydaVerified),
    provider,
    faydaGender: getLockedFaydaGender(userId),
    extractedData: extracted,
  });
});

app.get('/api/v1/verification/status', (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? verifyUserToken(token) : '';
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });

  const u = state.users.get(userId);
  const verified = Boolean(u && u.isVerified);
  const status = verified ? 'VERIFIED' : (u?.verificationStatus || 'UNVERIFIED');

  res.json({
    status,
    isVerified: verified,
    faydaVerified: Boolean(u?.faydaVerified),
    provider: 'FAYDA',
    faydaIdNumber: u?.faydaIdNumber || null,
    verifiedAt: verified ? new Date().toISOString() : null,
  });
});

// Photo Permission & Request Helpers
function hasPhotoPermission(ownerId, requesterId) {
  if (!ownerId || !requesterId) return false;
  if (ownerId === requesterId) return true;
  let latest = null;
  let latestTs = -1;
  for (const perm of state.photoPermissions.values()) {
    if (perm.ownerId !== ownerId || perm.requesterId !== requesterId) continue;
    if (perm.status !== 'GRANTED' && perm.status !== 'DENIED') continue;
    const ts = Date.parse(perm.respondedAt || perm.createdAt || '') || 0;
    if (latest === null || ts >= latestTs) {
      latest = perm;
      latestTs = ts;
    }
  }
  return Boolean(latest && latest.status === 'GRANTED');
}

function grantPhotoPermission(ownerId, requesterId) {
  if (!ownerId || !requesterId || ownerId === requesterId) return null;
  const nowIso = new Date().toISOString();
  for (const existing of state.photoPermissions.values()) {
    if (existing.ownerId === ownerId && existing.requesterId === requesterId) {
      existing.status = 'GRANTED';
      existing.respondedAt = nowIso;
      scheduleLocalDbSave();
      neonDb.upsertPhotoPermission(existing).catch(() => {});
      return existing;
    }
  }
  const permId = `pp-auto-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
  const perm = {
    id: permId,
    ownerId,
    requesterId,
    status: 'GRANTED',
    createdAt: nowIso,
    respondedAt: nowIso,
  };
  state.photoPermissions.set(permId, perm);
  scheduleLocalDbSave();
  neonDb.upsertPhotoPermission(perm).catch(() => {});
  return perm;
}

// A paid (unlocked) connection between two people, in either direction. Disconnected ones don't count.
function findActiveConnection(userA, userB) {
  if (!userA || !userB) return null;
  for (const r of state.connectionRequests.values()) {
    if (
      r.status === 'PAID' &&
      ((r.senderId === userA && r.receiverId === userB) || (r.senderId === userB && r.receiverId === userA))
    ) {
      return r;
    }
  }
  return null;
}

const ALREADY_CONNECTED = {
  success: false,
  error: 'ALREADY_CONNECTED',
  message: "You're already connected with this person. Find them in My Connections.",
};

function hasDeclinedRequest(userA, userB) {
  for (const req of state.connectionRequests.values()) {
    if (
      ((req.senderId === userA && req.receiverId === userB) ||
        (req.senderId === userB && req.receiverId === userA)) &&
      req.status === 'DECLINED'
    ) {
      return true;
    }
  }
  return false;
}

const ETHIOPIAN_CITIES_SET = new Set([
  'addis ababa', 'adama', 'bahir dar', 'gondar', 'jimma', 'hawassa', 'harar', 'dire dawa', 'tigray', 'all ethiopia',
]);

function stripSensitiveFields(profile) {
  if (!profile || typeof profile !== 'object') return profile;
  const copy = { ...profile };
  delete copy.sensitive;
  delete copy.sensitiveStatus;
  delete copy.sensitive_status;
  delete copy.virgin;
  delete copy.virginity;
  return copy;
}

function sanitizeProfilePhotos(profile, viewerId) {
  const viewerUser = viewerId ? state.users.get(viewerId) : null;
  const viewerIsVerified = Boolean(viewerUser && viewerUser.isVerified);
  const vis = String(state.photoPrivacy.get(profile.userId) || profile.photoVisibility || 'PUBLIC').toUpperCase();
  const isPrivate = vis === 'PRIVATE';
  const permitted = viewerIsVerified && (isPrivate ? hasPhotoPermission(profile.userId, viewerId) : true);
  const clean = stripSensitiveFields(profile);
  const photosLocked = !viewerIsVerified || (isPrivate && !permitted);
  const telegramId = clean.telegramId || resolveUserTelegramId(profile.userId) || null;
  return {
    ...clean,
    telegramId,
    photoVisibility: isPrivate ? 'PRIVATE' : 'PUBLIC',
    hasPhotoPermission: Boolean(permitted),
    has_photo_permission: Boolean(permitted),
    isPrivatePhoto: isPrivate && !permitted,
    photosLocked,
    photos: photosLocked ? [] : clean.photos || [],
    photoUrl: photosLocked ? null : clean.photoUrl || clean.photos?.[0]?.url || null,
    primaryPhoto: photosLocked ? null : clean.primaryPhoto || null,
    photoFileId: photosLocked ? null : clean.photoFileId || null,
  };
}

function evaluateCandidateMatch(viewerProfile, viewerPrefs, candidate) {
  const candAge = Number(candidate?.age);
  if (!Number.isFinite(candAge) || candAge < 18) return { matched: false, score: 0 };

  const norm = (v) => String(v || '').trim().toLowerCase();

  // Type 1: Age (pick one: Above my age, Under my age, Any)
  const agePref = norm(viewerPrefs?.agePref || viewerPrefs?.age_pref);
  const ageRange = agePref.match(/^(\d{2})\s*-\s*(\d{2,3})$/);
  const agePlus = agePref.match(/^(\d{2})\s*\+$/);
  if (ageRange && (candAge < Number(ageRange[1]) || candAge > Number(ageRange[2]))) return { matched: false, score: 0 };
  if (agePlus && candAge < Number(agePlus[1])) return { matched: false, score: 0 };
  if (agePref && agePref !== 'any') {
    const myAge = Number(viewerProfile?.age);
    if (Number.isFinite(myAge)) {
      if (agePref.includes('above') && !(candAge > myAge)) return { matched: false, score: 0 };
      if (agePref.includes('under') && !(candAge < myAge)) return { matched: false, score: 0 };
    }
  }

  // Type 2: Physical (pick many - OR within type)
  const physList = Array.isArray(viewerPrefs?.physical) ? viewerPrefs.physical.map(norm).filter(Boolean) : [];
  if (physList.length > 0) {
    const myH = Number(viewerProfile?.height);
    const candH = Number(candidate?.height);
    const candSkin = norm(candidate?.skin);
    const candBody = norm(candidate?.body);
    const ok = physList.some((opt) => {
      if (opt === 'taller than me') return Number.isFinite(myH) && Number.isFinite(candH) && candH > myH;
      if (opt === 'shorter than me') return Number.isFinite(myH) && Number.isFinite(candH) && candH < myH;
      if (['dark', 'light', 'intermediate', 'white'].includes(opt)) return candSkin === opt;
      if (['fat', 'skinny'].includes(opt)) return candBody === opt;
      return false;
    });
    if (!ok) return { matched: false, score: 0 };
  }

  // Type 3: Work and money (pick many - OR within type)
  const workList = Array.isArray(viewerPrefs?.workMoney || viewerPrefs?.work_money)
    ? (viewerPrefs.workMoney || viewerPrefs.work_money).map(norm).filter(Boolean)
    : [];
  if (workList.length > 0) {
    const mySal = Number(viewerProfile?.salary);
    const candSal = Number(candidate?.salary);
    const candWorkStatus = norm(candidate?.workStatus || candidate?.work_status);
    const candWork = norm(candidate?.work || candidate?.jobName);
    const ok = workList.some((opt) => {
      if (opt === 'student') return candWorkStatus === 'student' || candWork === 'student';
      if (opt === 'no work') return candWorkStatus === 'no work' || candWork === 'no work';
      if (opt === 'has work') {
        return candWorkStatus === 'has work' || (Boolean(candWork) && candWork !== 'student' && candWork !== 'no work');
      }
      if (opt === 'above my salary') return Number.isFinite(mySal) && Number.isFinite(candSal) && candSal > mySal;
      if (opt === 'below my salary') return Number.isFinite(mySal) && Number.isFinite(candSal) && candSal < mySal;
      return false;
    });
    if (!ok) return { matched: false, score: 0 };
  }

  // Type 4: Location (pick many - OR within type)
  const locList = Array.isArray(viewerPrefs?.locations) ? viewerPrefs.locations.map(norm).filter(Boolean) : [];
  if (locList.length > 0) {
    const candLoc = norm(candidate?.location || candidate?.city);
    const isEth = ETHIOPIAN_CITIES_SET.has(candLoc);
    const ok = locList.some((opt) => {
      if (opt === 'all ethiopia') return isEth;
      if (opt === 'not ethiopia') return Boolean(candLoc) && !isEth;
      return candLoc === opt;
    });
    if (!ok) return { matched: false, score: 0 };
  }

  // Type 5: Relationship goal (pick many - OR within type)
  const goalList = Array.isArray(viewerPrefs?.goals) ? viewerPrefs.goals.map(norm).filter(Boolean) : [];
  if (goalList.length > 0) {
    const candGoal = norm(candidate?.goal || candidate?.relationshipGoal);
    const goalAliases = {
      marriage: ['marriage', 'long term'],
      dating: ['dating', 'partner', 'long term'],
      friendship: ['friendship', 'friends'],
    };
    const ok = goalList.some((opt) => {
      if (opt === 'available for all' || candGoal === 'available for all') return Boolean(candGoal);
      return candGoal === opt || (goalAliases[opt] || []).includes(candGoal);
    });
    if (!ok) return { matched: false, score: 0 };
  }

  // Type 6: Religion (pick many - OR within type)
  const relList = Array.isArray(viewerPrefs?.religions) ? viewerPrefs.religions.map(norm).filter(Boolean) : [];
  if (relList.length > 0) {
    const candRel = norm(candidate?.religion);
    if (!relList.includes(candRel)) return { matched: false, score: 0 };
  }

  // Education (pick many). Members who haven't set theirs yet aren't filtered out.
  const eduList = Array.isArray(viewerPrefs?.educations) ? viewerPrefs.educations.map(norm).filter(Boolean) : [];
  if (eduList.length > 0) {
    const candEdu = norm(candidate?.education);
    if (candEdu && !eduList.includes(candEdu)) return { matched: false, score: 0 };
  }

  // Type 7: Sensitive (optional, off by default, private)
  const sensEnabled = Boolean(viewerPrefs?.sensitiveEnabled ?? viewerPrefs?.sensitive_enabled);
  const sensList = Array.isArray(viewerPrefs?.sensitive) ? viewerPrefs.sensitive.map(norm).filter(Boolean) : [];
  if (sensEnabled && sensList.length > 0) {
    const candSens = norm(candidate?.sensitiveStatus || candidate?.sensitive_status || candidate?.sensitive);
    if (!sensList.includes(candSens)) return { matched: false, score: 0 };
  }

  const score =
    (candidate?.isVerified ? 10 : 0) +
    (candidate?.bio ? 2 : 0) +
    ((candidate?.photos || []).length > 0 || candidate?.photoUrl || candidate?.photoFileId ? 3 : 0);
  return { matched: true, score };
}

// Calculate 0-100% profile completeness
function calculateProfileCompleteness(user, profile) {
  let percentage = 0;
  const missing = [];
  const completed = [];

  // 1. Identity / Fayda Verification (40%)
  const isVerified = Boolean(
    user?.isVerified ||
    String(user?.verificationStatus || '').toUpperCase() === 'VERIFIED' ||
    user?.faydaVerified ||
    profile?.isVerified ||
    profile?.faydaVerified ||
    profile?.faydaLocked
  );
  if (isVerified) {
    percentage += 40;
    completed.push('Fayda National ID');
  } else {
    missing.push('Fayda National ID');
  }

  // 2. Relationship Goal (15%)
  const goal = String(profile?.relationshipGoal || '').trim();
  if (goal && !['', 'NONE'].includes(goal.toUpperCase())) {
    percentage += 15;
    completed.push('Relationship Goal');
  } else {
    missing.push('Relationship Goal');
  }

  // 3. Personal Bio (15%)
  const bio = String(profile?.bio || '').trim();
  if (bio && !['-', 'skip', 'Skip', 'None', '/skip'].includes(bio) && bio.length >= 5) {
    percentage += 15;
    completed.push('Personal Bio');
  } else {
    missing.push('Personal Bio');
  }

  // 4. Passions & Interests (15%)
  const interests = profile?.interests || [];
  if (Array.isArray(interests) && interests.length >= 1) {
    percentage += 15;
    completed.push('Passions & Interests');
  } else {
    missing.push('Passions & Interests');
  }

  // 5. Dating Photo (15%)
  const photos = profile?.photos || [];
  const hasPhoto = Boolean(
    photos.length > 0 ||
    profile?.primaryPhoto ||
    profile?.primaryPhotoId ||
    profile?.photoUrl ||
    profile?.photo
  );
  if (hasPhoto) {
    percentage += 15;
    completed.push('Dating Photo');
  } else {
    missing.push('Dating Photo');
  }

  return {
    percentage,
    isComplete: percentage === 100,
    missing,
    completed,
  };
}

// Discovery feed (18+ only; locks photos when viewer is unverified; strips private sensitive fields)
// Contact details are only revealed after payment, through the connection itself.
// Telegram IDs go to the bot (it needs them for notifications), never to other callers.
// Never shown to other members, before or after payment (contact details come with the connection).
const PRIVATE_PROFILE_FIELDS = [
  'phoneNumber', 'phone', 'phone_number', 'email', 'username', 'telegramUsername', 'telegram_username',
  'faydaIdNumber', 'fayda_id_number', 'fullName', 'full_name', 'middleName', 'middle_name', 'lastName', 'last_name',
  'dateOfBirth', 'date_of_birth', 'address', 'verificationReference', 'verification_reference',
];

// Members see each other's first name only; for verified people the stored name is the full legal one.
function firstNameOf(profile, fallback = 'Member') {
  return String(profile?.firstName || profile?.name || fallback).trim().split(/\s+/)[0] || fallback;
}

// "Woreda 3, Bole, Addis Ababa" -> "Addis Ababa": a card's full address is not for other members.
function cityOnly(place) {
  return String(place).split(',').map((x) => x.trim()).filter(Boolean).pop() || '';
}

function feedProfilesFor(req, profiles) {
  const fromBot = isBotRequest(req);
  return profiles.map((p) => {
    const copy = { ...p };
    // Badge comes from the account, not from whatever the profile row says.
    const owner = state.users.get(p.userId);
    if (owner) {
      copy.isVerified = Boolean(owner.isVerified);
      copy.faydaVerified = Boolean(owner.faydaVerified);
    }
    for (const k of PRIVATE_PROFILE_FIELDS) delete copy[k];
    copy.firstName = firstNameOf(p);
    copy.name = copy.firstName;
    if (copy.city) copy.city = cityOnly(copy.city);
    if (copy.location) copy.location = cityOnly(copy.location);
    if (!fromBot) {
      for (const k of ['telegramId', 'telegram_id', 'telegramUserId']) delete copy[k];
    }
    return copy;
  });
}

function filterProfilesByGender(list, preferredGender, excludeUserId = '') {
  const g = preferredGender ? String(preferredGender).toUpperCase() : '';
  const myBlocks = excludeUserId ? state.blocks.get(excludeUserId) || new Set() : new Set();
  return list
    .filter((p) => {
      if (excludeUserId && p.userId === excludeUserId) return false;
      if (myBlocks.has(p.userId)) return false;
      const otherBlocks = state.blocks.get(p.userId) || new Set();
      if (excludeUserId && otherBlocks.has(excludeUserId)) return false;
      if (excludeUserId && hasDeclinedRequest(excludeUserId, p.userId)) return false;
      if (excludeUserId && findActiveConnection(excludeUserId, p.userId)) return false;
      const age = Number(p.age);
      if (!Number.isFinite(age) || age < 18) return false;
      if (g === 'MALE' || g === 'FEMALE') {
        return String(p.gender || '').toUpperCase() === g;
      }
      return true;
    })
    .map((p) => sanitizeProfilePhotos(p, excludeUserId));
}

app.get('/api/v1/discovery', (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? (verifyUserToken(token) || '') : '';
  if (!userId) return res.status(401).json({ success: false, error: 'UNAUTHORIZED', message: 'Login required.' });
  const viewerProfile = userId ? state.profiles.get(userId) : null;
  const viewerGender = viewerProfile?.gender ? String(viewerProfile.gender).toUpperCase() : null;
  const lockedGender = getLockedFaydaGender(userId) || viewerGender;
  const enforcedPreferredGender = oppositeGender(lockedGender) || req.query?.preferredGender;
  const profiles = filterProfilesByGender(
    Array.from(state.profiles.values()),
    enforcedPreferredGender,
    userId
  );
  res.json({ profiles: feedProfilesFor(req, profiles) });
});

app.get('/api/v1/discovery/preview', (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? (verifyUserToken(token) || '') : '';
  if (!userId) return res.status(401).json({ success: false, error: 'UNAUTHORIZED', message: 'Login required.' });
  const viewerProfile = userId ? state.profiles.get(userId) : null;
  const viewerGender = viewerProfile?.gender ? String(viewerProfile.gender).toUpperCase() : null;
  const lockedGender = userId ? (getLockedFaydaGender(userId) || viewerGender) : null;
  const enforcedPreferredGender = oppositeGender(lockedGender) || req.query?.preferredGender;
  const profiles = filterProfilesByGender(
    Array.from(state.profiles.values()),
    enforcedPreferredGender,
    userId
  ).slice(0, 5);
  res.json({ profiles: feedProfilesFor(req, profiles) });
});

// Top 5 Matches using exact OR-within-type / AND-between-types / 18+ / sensitive-private rules
app.get('/api/v1/matches/top5', (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? (verifyUserToken(token) || '') : '';
  if (!userId) return res.status(401).json({ success: false, error: 'UNAUTHORIZED', message: 'Login required.' });
  const viewerProfile = userId ? state.profiles.get(userId) || {} : {};
  const viewerPrefs = userId ? state.preferences.get(userId) || {} : {};
  const viewerGender = viewerProfile?.gender ? String(viewerProfile.gender).toUpperCase() : null;
  const targetGender = oppositeGender(getLockedFaydaGender(userId) || viewerGender) || req.query?.preferredGender;

  const baseCandidates = filterProfilesByGender(
    Array.from(state.profiles.values()),
    targetGender,
    userId
  );
  // Evaluate against raw candidate (including private sensitive fields for matching, before sanitization)
  const scored = [];
  for (const sanitized of baseCandidates) {
    const rawCand = state.profiles.get(sanitized.userId) || sanitized;
    const resMatch = evaluateCandidateMatch(viewerProfile, viewerPrefs, rawCand);
    if (resMatch.matched) {
      scored.push({ profile: sanitized, score: resMatch.score });
    }
  }
  scored.sort((a, b) => b.score - a.score);
  res.json({ matches: feedProfilesFor(req, scored.slice(0, 5).map((item) => item.profile)) });
});

// Likes & Matching
app.post('/api/v1/likes/:userId', (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const actorId = token ? (verifyUserToken(token) || '') : '';
  const actor = actorId ? state.users.get(actorId) : null;
  if (!actor || !actor.isVerified) {
    return res.status(403).json({
      success: false,
      error: 'VERIFICATION_REQUIRED',
      message: 'Please verify your Fayda National ID before liking or matching.',
    });
  }

  const targetId = req.params.userId;
  if (targetId === actorId) {
    return res.status(400).json({ success: false, message: 'You cannot like yourself.' });
  }
  if (!state.users.has(targetId) && !state.profiles.has(targetId)) {
    return res.status(404).json({ success: false, message: 'User not found.' });
  }
  const likeKey = `${actorId}->${targetId}`;
  if (state.likes.has(likeKey)) {
    return res.json({ matched: false, alreadyLiked: true });
  }
  state.likes.add(likeKey);
  state.passes?.delete(likeKey);
  scheduleLocalDbSave();
  const senderProfile = state.profiles.get(actorId);
  const senderName = firstNameOf(senderProfile, 'Someone');

  console.log(`[LIKE] ${actorId} liked target user: ${targetId}`);

  // A like is free and one-sided. Payment is only asked after the other person accepts an
  // interest (connection request), so no locked "pay to unlock" chat is created here.
  addNotification(targetId, {
    type: 'NEW_LIKE',
    title: 'Someone Liked You',
    body: `${senderName} liked your profile!`,
    data: { senderId: actorId },
  });

  res.json({
    matched: false,
    liked: true,
    senderTelegramId: resolveUserTelegramId(actorId),
    targetTelegramId: resolveUserTelegramId(targetId),
  });
});

app.post('/api/v1/passes/:userId', (req, res) => {
  const actorId = getAuthUserId(req);
  if (!actorId) return res.status(401).json({ success: false, message: 'Unauthorized' });
  if (!state.passes) state.passes = new Set();
  state.passes.add(`${actorId}->${req.params.userId}`);
  res.json({ success: true });
});

// ============================================================================
// SECTION 7 & 8: Talk Request & Mutual Consent System + Private Photo Permission
// ============================================================================

// Send Connection / Talk Request (Step 1)
// ─── Wallet: in-app coins (no cash-out) ─────────────────────────────────────
// Coins are earned in the Agar game (daily cap) or bought with a verified receipt,
// and spent on sending interest. Every change is written to the transaction log.
const INTEREST_COST_COINS = Math.max(0, Number(process.env.INTEREST_COST_COINS || 10));
const GAME_DAILY_COIN_CAP = Math.max(0, Number(process.env.GAME_DAILY_COIN_CAP || 10));
const TOPUP_PACKAGES = { 50: 100, 100: 220 }; // ETB -> coins
const WALLET_TX_KEEP = 300;

function topupPackageList() {
  return Object.entries(TOPUP_PACKAGES).map(([etb, coins]) => ({ amountEtb: Number(etb), coins }));
}

function walletBalance(userId) {
  const user = userId ? state.users.get(userId) : null;
  return Math.max(0, Math.floor(Number(user?.coins) || 0));
}

// Days follow Ethiopian time (UTC+3), so the daily cap resets at local midnight.
function ethiopiaDay(ts = Date.now()) {
  return new Date(ts + 3 * 60 * 60 * 1000).toISOString().slice(0, 10);
}

function recordWalletTx(userId, delta, type, meta = {}) {
  const user = userId ? state.users.get(userId) : null;
  if (!user) return null;
  const amount = Math.trunc(Number(delta) || 0);
  const balance = walletBalance(userId) + amount;
  if (balance < 0) return null;
  user.coins = balance;
  const tx = {
    id: `wt-${Date.now()}-${require('crypto').randomBytes(4).toString('hex')}`,
    userId,
    delta: amount,
    balance,
    type,
    meta,
    createdAt: new Date().toISOString(),
  };
  const list = state.walletTx.get(userId) || [];
  list.push(tx);
  if (list.length > WALLET_TX_KEEP) list.splice(0, list.length - WALLET_TX_KEEP);
  state.walletTx.set(userId, list);
  scheduleLocalDbSave();
  Promise.resolve(neonDb.recordWalletTx?.(tx)).catch((err) => console.error('[WALLET] save failed:', err?.message || err));
  return tx;
}

function gameCoinsToday(userId, now = Date.now()) {
  const day = ethiopiaDay(now);
  return (state.walletTx.get(userId) || [])
    .filter((t) => t.type === 'GAME_EARN' && ethiopiaDay(Date.parse(t.createdAt)) === day)
    .reduce((sum, t) => sum + Math.max(0, t.delta), 0);
}

function findTopupByReceiptRef(receiptKey) {
  if (!receiptKey) return null;
  for (const list of state.walletTx.values()) {
    for (const tx of list) {
      if (tx.type === 'TOPUP' && tx.meta?.receiptKey === receiptKey) return tx;
    }
  }
  return null;
}

function walletSummary(userId) {
  return {
    balance: walletBalance(userId),
    gameCoinsToday: gameCoinsToday(userId),
    dailyGameCap: GAME_DAILY_COIN_CAP,
    interestCost: INTEREST_COST_COINS,
    packages: topupPackageList(),
    transactions: (state.walletTx.get(userId) || [])
      .slice(-20)
      .reverse()
      .map(({ id, delta, balance, type, createdAt }) => ({ id, delta, balance, type, createdAt })),
  };
}

app.get('/api/v1/wallet', (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId || !state.users.has(userId)) return res.status(401).json({ success: false, message: 'Unauthorized' });
  res.json({ success: true, wallet: walletSummary(userId) });
});

// Coin top-up. Only the bot calls this, after it has read the receipt and checked it was
// paid to an official account for exactly one package amount.
app.post('/api/v1/wallet/topup', async (req, res) => {
  if (rejectUnlessBot(req, res)) return;
  if (await refuseIfNotSaving(res)) return;
  const userId = getAuthUserId(req);
  if (!userId || !state.users.has(userId)) return res.status(401).json({ success: false, message: 'Unauthorized' });
  const amountEtb = Number(req.body?.amountEtb);
  const coins = TOPUP_PACKAGES[amountEtb];
  if (!coins) {
    return res.status(400).json({
      success: false,
      error: 'INVALID_PACKAGE',
      message: 'Top-up must be exactly one of the listed packages.',
      packages: topupPackageList(),
    });
  }
  const receiptRef = String(req.body?.reference || '').trim();
  const receiptKey = normalizeReceiptRef(receiptRef);
  if (!receiptKey) {
    return res.status(400).json({ success: false, error: 'RECEIPT_REQUIRED', message: 'Please send your payment receipt.' });
  }
  if (findTopupByReceiptRef(receiptKey) || findConnectionByReceiptRef(receiptKey) || findPaymentByReceiptRef(receiptKey)) {
    return res.status(409).json(RECEIPT_ALREADY_USED);
  }
  const tx = recordWalletTx(userId, coins, 'TOPUP', {
    amountEtb,
    receiptKey,
    receiptBank: String(req.body?.receiptBank || '').slice(0, 20) || null,
  });
  addNotification(userId, {
    type: 'WALLET_TOPUP',
    title: 'Coins added',
    body: `${coins} coins were added to your wallet (${amountEtb} ETB).`,
    data: { coins, amountEtb },
  });
  res.json({ success: true, added: coins, wallet: walletSummary(userId), transaction: tx });
});

// ─── Agar game (Amharic Mini App) ───────────────────────────────────────────
app.get('/agar-game', (req, res) => {
  res.sendFile(path.resolve(__dirname, 'public', 'agar-game.html'));
});

function findUserByTelegramId(tgId) {
  const id = String(tgId || '');
  if (!id) return null;
  for (const u of state.users.values()) {
    if (String(u.telegramId || u.telegramUserId || '') === id) return u;
  }
  return null;
}

// The Mini App proves who is playing with Telegram's signed launch data.
function gamePlayer(req) {
  const tgUser = verifyTelegramInitData(req.body?.initData);
  if (!tgUser) return null;
  return findUserByTelegramId(tgUser.id);
}

const GAME_ROUND_MIN_SECONDS = { cards: 15, coffee: 20, house: 20, coffee3d: 25, house3d: 25 };
const GAME_ROUND_COINS = { cards: 2, coffee: 3, house: 3, coffee3d: 3, house3d: 3 };
const usedGameRounds = new Map(); // nonce -> expiry

function signGameRound(userId, kind, startedAt, nonce) {
  return require('crypto')
    .createHmac('sha256', AUTH_TOKEN_SECRET)
    .update(`game|${userId}|${kind}|${startedAt}|${nonce}`)
    .digest('base64url');
}

function playerGender(userId) {
  const locked = getLockedFaydaGender(userId);
  if (locked) return locked;
  const g = String(state.profiles.get(userId)?.gender || '').toUpperCase();
  return g === 'MALE' || g === 'FEMALE' ? g : null;
}

app.post('/api/v1/games/agar/session', (req, res) => {
  const user = gamePlayer(req);
  if (!user) return res.status(401).json({ success: false, error: 'OPEN_FROM_BOT', message: 'Open the game from the bot.' });
  const gender = playerGender(user.id);
  res.json({
    success: true,
    player: {
      name: state.profiles.get(user.id)?.firstName || user.telegramFirstName || '',
      gender,
      seeking: oppositeGender(gender),
      verified: Boolean(user.isVerified),
      // An accepted (or already paid) connection moves the 3D coffee corner indoors.
      connected: Array.from(state.connectionRequests.values()).some((r) => (r.status === 'ACCEPTED' || r.status === 'PAID') && (r.senderId === user.id || r.receiverId === user.id)),
    },
    answers: state.gameAnswers.get(user.id) || {},
    levels: progress3d(user.id),
    wallet: walletSummary(user.id),
  });
});

app.post('/api/v1/games/agar/answers', (req, res) => {
  const user = gamePlayer(req);
  if (!user) return res.status(401).json({ success: false, error: 'OPEN_FROM_BOT' });
  const incoming = req.body?.answers && typeof req.body.answers === 'object' ? req.body.answers : {};
  const merged = { ...(state.gameAnswers.get(user.id) || {}) };
  for (const [qid, ans] of Object.entries(incoming)) {
    if (/^[a-z0-9_]{1,24}$/.test(qid) && (ans === 'a' || ans === 'b')) merged[qid] = ans;
  }
  const keys = Object.keys(merged);
  if (keys.length > 80) for (const k of keys.slice(0, keys.length - 80)) delete merged[k];
  state.gameAnswers.set(user.id, merged);
  scheduleLocalDbSave();
  Promise.resolve(neonDb.setGameAnswers?.(user.id, merged)).catch(() => {});
  res.json({ success: true, saved: Object.keys(merged).length });
});

// Match % with members of the opposite (verified) gender who also fit the player's preferences.
app.post('/api/v1/games/agar/matches', (req, res) => {
  const user = gamePlayer(req);
  if (!user) return res.status(401).json({ success: false, error: 'OPEN_FROM_BOT' });
  const mine = state.gameAnswers.get(user.id) || {};
  const seeking = oppositeGender(playerGender(user.id));
  if (!seeking) return res.json({ success: true, needsGender: true, matches: [] });
  const viewerProfile = state.profiles.get(user.id) || {};
  const viewerPrefs = state.preferences.get(user.id) || {};
  const candidates = filterProfilesByGender(Array.from(state.profiles.values()), seeking, user.id);
  const matches = [];
  for (const cand of candidates) {
    if (!evaluateCandidateMatch(viewerProfile, viewerPrefs, cand).matched) continue;
    const theirs = state.gameAnswers.get(cand.userId) || {};
    const common = Object.keys(mine).filter((q) => theirs[q]);
    if (common.length < 3) continue;
    const same = common.filter((q) => theirs[q] === mine[q]).length;
    matches.push({
      name: firstNameOf(cand, 'አባል'),
      age: Number(cand.age) || null,
      city: cityOnly(cand.city || cand.location || ''),
      verified: Boolean(state.users.get(cand.userId)?.isVerified),
      percent: Math.round((100 * same) / common.length),
      common: common.length,
    });
  }
  matches.sort((a, b) => b.percent - a.percent || b.common - a.common);
  res.json({ success: true, matches: matches.slice(0, 10) });
});

// ─── 3D games: one digit (1-3 stars) per finished level, levels in order ────
const LEVELS_3D = 1000;
function cleanProgress3d(text) {
  return typeof text === 'string' && /^[1-3]*$/.test(text) ? text.slice(0, LEVELS_3D) : '';
}
function mergeProgress3d(a, b) {
  const x = cleanProgress3d(a);
  const y = cleanProgress3d(b);
  let out = '';
  for (let i = 0; i < Math.max(x.length, y.length); i += 1) out += Math.max(Number(x[i]) || 0, Number(y[i]) || 0);
  return out;
}
function progress3d(userId) {
  return state.game3d.get(userId) || {};
}

app.post('/api/v1/games/agar/progress', (req, res) => {
  const user = gamePlayer(req);
  if (!user) return res.status(401).json({ success: false, error: 'OPEN_FROM_BOT' });
  const mode = String(req.body?.mode || '');
  if (mode !== 'coffee' && mode !== 'house') return res.status(400).json({ success: false, error: 'BAD_MODE' });
  const saved = { ...progress3d(user.id) };
  saved[mode] = mergeProgress3d(saved[mode], req.body?.progress);
  state.game3d.set(user.id, saved);
  scheduleLocalDbSave();
  Promise.resolve(neonDb.setGame3dProgress?.(user.id, saved)).catch(() => {});
  res.json({ success: true, levels: saved });
});

// A round must be started on the server and last a minimum time before it can pay out.
app.post('/api/v1/games/agar/start', (req, res) => {
  const user = gamePlayer(req);
  if (!user) return res.status(401).json({ success: false, error: 'OPEN_FROM_BOT' });
  const kind = String(req.body?.kind || '');
  if (!GAME_ROUND_COINS[kind]) return res.status(400).json({ success: false, error: 'BAD_KIND' });
  const startedAt = Date.now();
  const nonce = require('crypto').randomBytes(8).toString('hex');
  const sig = signGameRound(user.id, kind, startedAt, nonce);
  res.json({ success: true, round: `${kind}.${startedAt}.${nonce}.${sig}` });
});

app.post('/api/v1/games/agar/earn', (req, res) => {
  const user = gamePlayer(req);
  if (!user) return res.status(401).json({ success: false, error: 'OPEN_FROM_BOT' });
  if (tooManyGameScores(`earn|${user.id}|${clientAddress(req)}`)) {
    return res.status(429).json({ success: false, error: 'TOO_FAST' });
  }
  const [kind, startedAtRaw, nonce, sig] = String(req.body?.round || '').split('.');
  const startedAt = Number(startedAtRaw);
  const expected = GAME_ROUND_COINS[kind] && nonce ? signGameRound(user.id, kind, startedAt, nonce) : '';
  const a = Buffer.from(String(sig || ''));
  const b = Buffer.from(expected);
  if (!expected || a.length !== b.length || !require('crypto').timingSafeEqual(a, b)) {
    return res.status(400).json({ success: false, error: 'BAD_ROUND' });
  }
  const now = Date.now();
  for (const [n, exp] of usedGameRounds) if (exp < now) usedGameRounds.delete(n);
  if (usedGameRounds.has(nonce)) return res.status(409).json({ success: false, error: 'ROUND_USED' });
  if (now - startedAt < GAME_ROUND_MIN_SECONDS[kind] * 1000 || now - startedAt > 2 * 60 * 60 * 1000) {
    return res.status(400).json({ success: false, error: 'ROUND_TIME' });
  }
  usedGameRounds.set(nonce, startedAt + 3 * 60 * 60 * 1000);
  const left = Math.max(0, GAME_DAILY_COIN_CAP - gameCoinsToday(user.id, now));
  const coins = Math.min(GAME_ROUND_COINS[kind], left);
  if (coins > 0) recordWalletTx(user.id, coins, 'GAME_EARN', { kind });
  res.json({ success: true, earned: coins, capReached: left - coins <= 0, wallet: walletSummary(user.id) });
});

app.post('/api/v1/connections/request/:targetUserId', async (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const senderId = token ? (verifyUserToken(token) || '') : '';
  const sender = senderId ? state.users.get(senderId) : null;
  const targetUserId = req.params.targetUserId;

  if (!sender || !sender.isVerified) {
    return res.status(403).json({
      success: false,
      error: 'VERIFICATION_REQUIRED',
      message: 'To protect our community from fake accounts and impersonation, identity verification is required.',
    });
  }

  if (senderId === targetUserId) {
    return res.status(400).json({ success: false, error: 'CANNOT_REQUEST_SELF', message: 'You cannot connect with your own profile.' });
  }
  if (!targetUserId || !state.users.has(targetUserId)) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'This member is no longer available.' });
  }

  const myBlocks = state.blocks.get(senderId) || new Set();
  const targetBlocks = state.blocks.get(targetUserId) || new Set();
  if (myBlocks.has(targetUserId) || targetBlocks.has(senderId)) {
    return res.status(403).json({ success: false, error: 'BLOCKED', message: 'Unable to connect with this user.' });
  }

  if (findActiveConnection(senderId, targetUserId)) {
    return res.status(409).json(ALREADY_CONNECTED);
  }

  // Check if existing pending or accepted request exists
  for (const r of state.connectionRequests.values()) {
    if (r.senderId === senderId && r.receiverId === targetUserId) {
      const enriched = {
        ...r,
        senderTelegramId: r.senderTelegramId || resolveUserTelegramId(senderId),
        receiverTelegramId: r.receiverTelegramId || resolveUserTelegramId(targetUserId),
      };
      if (r.status === 'PENDING') {
        return res.json({ success: true, alreadyPending: true, message: 'Request already pending.', request: enriched });
      }
      if (r.status === 'ACCEPTED') {
        return res.json({ success: true, alreadyAccepted: true, message: 'Interest already accepted! Complete payment to unlock contact.', request: enriched });
      }
      if (r.status === 'DECLINED') {
        return res.status(400).json({ success: false, error: 'REQUEST_DECLINED', message: 'This user previously declined.' });
      }
    }
  }

  const balance = walletBalance(senderId);
  if (balance < INTEREST_COST_COINS) {
    return res.status(402).json({
      success: false,
      error: 'INSUFFICIENT_COINS',
      message: `Sending interest costs ${INTEREST_COST_COINS} coins. Your balance is ${balance}.`,
      balance,
      needed: INTEREST_COST_COINS,
      packages: topupPackageList(),
    });
  }

  const reqId = `cr-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
  const reference = `CR-${Date.now().toString().slice(-6)}`;
  // Taken before any await, so two quick taps can't both spend the same coins.
  recordWalletTx(senderId, -INTEREST_COST_COINS, 'INTEREST', { requestId: reqId, targetUserId });
  const senderProfile = state.profiles.get(senderId) || { firstName: 'Member', age: 24, city: 'Addis Ababa' };
  const targetProfile = state.profiles.get(targetUserId) || { firstName: 'Member', age: 24, city: 'Addis Ababa' };

  const connReq = {
    id: reqId,
    reference,
    senderId,
    receiverId: targetUserId,
    senderTelegramId: resolveUserTelegramId(senderId),
    receiverTelegramId: resolveUserTelegramId(targetUserId),
    senderName: firstNameOf(senderProfile, 'Verified Member'),
    targetName: firstNameOf(targetProfile, 'Verified Member'),
    status: 'PENDING', // PENDING -> ACCEPTED -> PAID -> DECLINED
    createdAt: new Date().toISOString(),
    respondedAt: null,
    amountEtb: 150.0,
  };
  state.connectionRequests.set(reqId, connReq);
  // Sending interest implicitly permits the recipient to see the sender's photo
  grantPhotoPermission(senderId, targetUserId);
  addNotification(targetUserId, {
    type: 'CONNECTION_REQUEST',
    title: 'New Interest Received',
    body: `${connReq.senderName} is interested in connecting with you (Ref: ${reference}).`,
    data: { requestId: reqId, senderId, reference },
  });
  scheduleLocalDbSave();
  await neonDb.upsertConnectionRequest(connReq).catch(() => {});

  console.log(`[CONNECTION REQUEST] ${senderId} -> ${targetUserId} (ref: ${reference})`);
  res.json({
    success: true,
    message: 'Interest sent! You will be notified when they review and respond.',
    request: connReq,
  });
});

// Incoming connection requests for current user (Step 1 recipient view)
app.get('/api/v1/connections/incoming', (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? (verifyUserToken(token) || '') : '';
  const incoming = Array.from(state.connectionRequests.values())
    .filter((r) => r.receiverId === userId && r.status === 'PENDING')
    .map((r) => {
      const senderProf = state.profiles.get(r.senderId) || {};
      const sanitized = sanitizeProfilePhotos(senderProf, userId);
      return {
        ...r,
        senderTelegramId: r.senderTelegramId || resolveUserTelegramId(r.senderId),
        receiverTelegramId: r.receiverTelegramId || resolveUserTelegramId(r.receiverId),
        senderProfile: feedProfilesFor(req, [sanitized])[0],
      };
    });
  res.json({ requests: incoming });
});

// Sent connection requests for current user
app.get('/api/v1/connections/sent', (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? (verifyUserToken(token) || '') : '';
  const sent = Array.from(state.connectionRequests.values())
    .filter((r) => r.senderId === userId)
    .map((r) => {
      const targetProf = state.profiles.get(r.receiverId) || {};
      return {
        ...r,
        targetProfile: feedProfilesFor(req, [sanitizeProfilePhotos(targetProf, userId)])[0],
      };
    });
  res.json({ requests: sent });
});

// Respond to Connection Request (Step 3: Accept / Decline / Block)
app.post('/api/v1/connections/:id/respond', async (req, res) => {
  const userId = getAuthUserId(req);
  const connReq = state.connectionRequests.get(req.params.id);

  if (!connReq) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'Connection request not found.' });
  }

  if (connReq.receiverId !== userId) {
    return res.status(403).json({ success: false, error: 'UNAUTHORIZED', message: 'Only the recipient can respond.' });
  }

  const action = String(req.body?.action || '').toUpperCase();
  // Old Accept/Decline buttons stay on Telegram messages. Once answered (or paid),
  // the answer can't be changed, so a stray tap can't undo a paid connection.
  if (connReq.status !== 'PENDING' && ['ACCEPT', 'DECLINE', 'BLOCK'].includes(action)) {
    if (action === 'BLOCK') {
      if (!state.blocks.has(userId)) state.blocks.set(userId, new Set());
      state.blocks.get(userId).add(connReq.senderId);
      scheduleLocalDbSave();
      await neonDb.upsertBlock(userId, connReq.senderId, connReq.senderName).catch(() => {});
    }
    return res.status(409).json({
      success: false,
      error: 'ALREADY_ANSWERED',
      currentStatus: connReq.status,
      message: 'You already answered this interest.',
      request: connReq,
    });
  }
  connReq.respondedAt = new Date().toISOString();
  connReq.senderTelegramId = connReq.senderTelegramId || resolveUserTelegramId(connReq.senderId);
  connReq.receiverTelegramId = connReq.receiverTelegramId || resolveUserTelegramId(connReq.receiverId);

  if (action === 'ACCEPT') {
    connReq.status = 'ACCEPTED';
    addNotification(connReq.senderId, {
      type: 'NEW_MATCH',
      title: 'Interest Accepted!',
      body: `${connReq.targetName || 'A verified member'} accepted your interest! Complete payment to unlock contact.`,
      data: { requestId: connReq.id, receiverId: connReq.receiverId },
    });
    scheduleLocalDbSave();
    await neonDb.upsertConnectionRequest(connReq).catch(() => {});
    console.log(`[CONNECTION ACCEPTED] ${connReq.id} by ${userId}`);
    return res.json({
      success: true,
      status: 'ACCEPTED',
      message: 'Connection request accepted! The sender will be prompted for connection payment.',
      request: connReq,
    });
  } else if (action === 'DECLINE') {
    connReq.status = 'DECLINED';
    scheduleLocalDbSave();
    await neonDb.upsertConnectionRequest(connReq).catch(() => {});
    console.log(`[CONNECTION DECLINED] ${connReq.id} by ${userId}`);
    return res.json({
      success: true,
      status: 'DECLINED',
      message: 'Connection request declined. No payment requested.',
      request: connReq,
    });
  } else if (action === 'BLOCK') {
    connReq.status = 'DECLINED';
    await neonDb.upsertConnectionRequest(connReq).catch(() => {});
    let userBlocks = state.blocks.get(userId);
    if (!userBlocks) {
      userBlocks = new Set();
      state.blocks.set(userId, userBlocks);
    }
    userBlocks.add(connReq.senderId);
    scheduleLocalDbSave();
    await neonDb.upsertBlock(userId, connReq.senderId, connReq.senderName).catch(() => {});
    return res.json({
      success: true,
      status: 'DECLINED',
      message: 'User blocked and request declined.',
      request: connReq,
    });
  }

  res.status(400).json({ success: false, error: 'INVALID_ACTION', message: 'Action must be ACCEPT, DECLINE, or BLOCK.' });
});

// Payment for Connection Request (Step 4 & 5: Only after recipient accepts)
// ─── Connection credits ───────────────────────────────────────────────────────
const CREDIT_GRACE_HOURS = Number(process.env.CREDIT_GRACE_HOURS || 24);
const CREDIT_MODE = String(process.env.CREDIT_MODE || 'automatic').toLowerCase(); // automatic | admin_review
const REPORT_CANCELS_CREDIT = String(process.env.REPORT_CANCELS_CREDIT || 'true').toLowerCase() !== 'false';
const REPORT_WINDOW_MINUTES = Number(process.env.REPORT_WINDOW_MINUTES || 30);

function eitherBlocked(a, b) {
  return Boolean(state.blocks.get(a)?.has(b) || state.blocks.get(b)?.has(a));
}

async function pushTelegram(userId, text) {
  const botToken = process.env.TELEGRAM_BOT_TOKEN || process.env.BOT_TOKEN || '';
  const chatId = resolveUserTelegramId(userId);
  if (!botToken || !chatId) return;
  try {
    await fetch(`https://api.telegram.org/bot${botToken}/sendMessage`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat_id: chatId, text, parse_mode: 'HTML' }),
    });
  } catch (_) {
    // the in-app notification is still there
  }
}

function grantConnectionCredit(connReq) {
  if (connReq.creditOutcome === 'GRANTED') return false; // never twice
  const payer = state.users.get(connReq.senderId);
  connReq.creditPending = false;
  connReq.creditDecidedAt = new Date().toISOString();
  if (!payer) {
    connReq.creditOutcome = 'PAYER_GONE';
    return false;
  }
  payer.connectionCredits = (Number(payer.connectionCredits) || 0) + 1;
  connReq.creditOutcome = 'GRANTED';
  neonDb.setUserCredits(payer.id, payer.connectionCredits).catch(() => {});
  addNotification(payer.id, {
    type: 'CONNECTION_CREDIT',
    title: 'Free Connection Credit',
    body: 'A connection you paid for was ended by the other person, so you got a free connection credit. Use it on your next accepted interest.',
    data: { requestId: connReq.id, credits: payer.connectionCredits },
  });
  pushTelegram(
    payer.id,
    '🎟 <b>You got a free connection credit</b>\n\nA connection you paid for was ended by the other person. ' +
      'Next time an interest is accepted, tap <b>Use free credit</b> instead of paying.\n\n' +
      '🎟 <b>ነፃ የግንኙነት ክሬዲት አግኝተዋል</b> — በሚቀጥለው ተቀባይነት ባገኘ ፍላጎት ላይ ይጠቀሙበት።'
  );
  return true;
}

// Decide credits whose report window has passed. Runs every minute and before credit use.
function processConnectionCredits(now = Date.now()) {
  for (const r of state.connectionRequests.values()) {
    if (!r.creditPending || r.creditOutcome) continue;
    if (Date.parse(r.creditDueAt || '') > now) continue;
    const blockedAt = Date.parse(r.blockedAt || '') || 0;
    const reported =
      REPORT_CANCELS_CREDIT &&
      state.reports.some(
        (rep) => rep.reporterId === r.blockedBy && rep.reportedUserId === r.senderId && Date.parse(rep.createdAt) >= blockedAt
      );
    if (reported) {
      r.creditPending = false;
      r.creditOutcome = 'CANCELLED_BY_REPORT';
      r.creditDecidedAt = new Date(now).toISOString();
    } else if (CREDIT_MODE === 'admin_review') {
      r.creditPending = false;
      r.creditOutcome = 'NEEDS_REVIEW';
    } else {
      grantConnectionCredit(r);
    }
    scheduleLocalDbSave();
    neonDb.upsertConnectionRequest(r).catch(() => {});
  }
}
setInterval(() => {
  if (!neonHydrated) return;
  try {
    processConnectionCredits();
  } catch (err) {
    console.error('[CREDITS]', err.message);
  }
}, 60 * 1000).unref();

app.post('/api/v1/connections/:id/pay', async (req, res) => {
  if (rejectUnlessBot(req, res)) return;
  if (await refuseIfNotSaving(res)) return;
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? (verifyUserToken(token) || '') : '';
  const connReq = state.connectionRequests.get(req.params.id);

  if (!connReq) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'Connection request not found.' });
  }

  if (connReq.senderId !== userId) {
    return res.status(403).json({
      success: false,
      error: 'UNAUTHORIZED',
      message: 'Only the person who sent the interest pays to unlock contact.',
    });
  }

  if (connReq.status !== 'ACCEPTED') {
    return res.status(400).json({
      success: false,
      error: 'PAYMENT_NOT_READY',
      message: 'Payment is only requested after the recipient explicitly accepts.',
    });
  }

  const existing = findActiveConnection(connReq.senderId, connReq.receiverId);
  if (existing && existing.id !== connReq.id) {
    return res.status(409).json(ALREADY_CONNECTED);
  }

  if (eitherBlocked(connReq.senderId, connReq.receiverId)) {
    return res.status(403).json({ success: false, error: 'BLOCKED', message: 'This connection is no longer available.' });
  }

  let receiptRef;
  let provider;
  if (req.body?.useCredit === true) {
    // A free connection credit (from a connection the other person ended right after payment).
    processConnectionCredits();
    const payer = state.users.get(userId);
    if (!payer || !(Number(payer.connectionCredits) > 0)) {
      return res.status(400).json({ success: false, error: 'NO_CREDIT', message: 'You have no free connection credit.' });
    }
    payer.connectionCredits = Number(payer.connectionCredits) - 1; // taken before any await
    neonDb.setUserCredits(userId, payer.connectionCredits).catch(() => {});
    receiptRef = `credit-${connReq.id}`;
    provider = 'CREDIT';
  } else {
    // A connection can only be unlocked with the transaction reference from a real receipt.
    receiptRef = req.body?.reference ? String(req.body.reference).trim() : '';
    const receiptKey = normalizeReceiptRef(receiptRef);
    if (!receiptKey) {
      return res.status(400).json({
        success: false,
        error: 'RECEIPT_REQUIRED',
        message: 'Please send your payment receipt or its transaction reference.',
      });
    }
    if (findConnectionByReceiptRef(receiptKey) || findPaymentByReceiptRef(receiptKey) || findTopupByReceiptRef(receiptKey)) {
      console.warn(`[PAYMENT REJECTED] Receipt ${receiptRef} already used (connection ${connReq.id})`);
      return res.status(409).json(RECEIPT_ALREADY_USED);
    }
    provider = req.body?.provider || 'TELEBIRR';
  }

  // Complete verified payment (Step 5 & 6)
  connReq.status = 'PAID';
  connReq.paymentProvider = provider;
  connReq.paymentReference = receiptRef;
  connReq.paymentReceiptBank = req.body?.receiptBank ? String(req.body.receiptBank) : null;
  connReq.paidAt = new Date().toISOString();

  // Create mutual unlocked contact and active conversation
  const convId = `conv-${connReq.id}`;
  const senderUser = state.users.get(connReq.senderId) || {};
  const receiverUser = state.users.get(connReq.receiverId) || {};
  const senderProf = state.profiles.get(connReq.senderId) || {};
  const receiverProf = state.profiles.get(connReq.receiverId) || {};

  const unlockedContact = {
    senderTelegramUsername: senderUser.username || senderUser.telegramUsername || null,
    senderPhone: senderUser.phoneNumber || null,
    receiverTelegramUsername: receiverUser.username || receiverUser.telegramUsername || null,
    receiverPhone: receiverUser.phoneNumber || null,
  };

  const conv = {
    id: convId,
    matchId: connReq.id,
    connectionRequestId: connReq.id,
    otherUserId: connReq.receiverId,
    otherUserName: receiverProf.firstName || 'Member',
    otherUserPhoto: (receiverProf.photos && receiverProf.photos[0]?.url) || null,
    status: 'ACTIVE',
    isUnlocked: true,
    chatFeeEtb: 150.0,
    lastMessage: '🎉 Connection unlocked! Start your meaningful conversation.',
    lastMessageAt: new Date().toISOString(),
    unreadCount: 0,
    unlockedContact,
  };
  state.conversations.set(convId, conv);
  addNotification(connReq.receiverId, {
    type: 'PAYMENT_SUCCESS',
    title: 'Connection Unlocked!',
    body: `${senderProf.firstName || 'A verified member'} completed connection payment. Contact details are now unlocked.`,
    data: { requestId: connReq.id, conversationId: convId },
  });
  scheduleLocalDbSave();
  await neonDb.upsertConnectionRequest(connReq).catch(() => {});
  await neonDb.upsertConversation(conv).catch(() => {});

  console.log(`[PAYMENT VERIFIED] Connection ${connReq.id} unlocked!`);
  res.json({
    success: true,
    status: 'PAID',
    message: '🎉 Your connection is now unlocked! Contact details have been exchanged.',
    request: connReq,
    conversationId: convId,
    unlockedContact,
  });
});

// Disconnect a paid connection. Either person can do it; afterwards they show up in each
// other's feed again and a new interest (and payment) is needed to reconnect.
app.post('/api/v1/connections/:id/disconnect', async (req, res) => {
  const userId = getAuthUserId(req);
  const connReq = state.connectionRequests.get(req.params.id);
  if (!connReq) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'Connection not found.' });
  }
  if (connReq.senderId !== userId && connReq.receiverId !== userId) {
    return res.status(403).json({ success: false, error: 'UNAUTHORIZED', message: 'Unauthorized for this connection.' });
  }
  if (connReq.status !== 'PAID') {
    return res.status(400).json({ success: false, error: 'NOT_CONNECTED', message: 'You are not connected with this person.' });
  }
  // The person who paid (the interest sender) owns the connection; only they can end it.
  // Decided by the signed-in account, never by anything in the request.
  if (connReq.senderId !== userId) {
    return res.status(403).json({
      success: false,
      error: 'PAYER_ONLY',
      message: 'This connection was started by the other person, so only they can end it.',
    });
  }
  connReq.status = 'DISCONNECTED';
  connReq.disconnectedAt = new Date().toISOString();
  connReq.disconnectedBy = userId;
  const otherId = connReq.senderId === userId ? connReq.receiverId : connReq.senderId;
  addNotification(otherId, {
    type: 'CONNECTION_ENDED',
    title: 'Connection Ended',
    body: 'A connection was ended. You can find each other again in Explore.',
    data: { requestId: connReq.id },
  });
  scheduleLocalDbSave();
  await neonDb.upsertConnectionRequest(connReq).catch(() => {});
  console.log(`[DISCONNECT] ${userId} ended connection ${connReq.id}`);
  res.json({
    success: true,
    request: connReq,
    otherUserId: otherId,
    otherTelegramId: resolveUserTelegramId(otherId),
  });
});

// Undo an accidental disconnect: only the person who disconnected, within a short window,
// and only if the two of them haven't reconnected some other way meanwhile. No new payment.
const RECONNECT_WINDOW_MS = 10 * 60 * 1000;
app.post('/api/v1/connections/:id/reconnect', async (req, res) => {
  const userId = getAuthUserId(req);
  const connReq = state.connectionRequests.get(req.params.id);
  if (!connReq) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'Connection not found.' });
  }
  if (connReq.status === 'PAID') {
    return res.json({ success: true, alreadyConnected: true, request: connReq });
  }
  if (connReq.status !== 'DISCONNECTED' || connReq.disconnectedBy !== userId) {
    return res.status(403).json({ success: false, error: 'UNDO_NOT_ALLOWED', message: 'Only the person who disconnected can undo it.' });
  }
  const since = Date.now() - new Date(connReq.disconnectedAt || 0).getTime();
  if (!(since >= 0 && since <= RECONNECT_WINDOW_MS)) {
    return res.status(410).json({ success: false, error: 'UNDO_EXPIRED', message: 'Undo is only possible for 10 minutes after disconnecting.' });
  }
  const otherId = connReq.senderId === userId ? connReq.receiverId : connReq.senderId;
  const active = findActiveConnection(userId, otherId);
  if (active && active.id !== connReq.id) {
    return res.json({ success: true, alreadyConnected: true, request: active });
  }
  connReq.status = 'PAID';
  connReq.reconnectedAt = new Date().toISOString();
  connReq.disconnectedAt = null;
  connReq.disconnectedBy = null;
  addNotification(otherId, {
    type: 'CONNECTION_RESTORED',
    title: 'Connection Restored',
    body: 'A connection that was ended has been restored.',
    data: { requestId: connReq.id },
  });
  scheduleLocalDbSave();
  await neonDb.upsertConnectionRequest(connReq).catch(() => {});
  console.log(`[RECONNECT] ${userId} restored connection ${connReq.id}`);
  res.json({
    success: true,
    request: connReq,
    otherUserId: otherId,
    otherTelegramId: resolveUserTelegramId(otherId),
  });
});

// Get Unlocked Connections (Step 6)
app.get('/api/v1/connections/unlocked', (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? (verifyUserToken(token) || '') : '';
  const unlocked = Array.from(state.connectionRequests.values())
    .filter((r) => (r.senderId === userId || r.receiverId === userId) && r.status === 'PAID')
    .map((r) => {
      const otherId = r.senderId === userId ? r.receiverId : r.senderId;
      const otherProf = state.profiles.get(otherId) || {};
      const otherUser = state.users.get(otherId) || {};
      return {
        ...r,
        otherUserId: otherId,
        otherUserName: otherProf.firstName || 'Member',
        iPaid: r.senderId === userId,
        otherContact: {
          telegramUsername: otherUser.username || otherUser.telegramUsername || null,
          phoneNumber: otherUser.phoneNumber || null,
        },
      };
    });
  res.json({ connections: unlocked });
});

// Photo Privacy Toggle (Section 5)
app.post('/api/v1/photos/privacy', async (req, res) => {
  const userId = getAuthUserId(req);
  const visibility = String(req.body?.visibility || 'PUBLIC').toUpperCase();
  const valid = visibility === 'PRIVATE' ? 'PRIVATE' : 'PUBLIC';
  state.photoPrivacy.set(userId, valid);
  const u = state.users.get(userId);
  if (u) {
    u.photoVisibility = valid;
    await neonDb.upsertUser(u).catch(() => {});
  }
  const prof = state.profiles.get(userId);
  if (prof) {
    prof.photoVisibility = valid;
    persistAsync('photo privacy upsertProfile', neonDb.upsertProfile(prof));
  }
  scheduleLocalDbSave();
  res.json({ success: true, visibility: valid });
});

app.get('/api/v1/photos/privacy', (req, res) => {
  const userId = getAuthUserId(req);
  const visibility = state.photoPrivacy.get(userId) || 'PUBLIC';
  res.json({ visibility });
});

// Private Photo Permission Request & Response (Section 8)
app.post('/api/v1/photos/permissions/request/:ownerId', async (req, res) => {
  const requesterId = getAuthUserId(req);
  const ownerId = req.params.ownerId;
  if (!requesterId) return res.status(401).json({ success: false, error: 'UNAUTHORIZED', message: 'Login required.' });
  if (!state.users.get(requesterId)?.isVerified) {
    return res.status(403).json({ success: false, error: 'VERIFICATION_REQUIRED', message: 'Please verify your Fayda ID before requesting private photos.' });
  }
  if (!ownerId || ownerId === requesterId || !state.users.has(ownerId)) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'Member not found.' });
  }
  // One open request per person, so nobody can flood someone with requests.
  const pending = Array.from(state.photoPermissions.values()).find(
    (x) => x.ownerId === ownerId && x.requesterId === requesterId && x.status === 'PENDING'
  );
  if (pending) {
    return res.status(409).json({ success: false, error: 'ALREADY_REQUESTED', message: 'You already asked to see these photos. Please wait for their answer.' });
  }

  const permId = `pp-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
  const perm = {
    id: permId,
    ownerId,
    requesterId,
    status: 'PENDING',
    createdAt: new Date().toISOString(),
  };
  state.photoPermissions.set(permId, perm);
  // Asking to see someone's private photo does not share your own: that stays your choice.
  scheduleLocalDbSave();
  await neonDb.upsertPhotoPermission(perm).catch(() => {});
  const ownerUser = state.users.get(ownerId);
  const requesterUser = state.users.get(requesterId);
  res.json({
    success: true,
    message: 'Permission requested to view private photos.',
    permission: {
      ...perm,
      // Telegram IDs only go to the bot (it sends the notification).
      ownerTelegramId: isBotRequest(req) ? ownerUser?.telegramId || null : null,
      requesterTelegramId: isBotRequest(req) ? requesterUser?.telegramId || null : null,
    },
  });
});

app.get('/api/v1/photos/permissions/incoming', (req, res) => {
  const userId = getAuthUserId(req);
  const incoming = Array.from(state.photoPermissions.values()).filter(
    (p) => p.ownerId === userId && p.status === 'PENDING'
  );
  res.json({ permissions: incoming });
});

app.post('/api/v1/photos/permissions/:id/respond', async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) {
    return res.status(401).json({ success: false, message: 'Unauthorized' });
  }
  let perm = state.photoPermissions.get(req.params.id);

  if (!perm) {
    const reqTg = req.body?.requesterTelegramId || req.body?.requesterTgId;
    let resolvedRequesterId = req.body?.requesterId ? String(req.body.requesterId) : '';
    if (!resolvedRequesterId && reqTg) {
      const matchedUser = Array.from(state.users.values()).find(
        (u) => u.telegramId && String(u.telegramId) === String(reqTg)
      );
      resolvedRequesterId = matchedUser?.id || `usr-tg-${reqTg}`;
    }
    if (resolvedRequesterId) {
      perm = {
        id: req.params.id,
        ownerId: userId,
        requesterId: resolvedRequesterId,
        status: 'PENDING',
        createdAt: new Date().toISOString(),
      };
      state.photoPermissions.set(perm.id, perm);
    }
  }

  if (!perm || perm.ownerId !== userId) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'Permission request not found.' });
  }

  const action = String(req.body?.action || '').toUpperCase();
  const newStatus = action === 'ALLOW' ? 'GRANTED' : 'DENIED';
  const nowIso = new Date().toISOString();
  perm.status = newStatus;
  perm.respondedAt = nowIso;

  // Keep all permission entries between this owner & requester consistent
  for (const existing of state.photoPermissions.values()) {
    if (existing.ownerId === userId && existing.requesterId === perm.requesterId) {
      existing.status = newStatus;
      existing.respondedAt = nowIso;
      await neonDb.upsertPhotoPermission(existing).catch(() => {});
    }
  }

  scheduleLocalDbSave();
  await neonDb.upsertPhotoPermission(perm).catch(() => {});
  res.json({ success: true, status: perm.status });
});

app.get('/api/v1/photos/permissions/:ownerId/status', (req, res) => {
  const requesterId = getAuthUserId(req);
  const ownerId = req.params.ownerId;
  const granted = hasPhotoPermission(ownerId, requesterId);
  res.json({ ownerId, granted });
});

// Delete Account (Section 10 & 14)
app.delete('/api/v1/account', async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId || !state.users.has(userId)) return res.status(401).json({ success: false, message: 'Unauthorized' });
  if (await refuseIfNotSaving(res)) return;
  const affected = [];
  {
    const telegramId = resolveUserTelegramId(userId);
    const phoneNumber = state.users.get(userId).phoneNumber;
    // Receipts paid by this person, or for a connection with them, stay marked as used.
    const receiptKeys = new Set();
    const keepReceipt = (ref) => {
      const key = normalizeReceiptRef(ref);
      if (key && !key.startsWith('CREDIT')) receiptKeys.add(key);
    };
    for (const cr of state.connectionRequests.values()) {
      if (cr.senderId === userId || cr.receiverId === userId) keepReceipt(cr.paymentReference);
    }
    for (const tx of state.walletTx.get(userId) || []) keepReceipt(tx.meta?.receiptKey);
    for (const pay of state.payments.values()) {
      if (pay.userId !== userId) continue;
      keepReceipt(pay.transactionRef);
      Object.assign(pay, { userId: null, phoneNumber: null, conversationId: null });
    }
    for (const key of receiptKeys) state.usedReceipts.add(key);
    forgetFeedPhotosOf(userId);
    // End every connection and open interest with this person. The receipt reference is
    // kept (so it can't be reused) but their contact details go.
    for (const cr of state.connectionRequests.values()) {
      if (cr.senderId !== userId && cr.receiverId !== userId) continue;
      const otherId = cr.senderId === userId ? cr.receiverId : cr.senderId;
      if (['PENDING', 'ACCEPTED', 'PAID'].includes(cr.status)) {
        affected.push({ requestId: cr.id, otherUserId: otherId, otherTelegramId: resolveUserTelegramId(otherId), wasConnected: cr.status === 'PAID' });
        cr.status = 'ACCOUNT_DELETED';
        cr.endedAt = new Date().toISOString();
      }
      const gone = cr.senderId === userId
        ? ['senderName', 'senderTelegramId', 'senderUsername', 'senderPhone']
        : ['targetName', 'receiverTelegramId', 'receiverUsername', 'receiverPhone'];
      for (const k of gone) if (k in cr) cr[k] = null;
      if (cr.unlockedContact) cr.unlockedContact = null;
    }
    // Conversations hold both people's phone numbers: remove the ones with this person.
    for (const [convId, conv] of state.conversations.entries()) {
      if (conversationMemberIds(conv).has(userId)) {
        state.conversations.delete(convId);
        state.messages.delete(convId);
      }
    }
    for (const [permId, perm] of state.photoPermissions.entries()) {
      if (perm.ownerId === userId || perm.requesterId === userId) state.photoPermissions.delete(permId);
    }
    for (const a of affected) {
      if (a.wasConnected) {
        addNotification(a.otherUserId, {
          type: 'CONNECTION_ENDED',
          title: 'Connection Ended',
          body: 'A member you were connected with deleted their account.',
          data: { requestId: a.requestId },
        });
      }
    }
    for (const map of [state.notifications, state.walletTx, state.gameAnswers, state.game3d]) map.delete(userId);
    for (const key of [...state.likes]) if (key.split('->').includes(userId)) state.likes.delete(key);
    for (let i = posts.length - 1; i >= 0; i -= 1) if (posts[i].authorId === userId) posts.splice(i, 1);
    for (const rep of state.reports) if (rep.reporterId === userId) rep.reporterId = null;
    forgetOtp(phoneNumber);
    state.users.delete(userId);
    state.profiles.delete(userId);
    state.preferences.delete(userId);
    state.photos.delete(userId);
    state.photoPrivacy.delete(userId);
    state.blocks.delete(userId);
    // Out of memory first, so nothing can save them again while the database is being cleared.
    await neonDb
      .deleteUserAccount(userId, { telegramId, receiptKeys: [...receiptKeys] })
      .catch((err) => console.error('[DELETE ACCOUNT] Neon error:', err.message));
    saveLocalDbNow();
    console.log('[ACCOUNT DELETED] One account removed.');
  }
  res.json({
    success: true,
    message: 'Your account and personal data have been deleted. Payment references (without your name) and safety reports about the account are kept.',
    // For the bot: whose Connections list to update.
    affected: isBotRequest(req) ? affected : affected.map(({ requestId, wasConnected }) => ({ requestId, wasConnected })),
  });
});

// Matches list
app.get('/api/v1/matches', (req, res) => {
  if (!getAuthUserId(req)) return res.status(401).json({ success: false, error: 'UNAUTHORIZED', message: 'Login required.' });
  const existingMatches = Array.from(state.conversations.values()).filter((c) => canSeeConversation(req, c)).map(c => ({
    id: c.matchId || `match-${c.id}`,
    matchedUserId: c.otherUserId,
    matchedUserName: c.otherUserName,
    firstName: c.otherUserName,
    matchedUserAge: 25,
    age: 25,
    city: 'Addis Ababa',
    matchedUserPhoto: c.otherUserPhoto || '',
    photoUrl: c.otherUserPhoto || '',
    matchedAt: c.lastMessageAt || new Date().toISOString(),
    conversationId: c.id,
    isConversationUnlocked: c.isUnlocked === true,
    isConversationActive: c.status === 'ACTIVE',
    conversation: {
      id: c.id,
      status: c.status,
      isUnlocked: c.isUnlocked === true,
      chatFeeEtb: c.chatFeeEtb || 150.0,
    },
  }));

  res.json({ matches: existingMatches });
});

// Reset conversations to locked state for testing
app.all(['/api/v1/payments/reset', '/api/v1/payments/reset-conversations'], (req, res) => {
  if (getAuthUserId(req) !== 'admin:standalone') {
    return res.status(401).json({ success: false, error: 'ADMIN_AUTH_REQUIRED', message: 'Admin login required.' });
  }
  resetLockedConversations();
  console.log('[RESET] Conversations reset to default locked state!');
  res.json({ success: true, message: 'All conversations reset to locked state.' });
});

// Conversations & Messages
app.get(['/api/v1/conversations', '/conversations'], (req, res) => {
  if (!getAuthUserId(req)) return res.status(401).json({ success: false, error: 'UNAUTHORIZED', message: 'Login required.' });
  const existing = Array.from(state.conversations.values()).filter((c) => canSeeConversation(req, c));
  res.json({ conversations: existing });
});

app.get('/api/v1/conversations/:id', (req, res) => {
  const conv = state.conversations.get(req.params.id);
  if (!conv || !canSeeConversation(req, conv)) {
    return res.status(404).json({ error: 'Conversation not found' });
  }
  res.json(conv);
});

app.get('/api/v1/conversations/:id/messages', (req, res) => {
  const conv = state.conversations.get(req.params.id);
  if (!conv || !canSeeConversation(req, conv)) {
    return res.status(404).json({ error: 'Conversation not found' });
  }
  const msgs = state.messages.get(req.params.id) || [];
  // Return descending order (newest first for reverse ListView in mobile)
  const sorted = [...msgs].sort((a, b) => new Date(b.createdAt) - new Date(a.createdAt));
  res.json({ messages: sorted });
});

app.post('/api/v1/conversations/:id/messages', async (req, res) => {
  const conv = state.conversations.get(req.params.id);
  if (!conv || !canSeeConversation(req, conv)) {
    return res.status(404).json({ error: 'Conversation not found' });
  }
  if (conv && (conv.status === 'LOCKED' || !conv.isUnlocked)) {
    console.log(`[CHAT GATE] Rejected message to locked conversation: ${req.params.id}`);
    return res.status(402).json({
      error: 'PAYMENT_REQUIRED',
      message: 'Payment required: This conversation must be unlocked with a 150 ETB payment before sending messages.',
    });
  }

  const userId = getAuthUserId(req) || 'me';
  const rawContent = req.body?.content || req.body?.text || req.body?.message || '';
  const content = String(rawContent).trim();

  let imageStorageKey = req.body?.imageStorageKey || null;
  let imageUrl = req.body?.imageUrl || null;
  if (req.body?.imageBase64 && typeof req.body.imageBase64 === 'string') {
    const cleaned = req.body.imageBase64.replace(/^data:image\/\w+;base64,/, '');
    const buf = Buffer.from(cleaned, 'base64');
    imageStorageKey = `messages/${req.params.id}/${Date.now()}.jpg`;
    imageUrl = await neonDb.uploadBufferToS3(imageStorageKey, buf, 'image/jpeg').catch(() => imageUrl);
  }

  const msg = {
    id: `msg-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    conversationId: req.params.id,
    senderId: userId,
    content,
    text: content,
    imageStorageKey,
    imageUrl,
    createdAt: new Date().toISOString(),
  };

  const existing = state.messages.get(req.params.id) || [];
  existing.push(msg);
  state.messages.set(req.params.id, existing);
  if (conv) {
    conv.lastMessage = content || (imageUrl ? '📷 Photo' : '');
    conv.lastMessageAt = msg.createdAt;
    await neonDb.upsertConversation(conv).catch(() => {});
  }
  await neonDb.insertMessage(msg).catch(() => {});

  // Return both wrapped in message and flat properties so all clients succeed
  res.json({
    success: true,
    message: msg,
    ...msg,
  });
});

// Receipt references are compared ignoring case, spaces and dashes.
function normalizeReceiptRef(ref) {
  return String(ref || '').toUpperCase().replace(/[\s-]/g, '');
}

function findPaymentByReceiptRef(receiptKey) {
  if (!receiptKey) return null;
  for (const pay of state.payments.values()) {
    if (normalizeReceiptRef(pay.transactionRef) === receiptKey) return pay;
  }
  return null;
}

// Connection unlocks store their receipt on the request itself (paymentReference).
function findConnectionByReceiptRef(receiptKey) {
  if (!receiptKey) return null;
  if (state.usedReceipts.has(receiptKey)) return { id: 'deleted-account' };
  for (const cr of state.connectionRequests.values()) {
    // Any paid connection counts, even if it was later disconnected.
    if (cr.paymentReference && normalizeReceiptRef(cr.paymentReference) === receiptKey) return cr;
  }
  return null;
}

const RECEIPT_ALREADY_USED = {
  success: false,
  error: 'RECEIPT_ALREADY_USED',
  message: 'This receipt has already been used for another payment. Please send the receipt for your new payment.',
};

// Payments: Telebirr, CBE Birr, Chapa Gateways
app.post(
  [
    '/api/v1/conversations/:id/payment',
    '/api/v1/payments/create',
    '/api/v1/payments/initiate',
    '/api/v1/payments/confirm',
  ],
  async (req, res) => {
    if (rejectUnlessBot(req, res)) return;
    if (await refuseIfNotSaving(res)) return;
    const userId = getAuthUserId(req) || null;
    const rawConvId = req.params.id || req.body?.conversationId;
    const convId = (rawConvId || 'conv-101').trim();
    const provider = (req.body?.provider || 'TELEBIRR').toUpperCase();
    const amount = Number(req.body?.amount) || 150.0;
    const phoneNumber = req.body?.phoneNumber || '+251911223344';

    let conv = state.conversations.get(convId);
    if (!conv) {
      return res.status(404).json({ error: 'Conversation not found' });
    }

    if (!conv.isUnlocked) {
      const linkedReq = conv.connectionRequestId ? state.connectionRequests.get(conv.connectionRequestId) : null;
      if (!linkedReq || linkedReq.status !== 'ACCEPTED' || linkedReq.senderId !== userId) {
        return res.status(400).json({
          success: false,
          error: 'PAYMENT_NOT_READY',
          message: 'Payment is only asked after the other person accepts your interest.',
        });
      }
    }

    const userTxnRef = req.body?.transactionRef ? String(req.body.transactionRef).trim() : '';
    const receiptKey = normalizeReceiptRef(userTxnRef);

    // Manual bank/wallet transfers can only be confirmed with the receipt's transaction reference.
    if (provider === 'MANUAL' && !receiptKey) {
      return res.status(400).json({
        success: false,
        error: 'RECEIPT_REQUIRED',
        message: 'Please send your payment receipt or its transaction reference.',
      });
    }

    // A bank/Telebirr receipt reference can only ever pay for one conversation.
    if (receiptKey && findConnectionByReceiptRef(receiptKey)) {
      console.warn(`[PAYMENT REJECTED] Receipt ${userTxnRef} already used for a connection unlock`);
      return res.status(409).json(RECEIPT_ALREADY_USED);
    }
    if (receiptKey) {
      const used = findPaymentByReceiptRef(receiptKey);
      if (used) {
        if (used.conversationId === convId && used.userId === userId) {
          // Same receipt re-sent for the same chat: already paid, nothing new to record.
          return res.json({
            success: true,
            status: 'SUCCESS',
            paymentId: used.paymentId,
            transactionRef: used.transactionRef,
            amount: used.amount,
            currency: used.currency || 'ETB',
            provider: used.provider,
            conversationId: convId,
            message: 'This receipt was already used to unlock this conversation.',
          });
        }
        console.warn(`[PAYMENT REJECTED] Receipt ${userTxnRef} already used (payment ${used.paymentId})`);
        return res.status(409).json(RECEIPT_ALREADY_USED);
      }
    }

    const paymentId = `pay-${Date.now()}`;
    const txnPrefix =
      provider === 'CBE_BIRR'
        ? 'CBE'
        : provider === 'CHAPA'
        ? 'CHP'
        : provider === 'MANUAL'
        ? 'MAN'
        : 'TB';
    const transactionRef = userTxnRef || `${txnPrefix}-${Date.now().toString().slice(-8)}`;

    const paymentRecord = {
      paymentId,
      conversationId: convId,
      userId,
      amount,
      currency: 'ETB',
      provider,
      phoneNumber,
      transactionRef,
      receiptBank: req.body?.receiptBank ? String(req.body.receiptBank) : null,
      receiptUrl: req.body?.receiptUrl ? String(req.body.receiptUrl) : null,
      status: 'SUCCESS',
      createdAt: new Date().toISOString(),
    };
    // Record the payment before any await so two requests with the same receipt can't both pass.
    state.payments.set(paymentId, paymentRecord);

    // Permanently unlock conversation
    conv.status = 'ACTIVE';
    conv.isUnlocked = true;
    conv.unreadCount = 0;
    conv.lastMessage = provider === 'MANUAL'
      ? 'Payment confirmed (150 ETB via Manual Bank Transfer). Chat unlocked!'
      : 'Payment confirmed (150 ETB via Chapa). Chat unlocked!';
    state.conversations.set(convId, conv);
    scheduleLocalDbSave();
    await neonDb.upsertConversation(conv).catch(() => {});
    await neonDb.insertPayment(paymentRecord).catch(() => {});

    console.log(
      `[PAYMENT SUCCESS] Unlocked conversation ${convId} (${amount} ETB via ${provider}, Ref: ${transactionRef})`
    );

    res.json({
      success: true,
      status: 'SUCCESS',
      paymentId,
      transactionRef,
      amount,
      currency: 'ETB',
      provider,
      conversationId: convId,
      checkoutUrl: 'https://checkout.chapa.co/pay-mock',
      message: 'Payment confirmed! Conversation unlocked.',
    });
  }
);

// Payment Accounts & Bank Info Endpoint
app.get(['/api/v1/payments/accounts', '/api/v1/payments/info'], (req, res) => {
  res.json({
    amount: 150.0,
    currency: 'ETB',
    // The only accounts users may pay into (the bot checks receipts against these).
    accounts: [
      { id: 'telebirr', bank: 'Telebirr', accountNumber: '0901779055', type: 'MOBILE' },
      { id: 'cbe', bank: 'Commercial Bank of Ethiopia (CBE)', accountNumber: '1000307547717', type: 'BANK' },
      { id: 'boa', bank: 'Bank of Abyssinia (BOA)', accountNumber: '257237327', type: 'BANK' },
    ],
  });
});

app.get('/api/v1/payments/:id/status', (req, res) => {
  const record = state.payments.get(req.params.id);
  res.json({
    status: 'SUCCESS',
    ...(record || {
      paymentId: req.params.id,
      status: 'SUCCESS',
      amount: 150.0,
      currency: 'ETB',
      provider: 'CHAPA',
    }),
  });
});

// Notifications
app.get('/api/v1/notifications', (req, res) => {
  const userId = getAuthUserId(req);
  const notifications = userId ? state.notifications.get(userId) || [] : [];
  res.json({
    notifications,
  });
});

app.post('/api/v1/notifications/read-all', (req, res) => {
  const userId = getAuthUserId(req);
  if (userId) {
    const list = state.notifications.get(userId) || [];
    const now = new Date().toISOString();
    for (const item of list) {
      if (!item.readAt) item.readAt = now;
    }
    scheduleLocalDbSave();
  }
  res.json({ success: true });
});

// Community Posts / Ideas API
let posts = [];

// Posts: members only. The author's photo follows their privacy setting, and likes are per person.
function postForViewer(post, viewerId) {
  const viewerVerified = Boolean(state.users.get(viewerId)?.isVerified);
  const author = state.profiles.get(post.authorId) || {};
  const vis = String(state.photoPrivacy.get(post.authorId) || author.photoVisibility || 'PUBLIC').toUpperCase();
  const canSeePhoto = viewerVerified && (vis !== 'PRIVATE' || hasPhotoPermission(post.authorId, viewerId) || post.authorId === viewerId);
  const likedBy = Array.isArray(post.likedBy) ? post.likedBy : [];
  const { likedBy: _omit, ...rest } = post;
  return {
    ...rest,
    authorName: firstNameOf({ firstName: post.authorName }),
    authorCity: cityOnly(post.authorCity || ''),
    authorPhotoUrl: canSeePhoto ? (author.primaryPhoto?.url || author.photos?.[0]?.url || '') : '',
    likesCount: Math.max(Number(post.likesCount) || 0, likedBy.length),
    isLiked: likedBy.includes(viewerId),
  };
}

app.get('/api/v1/posts', (req, res) => {
  const viewerId = getAuthUserId(req);
  if (!viewerId) return res.status(401).json({ success: false, error: 'UNAUTHORIZED', message: 'Login required.' });
  res.json({ posts: posts.map((p) => postForViewer(p, viewerId)) });
});

app.post('/api/v1/posts', async (req, res) => {
  const userId = getAuthUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });
  const prof = state.profiles.get(userId);
  const { content, category, imageUrl, imageBase64 } = req.body || {};
  if (!content || !content.trim()) {
    return res.status(400).json({ error: 'Content is required' });
  }

  let finalImageUrl = imageUrl || null;
  let imageStorageKey = null;
  if (imageBase64 && typeof imageBase64 === 'string') {
    const cleaned = imageBase64.replace(/^data:image\/\w+;base64,/, '');
    const buf = Buffer.from(cleaned, 'base64');
    imageStorageKey = `posts/${require('crypto').randomBytes(16).toString('hex')}.jpg`;
    const stored = await neonDb.uploadBufferToS3(imageStorageKey, buf, 'image/jpeg').catch(() => null);
    if (stored) finalImageUrl = await neonDb.getPhotoUrl(imageStorageKey);
  }

  const newPost = {
    id: `post-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    authorId: userId,
    authorName: firstNameOf(prof),
    authorAge: prof?.age || 25,
    authorCity: prof?.city || 'Addis Ababa',
    authorPhotoUrl: prof?.primaryPhoto?.url || prof?.photos?.[0]?.url || '',
    category: category || 'Date Idea',
    content: content.trim(),
    imageStorageKey,
    imageUrl: finalImageUrl,
    likesCount: 0,
    likedBy: [],
    isLiked: false,
    createdAt: new Date().toISOString(),
  };
  posts.unshift(newPost);
  await neonDb.upsertPost(newPost).catch(() => {});
  res.status(201).json({ post: postForViewer(newPost, userId) });
});

app.post('/api/v1/posts/:id/like', async (req, res) => {
  const viewerId = getAuthUserId(req);
  if (!viewerId) return res.status(401).json({ success: false, error: 'UNAUTHORIZED', message: 'Login required.' });
  const post = posts.find((p) => p.id === req.params.id);
  if (!post) {
    return res.status(404).json({ error: 'Post not found' });
  }
  // Each person's like is their own: toggling only adds or removes *their* like.
  // (The database keeps only the total, so the count is adjusted rather than recomputed.)
  const likedBy = new Set(Array.isArray(post.likedBy) ? post.likedBy : []);
  const base = Number(post.likesCount) || 0;
  if (likedBy.has(viewerId)) {
    likedBy.delete(viewerId);
    post.likesCount = Math.max(0, base - 1);
  } else {
    likedBy.add(viewerId);
    post.likesCount = base + 1;
  }
  post.likedBy = Array.from(likedBy);
  delete post.isLiked;
  await neonDb.upsertPost(post).catch(() => {});
  res.json({ success: true, isLiked: likedBy.has(viewerId), likesCount: post.likesCount });
});

// Safety: Blocks & Reports
app.get('/api/v1/blocks', (req, res) => {
  const userId = getAuthUserId(req);
  const myBlocks = state.blocks.get(userId) || new Set();
  const blocks = Array.from(myBlocks).map((blockedId) => ({
    blockedUserId: blockedId,
    firstName: state.profiles.get(blockedId)?.firstName || blockedId,
  }));
  res.json({ blocks });
});

app.post('/api/v1/blocks/:userId', async (req, res) => {
  const blockerId = getAuthUserId(req);
  const targetId = req.params.userId;
  const prof = state.profiles.get(targetId);
  if (blockerId) {
    if (!state.blocks.has(blockerId)) state.blocks.set(blockerId, new Set());
    state.blocks.get(blockerId).add(targetId);
    await neonDb.upsertBlock(blockerId, targetId, prof?.firstName || targetId).catch(() => {});
    // An interest that isn't paid yet ends too, so nobody is asked to pay for it.
    const nowIso = new Date().toISOString();
    for (const r of state.connectionRequests.values()) {
      const pair =
        (r.senderId === blockerId && r.receiverId === targetId) || (r.senderId === targetId && r.receiverId === blockerId);
      if (pair && (r.status === 'PENDING' || r.status === 'ACCEPTED')) {
        r.status = 'DECLINED';
        r.respondedAt = nowIso;
        await neonDb.upsertConnectionRequest(r).catch(() => {});
      }
    }
    // Safety comes first: blocking ends an active connection, whoever paid for it.
    const active = findActiveConnection(blockerId, targetId);
    if (active) {
      active.status = 'BLOCKED';
      active.blockedAt = nowIso;
      active.blockedBy = blockerId;
      const payerId = active.senderId;
      // Fair to the payer: if the other person ends it soon after payment, the payer gets a
      // free connection credit, unless it turns out to be a safety case (a report follows).
      const paidAt = Date.parse(active.paidAt || '');
      const creditPending =
        blockerId !== payerId && Number.isFinite(paidAt) && Date.now() - paidAt <= CREDIT_GRACE_HOURS * 3600 * 1000;
      if (creditPending) {
        active.creditPending = true;
        active.creditDueAt = new Date(Date.now() + REPORT_WINDOW_MINUTES * 60 * 1000).toISOString();
      }
      scheduleLocalDbSave();
      await neonDb.upsertConnectionRequest(active).catch(() => {});
      return res.json({
        success: true,
        endedConnectionId: active.id,
        otherTelegramId: resolveUserTelegramId(targetId),
        payerId,
        payerTelegramId: resolveUserTelegramId(payerId),
        creditPending,
      });
    }
  }
  res.json({ success: true });
});

app.delete('/api/v1/blocks/:userId', async (req, res) => {
  const blockerId = getAuthUserId(req);
  const targetId = req.params.userId;
  if (blockerId && state.blocks.has(blockerId)) {
    state.blocks.get(blockerId).delete(targetId);
    await neonDb.removeBlock(blockerId, targetId).catch(() => {});
  }
  // If this blocker previously blocked a paid connection, restore it to PAID on unblock.
  if (blockerId) {
    for (const r of state.connectionRequests.values()) {
      const pair =
        (r.senderId === blockerId && r.receiverId === targetId) || (r.senderId === targetId && r.receiverId === blockerId);
      if (pair && r.status === 'BLOCKED' && r.paidAt && (!r.blockedBy || r.blockedBy === blockerId)) {
        r.status = 'PAID';
        delete r.blockedAt;
        delete r.blockedBy;
        await neonDb.upsertConnectionRequest(r).catch(() => {});
      }
    }
    saveLocalDbNow();
  }
  res.json({ success: true });
});

const REPORTS_PER_DAY = 10;
app.post('/api/v1/reports', async (req, res) => {
  const reporterId = getAuthUserId(req);
  if (!reporterId || !state.users.has(reporterId)) {
    return res.status(401).json({ success: false, error: 'UNAUTHORIZED', message: 'Login required.' });
  }
  const reportedUserId = String(req.body?.reportedUserId || '');
  if (!reportedUserId || reportedUserId === reporterId || !state.users.has(reportedUserId)) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'Member not found.' });
  }
  const dayAgo = Date.now() - 24 * 60 * 60 * 1000;
  const recent = state.reports.filter((r) => r.reporterId === reporterId && Date.parse(r.createdAt) > dayAgo);
  if (recent.some((r) => r.reportedUserId === reportedUserId && r.status === 'PENDING')) {
    return res.status(409).json({ success: false, error: 'ALREADY_REPORTED', message: 'You already reported this member. Our team will review it.' });
  }
  if (recent.length >= REPORTS_PER_DAY) {
    return res.status(429).json({ success: false, error: 'TOO_MANY_REPORTS', message: 'You have sent many reports today. Please contact support.' });
  }
  const report = {
    id: `rep-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    reporterId,
    reportedUserId,
    reason: String(req.body?.reason || 'OTHER').slice(0, 40),
    description: String(req.body?.description || '').slice(0, 1000),
    conversationId: req.body?.conversationId ? String(req.body.conversationId).slice(0, 80) : null,
    status: 'PENDING',
    createdAt: new Date().toISOString(),
  };
  state.reports.unshift(report);
  await neonDb.upsertReport(report).catch(() => {});
  res.status(201).json({ success: true, report });
});

// Admin Command Desk APIs
// Every admin route except login needs the signed admin token from /admin/login.
const ADMIN_TOKEN_SUBJECT = 'admin:standalone';
app.use('/api/v1/admin', (req, res, next) => {
  if (req.path === '/login') return next();
  if (getAuthUserId(req) === ADMIN_TOKEN_SUBJECT) return next();
  return res.status(401).json({ success: false, error: 'ADMIN_AUTH_REQUIRED', message: 'Admin login required.' });
});

// Admin login lockout: the admin token opens everything, so the PIN must not be guessable.
// 5 wrong PINs from one address -> that address waits 15 minutes. 20 wrong PINs from
// anywhere within 15 minutes -> admin login pauses for everyone for 15 minutes (stops
// guessing spread over many addresses).
const ADMIN_LOCK_MS = 15 * 60 * 1000;
const ADMIN_MAX_PER_ADDRESS = 5;
const ADMIN_MAX_GLOBAL = 20;
const adminFailures = new Map(); // address -> { count, firstAt, lockedUntil }
let adminGlobalFailures = []; // timestamps
let adminGlobalLockedUntil = 0;

function clientAddress(req) {
  // Railway's proxy appends the real client address last; earlier entries can be faked.
  const fwd = String(req.headers['x-forwarded-for'] || '').split(',').map((x) => x.trim()).filter(Boolean);
  return fwd.length ? fwd[fwd.length - 1] : (req.ip || req.socket?.remoteAddress || 'unknown');
}

function pinsMatch(given, expected) {
  const a = require('crypto').createHash('sha256').update(String(given)).digest();
  const b = require('crypto').createHash('sha256').update(String(expected)).digest();
  return require('crypto').timingSafeEqual(a, b);
}

app.post('/api/v1/admin/login', (req, res) => {
  const pin = String(req.body?.pin || req.body?.password || '').trim();
  const expectedPin = process.env.ADMIN_PIN || '';
  if (!expectedPin) return res.status(503).json({ success: false, message: 'Admin login is disabled: ADMIN_PIN is not set.' });
  const now = Date.now();
  const addr = clientAddress(req);
  const rec = adminFailures.get(addr);
  const lockedUntil = Math.max(rec?.lockedUntil || 0, adminGlobalLockedUntil);
  if (lockedUntil > now) {
    const minutes = Math.ceil((lockedUntil - now) / 60000);
    return res.status(429).json({
      success: false,
      error: 'ADMIN_LOGIN_LOCKED',
      message: `Too many wrong PINs. Try again in ${minutes} minute${minutes === 1 ? '' : 's'}.`,
    });
  }
  if (!pinsMatch(pin, expectedPin)) {
    const r = rec && now - rec.firstAt < ADMIN_LOCK_MS ? rec : { count: 0, firstAt: now, lockedUntil: 0 };
    r.count += 1;
    if (r.count >= ADMIN_MAX_PER_ADDRESS) r.lockedUntil = now + ADMIN_LOCK_MS;
    adminFailures.set(addr, r);
    adminGlobalFailures = adminGlobalFailures.filter((t) => now - t < ADMIN_LOCK_MS);
    adminGlobalFailures.push(now);
    if (adminGlobalFailures.length >= ADMIN_MAX_GLOBAL) {
      adminGlobalLockedUntil = now + ADMIN_LOCK_MS;
      adminGlobalFailures = [];
      console.warn('[ADMIN] Too many wrong PINs overall — admin login paused for 15 minutes.');
    }
    console.warn(`[ADMIN] Wrong admin PIN from ${addr} (${r.count} in a row)`);
    return res.status(401).json({ success: false, error: 'INVALID_ADMIN_CREDENTIALS', message: 'Invalid Admin PIN/password.' });
  }
  adminFailures.delete(addr);
  console.log(`[ADMIN] Admin login from ${addr}`);
  res.json({
    success: true,
    accessToken: signUserToken(ADMIN_TOKEN_SUBJECT),
    admin: { id: 'admin-1', role: 'ADMIN', email: req.body?.email || 'admin@agar.et' },
  });
});

app.get('/api/v1/admin/metrics', (req, res) => {
  const usersList = Array.from(state.users.values());
  const convs = Array.from(state.conversations.values());
  const paymentsList = Array.from(state.payments.values());
  const totalRevenueEtb = paymentsList.reduce((acc, p) => acc + Number(p.amount || 0), 0);
  res.json({
    success: true,
    metrics: {
      totalUsers: usersList.length,
      verifiedUsers: usersList.filter((u) => u.isVerified).length,
      pendingVerification: usersList.filter((u) => u.verificationReview).length,
      discoveryProfiles: state.profiles.size,
      activeConversations: convs.filter((c) => c.isUnlocked).length,
      lockedConversations: convs.filter((c) => !c.isUnlocked).length,
      totalPayments: paymentsList.length,
      totalRevenueEtb,
      pendingReports: state.reports.filter((r) => r.status === 'PENDING').length,
      totalPosts: posts.length,
    },
  });
});

app.get('/api/v1/admin/users', (req, res) => {
  res.json({ success: true, users: Array.from(state.users.values()) });
});

app.get('/api/v1/admin/verification', (req, res) => {
  const queue = Array.from(state.users.values())
    .filter((u) => u.verificationReview)
    .sort((a, b) => String(a.verificationReview.submittedAt).localeCompare(String(b.verificationReview.submittedAt)))
    .map((u) => ({
      id: u.id,
      telegramId: resolveUserTelegramId(u.id),
      phoneNumber: u.phoneNumber,
      username: u.telegramUsername || u.username || null,
      review: u.verificationReview,
    }));
  res.json({ success: true, queue });
});

app.post('/api/v1/admin/verification/:userId/approve', async (req, res) => {
  const u = state.users.get(req.params.userId);
  if (!u) return res.status(404).json({ success: false, message: 'User not found' });
  const review = u.verificationReview;
  if (!review) {
    return res.status(409).json({ success: false, error: 'NOT_WAITING', message: 'This member has no ID waiting for review.' });
  }
  if (faydaOwner(review.faydaIdNumber, u.id)) return res.status(409).json(FAYDA_ALREADY_USED);
  u.verificationReview = null;
  applyVerification(u, { extracted: review.extracted, faydaIdNumber: review.faydaIdNumber });
  persistAsync('review done', neonDb.setVerificationReview(u.id, null));
  addNotification(u.id, { type: 'VERIFICATION', title: 'ID approved', body: 'Your Fayda ID was approved. You are now verified.' });
  res.json({ success: true, user: u, telegramId: resolveUserTelegramId(u.id), extracted: review.extracted });
});

app.post('/api/v1/admin/verification/:userId/reject', async (req, res) => {
  const u = state.users.get(req.params.userId);
  if (!u) return res.status(404).json({ success: false, message: 'User not found' });
  if (!u.verificationReview) {
    return res.status(409).json({ success: false, error: 'NOT_WAITING', message: 'This member has no ID waiting for review.' });
  }
  u.verificationReview = null;
  if (!u.isVerified) u.verificationStatus = 'REJECTED';
  persistAsync('review rejected', Promise.all([neonDb.upsertUser(u), neonDb.setVerificationReview(u.id, null)]));
  addNotification(u.id, { type: 'VERIFICATION', title: 'ID not approved', body: 'Your Fayda ID could not be confirmed. You can send a clearer photo.' });
  res.json({ success: true, telegramId: resolveUserTelegramId(u.id) });
});

app.get('/api/v1/admin/reports', (req, res) => {
  res.json({ success: true, reports: state.reports });
});

app.patch('/api/v1/admin/reports/:id', async (req, res) => {
  const rep = state.reports.find((r) => r.id === req.params.id);
  if (!rep) return res.status(404).json({ success: false, message: 'Report not found' });
  rep.status = String(req.body?.status || 'RESOLVED').toUpperCase();
  rep.resolutionNotes = req.body?.resolutionNotes || '';
  await neonDb.upsertReport(rep).catch(() => {});
  res.json({ success: true, report: rep });
});

// Credits waiting for a decision (CREDIT_MODE=admin_review).
app.get('/api/v1/admin/credits/pending', (req, res) => {
  const pending = Array.from(state.connectionRequests.values()).filter((r) => r.creditOutcome === 'NEEDS_REVIEW');
  res.json({ success: true, pending });
});

app.post('/api/v1/admin/credits/:connectionId/:action', async (req, res) => {
  const r = state.connectionRequests.get(req.params.connectionId);
  const action = String(req.params.action || '');
  if (!r || r.creditOutcome !== 'NEEDS_REVIEW' || !['grant', 'deny'].includes(action)) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'No credit waiting for review.' });
  }
  if (action === 'grant') {
    grantConnectionCredit(r);
  } else {
    r.creditOutcome = 'DENIED';
    r.creditDecidedAt = new Date().toISOString();
  }
  scheduleLocalDbSave();
  await neonDb.upsertConnectionRequest(r).catch(() => {});
  res.json({ success: true, connection: r });
});

app.get('/api/v1/admin/payments', (req, res) => {
  res.json({ success: true, payments: Array.from(state.payments.values()) });
});

// Start Server immediately; load local persistent DB first, then hydrate Neon DB in background
async function hydrateNeonInBackground() {
  if (!neonDb.pool) return;
  for (let attempt = 1; !neonHydrated; attempt += 1) {
    try {
      await neonDb.ensureSchema();
      neonDb.restorePendingWrites(unsavedFromLastRun);
      unsavedFromLastRun = [];
      await neonDb.flushWrites(15000);
      await neonDb.hydrateStateFromNeon(state, posts);
      for (const id of state.users.keys()) publicMemberId(id);
      neonHydrated = true;
      scheduleLocalDbSave();
    } catch (err) {
      console.error(`[NEON] Loading failed (try ${attempt}), trying again:`, err.message);
      await new Promise((resolve) => setTimeout(resolve, Math.min(30, 2 * attempt) * 1000));
    }
  }
}

// Railway sends SIGTERM before replacing the server: finish the waiting saves first.
process.once('SIGTERM', async () => {
  if (neonHydrated) {
    saveLocalDbNow();
    const done = await neonDb.flushWrites(8000);
    if (!done) console.error(`[NEON] Stopped with ${neonDb.pendingWrites().length} saves still waiting.`);
    saveLocalDbNow();
  }
  process.exit(0);
});

function startServer() {
  loadLocalDb();

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`====================================================`);
    console.log(`🇪🇹 Dating Standalone Server Active (Neon Postgres + S3)!`);
    console.log(`🚀 API Base:    http://localhost:${PORT}/api/v1`);
    if (OTP_FIXED_CODE) {
      console.log(`🔑 Test OTP:    fixed code from OTP_DEFAULT_CODE (testing only)`);
    }
    console.log(`🩺 Health:      http://localhost:${PORT}/health`);
    console.log(`====================================================`);
  });

  hydrateNeonInBackground();
}

startServer();

// For backend/test-standalone (no effect when run as the server).
module.exports = { app, state, processConnectionCredits, signUserToken, recordWalletTx, walletBalance };
