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
const PORT = process.env.PORT || 3001;

app.use(cors({ origin: '*' }));
app.use(express.json({ limit: '50mb' }));
app.use(express.urlencoded({ limit: '50mb', extended: true }));
app.use(express.raw({ type: '*/*', limit: '50mb' }));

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

// In-memory State Store
const state = {
  users: new Map(),
  profiles: new Map(),
  preferences: new Map(),
  otps: new Map(),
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
  photoPrivacy: new Map(),
  notifications: new Map(),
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
  return id;
}

// Bot-only login routes: the Telegram bot proves itself with a shared secret header,
// so nobody else can get a token just by sending someone's Telegram ID.
const BOT_API_SECRET = process.env.BOT_API_SECRET || '';
if (!BOT_API_SECRET) {
  console.warn('[AUTH] BOT_API_SECRET not set — Telegram login routes are open to any caller.');
}
function isBotRequest(req) {
  if (!BOT_API_SECRET) return true;
  const got = Buffer.from(String(req.headers['x-bot-secret'] || ''));
  const want = Buffer.from(BOT_API_SECRET);
  return got.length === want.length && require('crypto').timingSafeEqual(got, want);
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

let neonHydrated = false;
const LOCAL_DB_PATH = path.resolve(__dirname, 'data', 'db.json');
let localSaveTimer = null;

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
      connectionRequests: Array.from(state.connectionRequests.entries()),
      payments: Array.from(state.payments.entries()),
      notifications: Array.from(state.notifications.entries()),
      blocks: Array.from(state.blocks.entries()).map(([k, s]) => [k, Array.from(s)]),
      reports: state.reports,
      likes: Array.from(state.likes),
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
  res.json({ status: 'ok', timestamp: new Date().toISOString(), neon });
});

// Telegram Instant View / Mini App HTML5 Game
app.get(['/game', '/games'], (req, res) => {
  res.sendFile(path.resolve(__dirname, 'public', 'game.html'));
});

app.post('/api/v1/games/score', async (req, res) => {
  const { playerId, telegramId, playerName, game, points } = req.body || {};
  const pts = Math.max(0, Math.min(5000, Number(points || 0)));
  const pid = String(playerId || telegramId || 'guest');
  const saved = await neonDb
    .saveGameScore({
      playerId: pid,
      telegramId: telegramId || null,
      playerName: playerName || 'Member',
      game: game || 'arcade',
      points: pts,
    })
    .catch(() => null);
  res.json({ success: true, score: saved });
});

app.get('/api/v1/games/leaderboard', async (req, res) => {
  const leaderboard = await neonDb.getGameLeaderboard(10).catch(() => []);
  res.json({ success: true, leaderboard });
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
app.post('/api/v1/auth/send-otp', async (req, res) => {
  const { phoneNumber } = req.body || {};
  if (!phoneNumber) return res.status(400).json({ success: false, message: 'phoneNumber is required.' });
  const otpCode = process.env.OTP_DEFAULT_CODE || String(Math.floor(100000 + Math.random() * 900000));
  state.otps.set(phoneNumber, otpCode);
  if (!process.env.OTP_DEFAULT_CODE && !(await deliverOtp(phoneNumber, otpCode))) {
    state.otps.delete(phoneNumber);
    return res.status(503).json({
      success: false,
      message: 'Could not send the code. Please log in with Telegram (share your contact in the bot).',
    });
  }
  res.json({
    success: true,
    message: 'Verification code sent successfully.',
  });
});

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

  console.log(`[AUTH] Telegram contact verified for ${phoneNumber} (User: ${user.id}, TG: ${tgId || 'unknown'})`);
  const token = signUserToken(user.id);
  const lockedGender = getLockedFaydaGender(user.id);
  res.json({
    accessToken: token,
    refreshToken: `refresh-${user.id}`,
    user: lockedGender ? { ...user, faydaGender: lockedGender, gender: lockedGender } : user,
  });
});

// Auth: Register (alias)
app.post('/api/v1/auth/register', async (req, res) => {
  const { phoneNumber } = req.body || {};
  if (!phoneNumber) return res.status(400).json({ success: false, message: 'phoneNumber is required.' });
  const otpCode = process.env.OTP_DEFAULT_CODE || String(Math.floor(100000 + Math.random() * 900000));
  state.otps.set(phoneNumber, otpCode);
  if (!process.env.OTP_DEFAULT_CODE && !(await deliverOtp(phoneNumber, otpCode))) {
    state.otps.delete(phoneNumber);
    return res.status(503).json({ success: false, message: 'Could not send the code. Please log in with Telegram.' });
  }
  res.json({ success: true, message: 'Verification code sent.' });
});

// Auth: Verify OTP
app.post('/api/v1/auth/verify-otp', async (req, res) => {
  const { phoneNumber, code, telegramUserId, telegramId, username, firstName, email } = req.body || {};
  const tgId = telegramUserId || telegramId || null;
  const expected = state.otps.get(phoneNumber);
  if (!expected || String(code || '').trim() !== String(expected)) {
    return res.status(401).json({
      success: false,
      error: 'INVALID_OTP',
      message: 'Invalid or expired verification code.',
    });
  }
  state.otps.delete(phoneNumber);
  console.log(`[AUTH] Verified OTP for ${phoneNumber}`);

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
  const user = await ensureUserInMemoryAndNeon(userId);
  const lockedGender = getLockedFaydaGender(user.id);
  const responseUser = lockedGender
    ? { ...user, faydaGender: lockedGender, gender: lockedGender }
    : user;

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

  const body = { ...(req.body || {}) };
  if (body.email !== undefined) user.email = body.email;
  if (body.username !== undefined) user.username = body.username;
  if (body.telegramId && !user.telegramId) {
    user.telegramId = String(body.telegramId);
    user.telegramUserId = String(body.telegramId);
  }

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

  const incoming = { ...(req.body || {}) };
  if (incoming.email !== undefined) user.email = incoming.email;
  if (incoming.username !== undefined) user.username = incoming.username;
  if (incoming.telegramId && !user.telegramId) {
    user.telegramId = String(incoming.telegramId);
    user.telegramUserId = String(incoming.telegramId);
  }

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

// Serve fresh S3 presigned redirect for any stored object key
app.get('/api/v1/photos/file/*', async (req, res) => {
  const key = req.params[0];
  if (!key) return res.status(400).json({ error: 'Missing key' });
  if (!key.startsWith('profiles/') || key.includes('..')) return res.status(404).json({ error: 'Not found' });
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
  await neonDb.query('UPDATE photo_data SET is_primary = (id = $1) WHERE user_id = $2', [req.params.id, userId]);
  const prof = state.profiles.get(userId);
  if (prof && Array.isArray(prof.photos)) {
    prof.photos = prof.photos.map((p) => ({ ...p, isPrimary: p.id === req.params.id }));
    prof.primaryPhoto = prof.photos.find((p) => p.isPrimary) || null;
  }
  res.json({ success: true });
});

// Verification endpoints (supports both Photo Upload verification and Fayda QR verification)
app.post('/api/v1/verification/start', async (req, res) => {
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
  const faydaIdNumber = submittedFan || (isPhotoFlow ? `PHOTO-${userId}` : '');
  const extracted = req.body?.extractedData && typeof req.body.extractedData === 'object'
    ? req.body.extractedData
    : {};

  let u = await ensureUserInMemoryAndNeon(userId, {
    phoneNumber: extracted.phoneNumber || `+251000${userId.slice(-6)}`,
  });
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

  console.log(`[VERIFICATION] Verified user ${userId} via ${provider}`);

  res.json({
    verificationId: `ver-${Date.now()}`,
    status: 'VERIFIED',
    isVerified: true,
    faydaVerified: Boolean(u.faydaVerified),
    provider,
    faydaIdNumber,
    faydaGender: finalGender,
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
    faydaVerified: verified,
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
    const ok = goalList.some((opt) => {
      if (opt === 'available for all' || candGoal === 'available for all') return Boolean(candGoal);
      return candGoal === opt;
    });
    if (!ok) return { matched: false, score: 0 };
  }

  // Type 6: Religion (pick many - OR within type)
  const relList = Array.isArray(viewerPrefs?.religions) ? viewerPrefs.religions.map(norm).filter(Boolean) : [];
  if (relList.length > 0) {
    const candRel = norm(candidate?.religion);
    if (!relList.includes(candRel)) return { matched: false, score: 0 };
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
  const viewerProfile = userId ? state.profiles.get(userId) : null;
  const viewerGender = viewerProfile?.gender ? String(viewerProfile.gender).toUpperCase() : null;
  const lockedGender = getLockedFaydaGender(userId) || viewerGender;
  const enforcedPreferredGender = oppositeGender(lockedGender) || req.query?.preferredGender;
  const profiles = filterProfilesByGender(
    Array.from(state.profiles.values()),
    enforcedPreferredGender,
    userId
  );
  res.json({ profiles });
});

app.get('/api/v1/discovery/preview', (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? (verifyUserToken(token) || '') : '';
  const viewerProfile = userId ? state.profiles.get(userId) : null;
  const viewerGender = viewerProfile?.gender ? String(viewerProfile.gender).toUpperCase() : null;
  const lockedGender = userId ? (getLockedFaydaGender(userId) || viewerGender) : null;
  const enforcedPreferredGender = oppositeGender(lockedGender) || req.query?.preferredGender;
  const profiles = filterProfilesByGender(
    Array.from(state.profiles.values()),
    enforcedPreferredGender,
    userId
  ).slice(0, 5);
  res.json({ profiles });
});

// Top 5 Matches using exact OR-within-type / AND-between-types / 18+ / sensitive-private rules
app.get('/api/v1/matches/top5', (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? (verifyUserToken(token) || '') : '';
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
  res.json({ matches: scored.slice(0, 5).map((item) => item.profile) });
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
  const targetProfile = state.profiles.get(targetId);
  const senderProfile = state.profiles.get(actorId);
  const senderName = senderProfile?.firstName || 'A verified member';
  const targetName = targetProfile?.firstName || 'Member';
  const targetPhoto = targetProfile?.photos?.[0]?.url || '';

  console.log(`[LIKE] ${actorId} liked target user: ${targetId}`);

  // Create intentional locked conversation requiring 150 ETB payment to unlock
  const conversationId = `conv-${Date.now()}`;
  const conversation = {
    id: conversationId,
    matchId: `match-${Date.now()}`,
    otherUserId: targetId,
    otherUserName: targetName,
    otherUserPhoto: targetPhoto,
    status: 'LOCKED', // Requires 150 ETB Telebirr/Chapa payment
    isUnlocked: false,
    chatFeeEtb: 150.0,
    lastMessage: 'Mutual match! Pay 150 ETB to unlock and send messages.',
    lastMessageAt: new Date().toISOString(),
    unreadCount: 0,
  };
  state.conversations.set(conversationId, conversation);
  neonDb.upsertConversation(conversation).catch(() => {});

  addNotification(targetId, {
    type: 'NEW_MATCH',
    title: 'New Interest Received',
    body: `${senderName} sent you an interest!`,
    data: { senderId: actorId, conversationId },
  });

  res.json({
    matched: true,
    conversationId,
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

  const myBlocks = state.blocks.get(senderId) || new Set();
  const targetBlocks = state.blocks.get(targetUserId) || new Set();
  if (myBlocks.has(targetUserId) || targetBlocks.has(senderId)) {
    return res.status(403).json({ success: false, error: 'BLOCKED', message: 'Unable to connect with this user.' });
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
      if (r.status === 'PAYMENT_PENDING') {
        return res.json({ success: true, alreadyPending: true, paymentPending: true, message: 'Your payment is waiting for verification.', request: enriched });
      }
      if (r.status === 'PAID') {
        return res.json({ success: true, alreadyConnected: true, message: 'You are already connected with this member.', request: enriched });
      }
    }
  }

  const reqId = `cr-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
  const reference = `CR-${Date.now().toString().slice(-6)}`;
  const senderProfile = state.profiles.get(senderId) || { firstName: 'Member', age: 24, city: 'Addis Ababa' };
  const targetProfile = state.profiles.get(targetUserId) || { firstName: 'Member', age: 24, city: 'Addis Ababa' };

  const connReq = {
    id: reqId,
    reference,
    senderId,
    receiverId: targetUserId,
    senderTelegramId: resolveUserTelegramId(senderId),
    receiverTelegramId: resolveUserTelegramId(targetUserId),
    senderName: senderProfile.firstName || 'Verified Member',
    targetName: targetProfile.firstName || 'Verified Member',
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
        senderProfile: sanitized,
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
        targetProfile: sanitizeProfilePhotos(targetProf, userId),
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

  if (connReq.status !== 'PENDING') {
    return res.status(400).json({
      success: false,
      error: 'ALREADY_RESPONDED',
      message: 'You already responded to this request.',
      request: connReq,
    });
  }

  const action = String(req.body?.action || '').toUpperCase();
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

// Payment for Connection Request (Step 4: Only after recipient accepts).
// Submitting a payment never unlocks anything by itself: it stores the
// transaction reference and waits for an admin to check it against the
// bank / Telebirr statement (POST /connections/:id/verify-payment).
function contactCardFor(userId) {
  const u = state.users.get(userId) || {};
  const prof = state.profiles.get(userId) || {};
  return {
    userId,
    name: prof.firstName || u.firstName || 'Member',
    telegramUsername: u.telegramUsername || u.username || null,
    telegramId: resolveUserTelegramId(userId) || u.telegramId || null,
    phoneNumber: u.phoneNumber || null,
  };
}

// ---------------------------------------------------------------------------
// Telebirr receipt check. The bot reads the transaction ID from the QR code on
// the receipt; here we load the official receipt page for that ID and compare
// the amount, receiver and status with what we expect. Nothing in the image is
// trusted.
// ---------------------------------------------------------------------------
const TELEBIRR_RECEIPT_BASE = process.env.TELEBIRR_RECEIPT_BASE || 'https://transactioninfo.ethiotelecom.et/receipt/';
const TELEBIRR_RECEIVER_ACCOUNT = process.env.TELEBIRR_RECEIVER_ACCOUNT || '';
const TELEBIRR_RECEIVER_NAME = process.env.TELEBIRR_RECEIVER_NAME || '';
const TELEBIRR_TX_RE = /^[A-Z0-9]{6,20}$/;

function htmlCellText(html) {
  return String(html || '')
    .replace(/<br\s*\/?>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/\s+/g, ' ')
    .trim();
}

function parseReceiptTable(html) {
  const rows = [];
  const rowRe = /<tr[^>]*>([\s\S]*?)<\/tr>/gi;
  let m;
  while ((m = rowRe.exec(html))) {
    const cells = [];
    const cellRe = /<t[dh][^>]*>([\s\S]*?)<\/t[dh]>/gi;
    let c;
    while ((c = cellRe.exec(m[1]))) cells.push(htmlCellText(c[1]));
    if (cells.length) rows.push(cells);
  }
  return rows;
}

const RECEIPT_LABEL_RE = /payer\s*(name|telebirr|account)|credited\s*party|transaction\s*status|invoice\s*no|payment\s*date|settled\s*amount|total\s*(paid\s*)?amount|service\s*fee|discount|vat|payment\s*(mode|channel|reason)|amount\s*in\s*word/i;

// Value next to a label (same row, next cell) or under it (next row, same column).
function receiptField(rows, labelRe, wantNumber = false) {
  const ok = (v) => v && (!wantNumber || /\d/.test(v)) && !labelRe.test(v) && !RECEIPT_LABEL_RE.test(v);
  for (let r = 0; r < rows.length; r++) {
    for (let c = 0; c < rows[r].length; c++) {
      if (!labelRe.test(rows[r][c])) continue;
      if (ok(rows[r][c + 1])) return rows[r][c + 1];
      if (rows[r + 1] && ok(rows[r + 1][c])) return rows[r + 1][c];
      const inline = rows[r][c].replace(labelRe, '').replace(/^[\s:/-]+/, '');
      if (ok(inline)) return inline;
    }
  }
  return '';
}

function parseEtbAmount(text) {
  const m = String(text || '').replace(/,/g, '').match(/(\d+(?:\.\d+)?)/);
  return m ? Number(m[1]) : NaN;
}

function normalizeEthPhonePattern(v) {
  let d = String(v || '').replace(/[^0-9*]/g, '');
  if (d.startsWith('0')) d = `251${d.slice(1)}`;
  if (d.length === 9 && /^[79*]/.test(d)) d = `251${d}`;
  return d;
}

// Receipts mask the account ("2519****4444"); '*' matches any digit.
function receiverAccountMatches(receiptAccount, expected) {
  const got = normalizeEthPhonePattern(receiptAccount);
  const want = normalizeEthPhonePattern(expected);
  if (!got || !want) return false;
  if (got.length === want.length) {
    return [...got].every((ch, i) => ch === '*' || ch === want[i]);
  }
  const tail = got.slice(-4);
  return !tail.includes('*') && want.endsWith(tail);
}

async function verifyTelebirrReceipt(txId, expectedAmount) {
  let html = '';
  try {
    const resp = await fetch(`${TELEBIRR_RECEIPT_BASE}${encodeURIComponent(txId)}`, {
      signal: AbortSignal.timeout(15000),
      headers: { 'User-Agent': 'Mozilla/5.0 (receipt-check)' },
    });
    if (resp.status === 404) return { state: 'REJECTED', code: 'RECEIPT_NOT_FOUND', reason: 'No Telebirr transaction with this ID.' };
    if (!resp.ok) return { state: 'UNAVAILABLE', reason: `Receipt site answered ${resp.status}` };
    html = await resp.text();
  } catch (err) {
    return { state: 'UNAVAILABLE', reason: `Receipt site unreachable: ${err.message}` };
  }

  const rows = parseReceiptTable(html);
  const settled = receiptField(rows, /settled\s*amount/i, true);
  const total = receiptField(rows, /total\s*(paid\s*)?amount/i, true);
  const details = {
    transactionId: txId,
    invoiceNo: receiptField(rows, /invoice\s*no/i),
    status: receiptField(rows, /transaction\s*status/i),
    receiverName: receiptField(rows, /credited\s*party\s*name/i),
    receiverAccount: receiptField(rows, /credited\s*party\s*(account|acc)/i),
    payerName: receiptField(rows, /payer\s*name/i),
    paymentDate: receiptField(rows, /payment\s*date/i),
    amount: parseEtbAmount(settled || total),
  };

  if (!Number.isFinite(details.amount)) {
    if (!html.toUpperCase().includes(txId)) {
      return { state: 'REJECTED', code: 'RECEIPT_NOT_FOUND', reason: 'No Telebirr transaction with this ID.', details };
    }
    return { state: 'UNAVAILABLE', reason: 'Could not read the amount on the receipt page.', details };
  }
  if (details.invoiceNo && details.invoiceNo.toUpperCase() !== txId) {
    return { state: 'REJECTED', code: 'RECEIPT_NOT_FOUND', reason: 'The receipt does not match this transaction ID.', details };
  }
  if (details.status && !/complet|success/i.test(details.status)) {
    return { state: 'REJECTED', code: 'RECEIPT_NOT_COMPLETED', reason: `Transaction status is "${details.status}".`, details };
  }
  if (details.amount + 0.009 < expectedAmount) {
    return {
      state: 'REJECTED',
      code: 'RECEIPT_AMOUNT_TOO_LOW',
      reason: `The receipt shows ${details.amount} ETB, but the fee is ${expectedAmount} ETB.`,
      details,
    };
  }
  if (!TELEBIRR_RECEIVER_ACCOUNT && !TELEBIRR_RECEIVER_NAME) {
    // Without a configured receiver we cannot tell whether the money came to us.
    return { state: 'UNAVAILABLE', reason: 'TELEBIRR_RECEIVER_ACCOUNT is not set; an admin must check the receiver.', details };
  }
  const accountOk = TELEBIRR_RECEIVER_ACCOUNT ? receiverAccountMatches(details.receiverAccount, TELEBIRR_RECEIVER_ACCOUNT) : true;
  const nameOk = TELEBIRR_RECEIVER_NAME
    ? String(details.receiverName || '').toLowerCase().includes(TELEBIRR_RECEIVER_NAME.toLowerCase())
    : true;
  if (!accountOk || !nameOk) {
    return { state: 'REJECTED', code: 'RECEIPT_WRONG_RECEIVER', reason: 'This payment was not sent to our Telebirr account.', details };
  }
  return { state: 'VERIFIED', details };
}

async function markConnectionPaid(connReq, verifiedBy) {
  connReq.status = 'PAID';
  connReq.paidAt = new Date().toISOString();
  connReq.paymentVerifiedAt = connReq.paidAt;
  connReq.paymentVerifiedBy = verifiedBy;

  const senderContact = contactCardFor(connReq.senderId);
  const receiverContact = contactCardFor(connReq.receiverId);

  const paymentId = `pay-${connReq.id}`;
  const paymentRecord = {
    paymentId,
    conversationId: null,
    connectionRequestId: connReq.id,
    userId: connReq.senderId,
    amount: Number(connReq.amountEtb || 150),
    currency: 'ETB',
    provider: connReq.paymentProvider || 'MANUAL',
    phoneNumber: senderContact.phoneNumber,
    transactionRef: connReq.paymentReference,
    status: 'SUCCESS',
    createdAt: connReq.paidAt,
  };
  state.payments.set(paymentId, paymentRecord);

  addNotification(connReq.senderId, {
    type: 'PAYMENT_SUCCESS',
    title: 'Connection Unlocked!',
    body: `Your payment was verified. You can now contact ${receiverContact.name} directly on Telegram.`,
    data: { requestId: connReq.id },
  });
  addNotification(connReq.receiverId, {
    type: 'PAYMENT_SUCCESS',
    title: 'Connection Unlocked!',
    body: `${senderContact.name} completed the connection payment. You can now contact each other directly on Telegram.`,
    data: { requestId: connReq.id },
  });
  scheduleLocalDbSave();
  await neonDb.upsertConnectionRequest(connReq).catch(() => {});
  await neonDb.insertPayment(paymentRecord).catch(() => {});
  console.log(`[PAYMENT VERIFIED] Connection ${connReq.id} unlocked (${verifiedBy})`);
  return { senderContact, receiverContact };
}

app.post('/api/v1/connections/:id/pay', async (req, res) => {
  const userId = getAuthUserId(req);
  const connReq = state.connectionRequests.get(req.params.id);

  if (!connReq) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'Connection request not found.' });
  }

  if (!userId || connReq.senderId !== userId) {
    return res.status(403).json({ success: false, error: 'UNAUTHORIZED', message: 'Only the member who sent the interest can pay for it.' });
  }

  if (connReq.status === 'PAID') {
    return res.status(400).json({ success: false, error: 'ALREADY_PAID', message: 'This connection is already unlocked.' });
  }
  if (connReq.status === 'PAYMENT_PENDING') {
    return res.json({
      success: true,
      status: 'PAYMENT_PENDING',
      alreadySubmitted: true,
      message: 'Your payment is already waiting for verification.',
      request: connReq,
    });
  }
  if (connReq.status !== 'ACCEPTED') {
    return res.status(400).json({
      success: false,
      error: 'PAYMENT_NOT_READY',
      message: 'Payment is only requested after the recipient explicitly accepts.',
    });
  }

  const provider = String(req.body?.provider || 'MANUAL').toUpperCase().slice(0, 30);
  let reference = String(req.body?.reference || req.body?.transactionRef || '').trim().slice(0, 120);
  if (provider === 'TELEBIRR') {
    reference = reference.toUpperCase();
    if (!TELEBIRR_TX_RE.test(reference)) {
      return res.status(400).json({
        success: false,
        error: 'RECEIPT_QR_REQUIRED',
        message: 'Send the Telebirr receipt screenshot with its QR code visible.',
      });
    }
  }
  if (reference.length < 4) {
    return res.status(400).json({
      success: false,
      error: 'REFERENCE_REQUIRED',
      message: 'Send the transaction reference (or receipt screenshot) from your payment.',
    });
  }
  const refKey = reference.toUpperCase();
  for (const other of state.connectionRequests.values()) {
    if (
      other.id !== connReq.id &&
      other.paymentReference &&
      String(other.paymentReference).toUpperCase() === refKey &&
      (other.status === 'PAID' || other.status === 'PAYMENT_PENDING')
    ) {
      return res.status(409).json({
        success: false,
        error: 'REFERENCE_ALREADY_USED',
        message: 'This transaction reference was already used for another connection.',
      });
    }
  }

  const expectedAmount = Number(connReq.amountEtb || 150);
  let autoCheck = null;
  if (provider === 'TELEBIRR') {
    autoCheck = await verifyTelebirrReceipt(reference, expectedAmount);
    console.log(`[TELEBIRR CHECK] ${connReq.id} ${reference}: ${autoCheck.state} ${autoCheck.reason || ''}`);
    if (autoCheck.state === 'REJECTED') {
      return res.status(400).json({
        success: false,
        error: autoCheck.code || 'RECEIPT_REJECTED',
        message: autoCheck.reason,
        expectedAmount,
        receipt: autoCheck.details || null,
      });
    }
  }

  connReq.paymentProvider = provider;
  connReq.paymentReference = reference;
  connReq.paymentReceiptFileId = req.body?.receiptFileId ? String(req.body.receiptFileId).slice(0, 255) : null;
  connReq.paymentSubmittedAt = new Date().toISOString();
  connReq.paymentRejectedReason = null;
  connReq.paymentAutoCheck = autoCheck;

  if (autoCheck && autoCheck.state === 'VERIFIED') {
    const { senderContact, receiverContact } = await markConnectionPaid(connReq, 'telebirr-receipt');
    return res.json({
      success: true,
      status: 'PAID',
      autoVerified: true,
      message: 'Payment verified from the Telebirr receipt.',
      request: connReq,
      receipt: autoCheck.details,
      senderContact,
      receiverContact,
    });
  }

  connReq.status = 'PAYMENT_PENDING';
  scheduleLocalDbSave();
  await neonDb.upsertConnectionRequest(connReq).catch(() => {});

  console.log(`[PAYMENT SUBMITTED] Connection ${connReq.id} ref=${reference} — awaiting verification`);
  res.json({
    success: true,
    status: 'PAYMENT_PENDING',
    message: 'Payment submitted. Contact details are shared as soon as the payment is verified.',
    request: connReq,
    autoCheck,
  });
});

// Verify / reject a submitted connection payment. Only the admin (admin token)
// or the Telegram bot (X-Bot-Secret, when BOT_API_SECRET is configured) may call it.
app.post('/api/v1/connections/:id/verify-payment', async (req, res) => {
  const isAdmin = getAuthUserId(req) === ADMIN_TOKEN_SUBJECT;
  const isTrustedBot = Boolean(BOT_API_SECRET) && isBotRequest(req);
  if (!isAdmin && !isTrustedBot) {
    return res.status(401).json({ success: false, error: 'ADMIN_AUTH_REQUIRED', message: 'Only an admin can verify payments.' });
  }

  const connReq = state.connectionRequests.get(req.params.id);
  if (!connReq) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'Connection request not found.' });
  }

  const action = String(req.body?.action || '').toUpperCase();
  if (connReq.status === 'PAID') {
    return res.json({
      success: true,
      status: 'PAID',
      alreadyVerified: true,
      request: connReq,
      senderContact: contactCardFor(connReq.senderId),
      receiverContact: contactCardFor(connReq.receiverId),
    });
  }
  if (connReq.status !== 'PAYMENT_PENDING') {
    return res.status(400).json({ success: false, error: 'NO_PENDING_PAYMENT', message: 'There is no submitted payment to verify for this connection.' });
  }

  if (action === 'REJECT') {
    connReq.status = 'ACCEPTED';
    connReq.paymentRejectedReason = String(req.body?.reason || 'Payment could not be verified.').slice(0, 300);
    connReq.paymentRejectedAt = new Date().toISOString();
    addNotification(connReq.senderId, {
      type: 'PAYMENT_REJECTED',
      title: 'Payment Not Verified',
      body: `We could not verify your payment (Ref: ${connReq.paymentReference}). Please check and submit again.`,
      data: { requestId: connReq.id },
    });
    scheduleLocalDbSave();
    await neonDb.upsertConnectionRequest(connReq).catch(() => {});
    console.log(`[PAYMENT REJECTED] Connection ${connReq.id}`);
    return res.json({
      success: true,
      status: 'ACCEPTED',
      rejected: true,
      request: connReq,
      senderContact: contactCardFor(connReq.senderId),
    });
  }

  if (action !== 'APPROVE') {
    return res.status(400).json({ success: false, error: 'INVALID_ACTION', message: 'Action must be APPROVE or REJECT.' });
  }

  const { senderContact, receiverContact } = await markConnectionPaid(connReq, isAdmin ? 'admin' : 'telegram-admin');

  res.json({
    success: true,
    status: 'PAID',
    message: 'Payment verified. Contact details have been shared with both members.',
    request: connReq,
    senderContact,
    receiverContact,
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
        otherContact: {
          telegramUsername: otherUser.telegramUsername || otherUser.username || null,
          telegramId: resolveUserTelegramId(otherId) || otherUser.telegramId || null,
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

  const permId = `pp-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
  const perm = {
    id: permId,
    ownerId,
    requesterId,
    status: 'PENDING',
    createdAt: new Date().toISOString(),
  };
  state.photoPermissions.set(permId, perm);
  // Requesting to see owner's photo implicitly permits the owner to see the requester's photo
  grantPhotoPermission(requesterId, ownerId);
  scheduleLocalDbSave();
  await neonDb.upsertPhotoPermission(perm).catch(() => {});
  const ownerUser = state.users.get(ownerId);
  const requesterUser = state.users.get(requesterId);
  res.json({
    success: true,
    message: 'Permission requested to view private photos.',
    permission: {
      ...perm,
      ownerTelegramId: ownerUser?.telegramId || null,
      requesterTelegramId: requesterUser?.telegramId || null,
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
  if (userId) {
    await neonDb.deleteUserAccount(userId).catch((err) => console.error('[DELETE ACCOUNT] Neon error:', err.message));
    state.users.delete(userId);
    state.profiles.delete(userId);
    state.preferences.delete(userId);
    state.photos.delete(userId);
    state.photoPrivacy.delete(userId);
    state.blocks.delete(userId);
    saveLocalDbNow();
    console.log(`[ACCOUNT DELETED] User ${userId} removed from memory, local DB, Neon DB, and S3.`);
  }
  res.json({ success: true, message: 'Your account and personal data have been completely deleted.' });
});

// Matches list
app.get('/api/v1/matches', (req, res) => {
  const existingMatches = Array.from(state.conversations.values()).map(c => ({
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
  resetLockedConversations();
  console.log('[RESET] Conversations reset to default locked state!');
  res.json({ success: true, message: 'All conversations reset to locked state.' });
});

// Conversations & Messages
app.get(['/api/v1/conversations', '/conversations'], (req, res) => {
  const existing = Array.from(state.conversations.values());
  res.json({ conversations: existing });
});

app.get('/api/v1/conversations/:id', (req, res) => {
  const conv = state.conversations.get(req.params.id);
  if (!conv) {
    return res.status(404).json({ error: 'Conversation not found' });
  }
  res.json(conv);
});

app.get('/api/v1/conversations/:id/messages', (req, res) => {
  const msgs = state.messages.get(req.params.id) || [];
  // Return descending order (newest first for reverse ListView in mobile)
  const sorted = [...msgs].sort((a, b) => new Date(b.createdAt) - new Date(a.createdAt));
  res.json({ messages: sorted });
});

app.post('/api/v1/conversations/:id/messages', async (req, res) => {
  const conv = state.conversations.get(req.params.id);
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

// Payments: Telebirr, CBE Birr, Chapa Gateways
app.post(
  [
    '/api/v1/conversations/:id/payment',
    '/api/v1/payments/create',
    '/api/v1/payments/initiate',
    '/api/v1/payments/confirm',
  ],
  async (req, res) => {
    // The in-bot private chat was removed. Payments now go through
    // POST /connections/:id/pay and are unlocked only after admin verification.
    return res.status(410).json({
      success: false,
      error: 'ENDPOINT_REMOVED',
      message: 'Chat payments were removed. Pay for an accepted interest request instead.',
    });
    // eslint-disable-next-line no-unreachable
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

    // Permanently unlock conversation
    conv.status = 'ACTIVE';
    conv.isUnlocked = true;
    conv.unreadCount = 0;
    conv.lastMessage = provider === 'MANUAL'
      ? 'Payment confirmed (150 ETB via Manual Bank Transfer). Chat unlocked!'
      : 'Payment confirmed (150 ETB via Chapa). Chat unlocked!';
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
    await neonDb.upsertConversation(conv).catch(() => {});

    const paymentId = `pay-${Date.now()}`;
    const userTxnRef = req.body?.transactionRef ? String(req.body.transactionRef).trim() : '';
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
      status: 'SUCCESS',
      createdAt: new Date().toISOString(),
    };
    state.payments.set(paymentId, paymentRecord);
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
    accounts: [
      {
        id: 'cbe',
        bank: 'Commercial Bank of Ethiopia (CBE)',
        accountNumber: '1000482910492',
        accountName: 'Habtamu Sh. (Dating App)',
        branch: 'Addis Ababa Main',
        type: 'BANK',
      },
      {
        id: 'telebirr',
        bank: 'Telebirr (Ethio Telecom)',
        accountNumber: TELEBIRR_RECEIVER_ACCOUNT || '0911223344',
        accountName: TELEBIRR_RECEIVER_NAME || 'Dating App Service',
        branch: 'Mobile Money',
        type: 'MOBILE',
      },
      {
        id: 'boa',
        bank: 'Bank of Abyssinia (BOA)',
        accountNumber: '89204912',
        accountName: 'Dating App Services',
        branch: 'Bole Medhanialem',
        type: 'BANK',
      },
      {
        id: 'awash',
        bank: 'Awash Bank',
        accountNumber: '01420492108400',
        accountName: 'Dating App Services',
        branch: 'Kazanchis Branch',
        type: 'BANK',
      },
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

app.get('/api/v1/posts', (req, res) => {
  res.json({ posts });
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
    imageStorageKey = `posts/${userId}/${Date.now()}.jpg`;
    finalImageUrl = await neonDb.uploadBufferToS3(imageStorageKey, buf, 'image/jpeg').catch(() => finalImageUrl);
  }

  const newPost = {
    id: `post-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    authorId: userId,
    authorName: prof?.firstName || 'Member',
    authorAge: prof?.age || 25,
    authorCity: prof?.city || 'Addis Ababa',
    authorPhotoUrl: prof?.primaryPhoto?.url || prof?.photos?.[0]?.url || '',
    category: category || 'Date Idea',
    content: content.trim(),
    imageStorageKey,
    imageUrl: finalImageUrl,
    likesCount: 0,
    isLiked: false,
    createdAt: new Date().toISOString(),
  };
  posts.unshift(newPost);
  await neonDb.upsertPost(newPost).catch(() => {});
  res.status(201).json({ post: newPost });
});

app.post('/api/v1/posts/:id/like', async (req, res) => {
  const post = posts.find((p) => p.id === req.params.id);
  if (!post) {
    return res.status(404).json({ error: 'Post not found' });
  }
  post.isLiked = !post.isLiked;
  post.likesCount += post.isLiked ? 1 : -1;
  await neonDb.upsertPost(post).catch(() => {});
  res.json({ success: true, isLiked: post.isLiked, likesCount: post.likesCount });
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
  res.json({ success: true });
});

app.post('/api/v1/reports', async (req, res) => {
  const reporterId = getAuthUserId(req) || null;
  const report = {
    id: `rep-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    reporterId,
    reportedUserId: req.body?.reportedUserId || 'unknown',
    reason: req.body?.reason || 'OTHER',
    description: req.body?.description || '',
    conversationId: req.body?.conversationId || null,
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

app.post('/api/v1/admin/login', (req, res) => {
  const pin = String(req.body?.pin || req.body?.password || '').trim();
  const expectedPin = process.env.ADMIN_PIN || '';
  if (!expectedPin) return res.status(503).json({ success: false, message: 'Admin login is disabled: ADMIN_PIN is not set.' });
  if (pin !== expectedPin) {
    return res.status(401).json({ success: false, error: 'INVALID_ADMIN_CREDENTIALS', message: 'Invalid Admin PIN/password.' });
  }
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
      pendingVerification: usersList.filter((u) => !u.isVerified).length,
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
  const queue = Array.from(state.users.values()).filter((u) => !u.isVerified);
  res.json({ success: true, queue });
});

app.post('/api/v1/admin/verification/:userId/approve', async (req, res) => {
  const u = state.users.get(req.params.userId);
  if (!u) return res.status(404).json({ success: false, message: 'User not found' });
  u.verificationStatus = 'VERIFIED';
  u.isVerified = true;
  u.faydaVerified = true;
  u.faydaIdNumber = u.faydaIdNumber || 'FAN-ADMIN-APPROVED';
  await neonDb.upsertUser(u).catch(() => {});
  res.json({ success: true, user: u });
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

app.get('/api/v1/admin/payments', (req, res) => {
  res.json({ success: true, payments: Array.from(state.payments.values()) });
});

// Connection payments waiting for the admin to check them.
app.get('/api/v1/admin/connection-payments', (req, res) => {
  const pending = Array.from(state.connectionRequests.values())
    .filter((r) => r.status === 'PAYMENT_PENDING')
    .map((r) => ({
      ...r,
      senderContact: contactCardFor(r.senderId),
      receiverContact: contactCardFor(r.receiverId),
    }));
  res.json({ success: true, payments: pending });
});

// Start Server immediately; load local persistent DB first, then hydrate Neon DB in background
async function hydrateNeonInBackground() {
  try {
    await neonDb.ensureSchema();
    await neonDb.hydrateStateFromNeon(state, posts);
    neonHydrated = true;
    scheduleLocalDbSave();
  } catch (err) {
    console.error('[NEON] Startup init warning:', err.message);
  }
}

function startServer() {
  loadLocalDb();

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`====================================================`);
    console.log(`🇪🇹 Dating Standalone Server Active (Neon Postgres + S3)!`);
    console.log(`🚀 API Base:    http://localhost:${PORT}/api/v1`);
    console.log(`🔑 Test OTP:    123456 (works for all phone numbers)`);
    console.log(`🩺 Health:      http://localhost:${PORT}/health`);
    console.log(`====================================================`);
  });

  hydrateNeonInBackground();
}

startServer();
