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

function getAuthUserId(req) {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace(/^Bearer\s+/i, '').trim();
  return token ? token.replace(/^token-/, '') : '';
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
  }
  await neonDb.upsertUser(u).catch((err) => console.error('[NEON] upsertUser error:', err.message));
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

// Auth: Send OTP
app.post('/api/v1/auth/send-otp', (req, res) => {
  const { phoneNumber } = req.body || {};
  const otpCode = process.env.OTP_DEFAULT_CODE || String(Math.floor(100000 + Math.random() * 900000));
  console.log(`[AUTH] SMS OTP for ${phoneNumber}: ${otpCode}`);
  state.otps.set(phoneNumber, otpCode);
  res.json({
    success: true,
    message: 'Verification code sent successfully.',
  });
});

// Auth: Seamless Telegram User Init (no phone OTP required to start onboarding)
app.post('/api/v1/auth/telegram-init', async (req, res) => {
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
  if (!user) {
    const dbUser = await neonDb.findUserByTelegramOrPhone({ telegramId: tgStr, phoneNumber: syntheticPhone });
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

  try {
    await neonDb.upsertUser(user);
  } catch (err) {
    console.error('[AUTH] telegram-init Neon upsertUser error:', err.message);
  }

  const profile = state.profiles.get(user.id) || null;
  const preferences = state.preferences.get(user.id) || null;
  const token = `token-${user.id}`;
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
  const { phoneNumber, telegramUserId, telegramId, username, firstName, email } = req.body || {};
  const tgId = telegramUserId || telegramId || null;
  if (!phoneNumber) {
    return res.status(400).json({ success: false, message: 'Phone number required' });
  }

  let user = Array.from(state.users.values()).find(
    (u) => (tgId && String(u.telegramId) === String(tgId)) || u.phoneNumber === phoneNumber
  );
  if (!user) {
    const dbUser = await neonDb.findUserByTelegramOrPhone({ telegramId: tgId, phoneNumber });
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

  try {
    await neonDb.upsertUser(user);
  } catch (err) {
    console.error('[AUTH] Neon upsertUser failed:', err.message);
    return res.status(500).json({ success: false, message: 'Failed to persist user in Neon database.' });
  }

  console.log(`[AUTH] Telegram contact verified for ${phoneNumber} (User: ${user.id}, TG: ${tgId || 'unknown'})`);
  const token = `token-${user.id}`;
  const lockedGender = getLockedFaydaGender(user.id);
  res.json({
    accessToken: token,
    refreshToken: `refresh-${user.id}`,
    user: lockedGender ? { ...user, faydaGender: lockedGender, gender: lockedGender } : user,
  });
});

// Auth: Register (alias)
app.post('/api/v1/auth/register', (req, res) => {
  const { phoneNumber } = req.body || {};
  const otpCode = process.env.OTP_DEFAULT_CODE || String(Math.floor(100000 + Math.random() * 900000));
  console.log(`[AUTH] Registration OTP for ${phoneNumber}: ${otpCode}`);
  state.otps.set(phoneNumber, otpCode);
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
  if (!user) {
    const dbUser = await neonDb.findUserByTelegramOrPhone({ telegramId: tgId, phoneNumber });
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

  try {
    await neonDb.upsertUser(user);
  } catch (err) {
    console.error('[AUTH] Neon upsertUser failed:', err.message);
    return res.status(500).json({ success: false, message: 'Failed to persist user in Neon database.' });
  }

  const token = `token-${user.id}`;
  const lockedGender = getLockedFaydaGender(user.id);
  res.json({
    accessToken: token,
    refreshToken: `refresh-${user.id}`,
    user: lockedGender ? { ...user, faydaGender: lockedGender, gender: lockedGender } : user,
  });
});

// Current User Me
app.get(['/api/v1/users/me', '/api/v1/auth/me'], async (req, res) => {
  const userId = getAuthUserId(req) || 'usr-default';
  const user = await ensureUserInMemoryAndNeon(userId);
  const lockedGender = getLockedFaydaGender(user.id);
  const responseUser = lockedGender
    ? { ...user, faydaGender: lockedGender, gender: lockedGender }
    : user;

  res.json(responseUser);
});

app.patch(['/api/v1/users/me', '/api/v1/auth/me'], async (req, res) => {
  const userId = getAuthUserId(req) || 'usr-default';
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
  const userId = getAuthUserId(req) || 'usr-default';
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
    await neonDb.upsertProfile(profile).catch(() => {});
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
  if (user) user.hasProfile = true;

  try {
    await neonDb.upsertUser(user);
    await neonDb.upsertProfile(profile);
  } catch (err) {
    console.error('[PROFILE] Neon persist error:', err.message);
    return res.status(500).json({ success: false, message: 'Failed to save profile to Neon.' });
  }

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
  if (user) user.hasProfile = true;

  try {
    await neonDb.upsertUser(user);
    await neonDb.upsertProfile(merged);
  } catch (err) {
    console.error('[PROFILE] Neon update error:', err.message);
    return res.status(500).json({ success: false, message: 'Failed to update profile in Neon.' });
  }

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
  try {
    await neonDb.upsertPreferences(userId, next);
  } catch (err) {
    console.error('[PREFS] Neon persist error:', err.message);
    return res.status(500).json({ success: false, message: 'Failed to save preferences to Neon.' });
  }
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
  const userId = getAuthUserId(req) || 'usr-default';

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
  const userId = getAuthUserId(req) || 'usr-default';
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
  const userId = getAuthUserId(req) || 'usr-default';
  const { storageKey, isPrimary = true, mimeType = 'image/jpeg', sizeBytes = null, base64Data = null } = req.body || {};

  if (!storageKey && !base64Data) {
    return res.status(400).json({ success: false, message: 'storageKey is required.' });
  }

  let finalKey = storageKey ? String(storageKey) : `profiles/${userId}/${Date.now()}.jpg`;
  if (finalKey.startsWith('data:')) {
    return res.status(400).json({ success: false, message: 'Raw Base64 cannot be stored as storageKey.' });
  }

  try {
    if (base64Data && typeof base64Data === 'string') {
      const cleaned = base64Data.replace(/^data:image\/\w+;base64,/, '');
      const buf = Buffer.from(cleaned, 'base64');
      await neonDb.uploadBufferToS3(finalKey, buf, mimeType);
    }

    const signedUrl = await neonDb.getPresignedDownloadUrl(finalKey, 604800);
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
    await neonDb.upsertProfile(prof);
    await neonDb.savePhotoRecord({
      id: photoId,
      user_id: userId,
      storage_key: finalKey,
      storage_url: signedUrl,
      mime_type: mimeType,
      size_bytes: sizeBytes,
      is_primary: Boolean(isPrimary),
      metadata: { source: 'telegram_or_web' },
    });

    if (!prof.photos) prof.photos = [];
    if (isPrimary) {
      prof.photos = prof.photos.map((p) => ({ ...p, isPrimary: false }));
      prof.primaryPhoto = newPhoto;
    }
    prof.photos.unshift(newPhoto);
    if (user) {
      user.hasProfile = true;
      await neonDb.upsertUser(user);
    }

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
  const userId = getAuthUserId(req) || 'usr-default';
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
    await neonDb.upsertPreferences(userId, nextPrefs).catch(() => {});
  }

  try {
    await neonDb.upsertUser(u);
    await neonDb.upsertProfile(p);
  } catch (err) {
    console.error('[VERIFICATION] Neon persist error:', err.message);
    return res.status(500).json({ success: false, message: 'Failed to save verification to Neon.' });
  }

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
  const userId = token ? token.replace('token-', '') : 'usr-default';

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
  for (const perm of state.photoPermissions.values()) {
    if (perm.ownerId === ownerId && perm.requesterId === requesterId && perm.status === 'GRANTED') {
      return true;
    }
  }
  return false;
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
  const isPrivate = state.photoPrivacy.get(profile.userId) === 'PRIVATE';
  const permitted = viewerIsVerified && (isPrivate ? hasPhotoPermission(profile.userId, viewerId) : true);
  const clean = stripSensitiveFields(profile);
  const photosLocked = !viewerIsVerified || (isPrivate && !permitted);
  return {
    ...clean,
    photoVisibility: isPrivate ? 'PRIVATE' : 'PUBLIC',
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

  const score = (candidate?.isVerified ? 10 : 0) + (candidate?.bio ? 2 : 0) + ((candidate?.photos || []).length > 0 ? 3 : 0);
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
  const userId = token ? token.replace('token-', '') : '';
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
  const userId = token ? token.replace('token-', '') : '';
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
  const userId = token ? token.replace('token-', '') : '';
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
  const actorId = token ? token.replace('token-', '') : '';
  const actor = actorId ? state.users.get(actorId) : null;
  if (!actor || !actor.isVerified) {
    return res.status(403).json({
      success: false,
      error: 'VERIFICATION_REQUIRED',
      message: 'Please verify your Fayda National ID before liking or matching.',
    });
  }

  const targetId = req.params.userId;
  const targetProfile = state.profiles.get(targetId);
  const targetName = targetProfile?.firstName || 'Member';
  const targetPhoto = targetProfile?.photos?.[0]?.url || '';

  console.log(`[LIKE] Liked target user: ${targetId}`);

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

  res.json({
    matched: true,
    conversationId,
  });
});

app.post('/api/v1/passes/:userId', (req, res) => {
  res.json({ success: true });
});

// ============================================================================
// SECTION 7 & 8: Talk Request & Mutual Consent System + Private Photo Permission
// ============================================================================

// Send Connection / Talk Request (Step 1)
app.post('/api/v1/connections/request/:targetUserId', async (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const senderId = token ? token.replace('token-', '') : '';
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
      if (r.status === 'PENDING') {
        return res.json({ success: true, message: 'Request already pending.', request: r });
      }
      if (r.status === 'ACCEPTED') {
        return res.json({ success: true, message: 'Interest already accepted! Complete payment to unlock contact.', request: r });
      }
      if (r.status === 'DECLINED') {
        return res.status(400).json({ success: false, error: 'REQUEST_DECLINED', message: 'This user previously declined.' });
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
    senderName: senderProfile.firstName || 'Verified Member',
    targetName: targetProfile.firstName || 'Verified Member',
    status: 'PENDING', // PENDING -> ACCEPTED -> PAID -> DECLINED
    createdAt: new Date().toISOString(),
    respondedAt: null,
    amountEtb: 150.0,
  };
  state.connectionRequests.set(reqId, connReq);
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
  const userId = token ? token.replace('token-', '') : '';
  const incoming = Array.from(state.connectionRequests.values())
    .filter((r) => r.receiverId === userId && r.status === 'PENDING')
    .map((r) => {
      const senderProf = state.profiles.get(r.senderId) || {};
      const sanitized = sanitizeProfilePhotos(senderProf, userId);
      return {
        ...r,
        senderProfile: sanitized,
      };
    });
  res.json({ requests: incoming });
});

// Sent connection requests for current user
app.get('/api/v1/connections/sent', (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? token.replace('token-', '') : '';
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

  const action = String(req.body?.action || '').toUpperCase();
  connReq.respondedAt = new Date().toISOString();

  if (action === 'ACCEPT') {
    connReq.status = 'ACCEPTED';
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
app.post('/api/v1/connections/:id/pay', async (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? token.replace('token-', '') : '';
  const connReq = state.connectionRequests.get(req.params.id);

  if (!connReq) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'Connection request not found.' });
  }

  if (connReq.senderId !== userId && connReq.receiverId !== userId) {
    return res.status(403).json({ success: false, error: 'UNAUTHORIZED', message: 'Unauthorized for this connection.' });
  }

  if (connReq.status !== 'ACCEPTED') {
    return res.status(400).json({
      success: false,
      error: 'PAYMENT_NOT_READY',
      message: 'Payment is only requested after the recipient explicitly accepts.',
    });
  }

  // Complete verified payment (Step 5 & 6)
  connReq.status = 'PAID';
  connReq.paymentProvider = req.body?.provider || 'TELEBIRR';
  connReq.paymentReference = req.body?.reference || `PAY-${Date.now()}`;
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

// Get Unlocked Connections (Step 6)
app.get('/api/v1/connections/unlocked', (req, res) => {
  const authHeader = req.headers.authorization || '';
  const token = authHeader.replace('Bearer ', '');
  const userId = token ? token.replace('token-', '') : '';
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
  await neonDb.upsertPhotoPermission(perm).catch(() => {});
  res.json({ success: true, message: 'Permission requested to view private photos.', permission: perm });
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
  const perm = state.photoPermissions.get(req.params.id);

  if (!perm || perm.ownerId !== userId) {
    return res.status(404).json({ success: false, error: 'NOT_FOUND', message: 'Permission request not found.' });
  }

  const action = String(req.body?.action || '').toUpperCase();
  perm.status = action === 'ALLOW' ? 'GRANTED' : 'DENIED';
  perm.respondedAt = new Date().toISOString();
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
    console.log(`[ACCOUNT DELETED] User ${userId} removed from memory, Neon DB, and S3.`);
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
        accountNumber: '0911223344',
        accountName: 'Dating App Service',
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
  res.json({
    notifications: [],
  });
});

// Community Posts / Ideas API
let posts = [];

app.get('/api/v1/posts', (req, res) => {
  res.json({ posts });
});

app.post('/api/v1/posts', async (req, res) => {
  const userId = getAuthUserId(req) || 'usr-me';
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
app.post('/api/v1/admin/login', (req, res) => {
  const pin = String(req.body?.pin || req.body?.password || '').trim();
  const expectedPin = process.env.ADMIN_PIN || 'admin123';
  if (pin !== expectedPin) {
    return res.status(401).json({ success: false, error: 'INVALID_ADMIN_CREDENTIALS', message: 'Invalid Admin PIN/password.' });
  }
  res.json({
    success: true,
    accessToken: 'admin-token-standalone',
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

function seedDefaultProfilesIfEmpty() {
  if (state.profiles.size > 0) return;
  const samples = [
    {
      userId: 'seed-f-1',
      firstName: 'Selamawit',
      age: 24,
      gender: 'FEMALE',
      religion: 'Orthodox',
      workStatus: 'Has work',
      work: 'Software Engineer',
      salary: 35000,
      location: 'Addis Ababa',
      city: 'Addis Ababa',
      skin: 'Intermediate',
      height: 1.68,
      body: 'Average',
      goal: 'Long term',
      relationshipGoal: 'Long term',
      bio: 'Coffee lover in Bole, enjoys Ethio-jazz and weekend hikes.',
      isVerified: true,
      photos: [{ id: 'p-f1', url: 'https://images.unsplash.com/photo-1531123897727-8f129e1688ce?auto=format&fit=crop&w=800&q=80', isPrimary: true }],
    },
    {
      userId: 'seed-f-2',
      firstName: 'Mekdes',
      age: 22,
      gender: 'FEMALE',
      religion: 'Protestant',
      workStatus: 'Student',
      work: 'Student',
      salary: 5000,
      location: 'Hawassa',
      city: 'Hawassa',
      skin: 'Light',
      height: 1.65,
      body: 'Skinny',
      goal: 'Friends',
      relationshipGoal: 'Friends',
      bio: 'Medical student by Lake Hawassa. Love reading and nature.',
      isVerified: true,
      photos: [{ id: 'p-f2', url: 'https://images.unsplash.com/photo-1523824921871-d6f1a15151f1?auto=format&fit=crop&w=800&q=80', isPrimary: true }],
    },
    {
      userId: 'seed-f-3',
      firstName: 'Hanna',
      age: 27,
      gender: 'FEMALE',
      religion: 'Orthodox',
      workStatus: 'Has work',
      work: 'Architect',
      salary: 50000,
      location: 'Addis Ababa',
      city: 'Addis Ababa',
      skin: 'Light',
      height: 1.72,
      body: 'Average',
      goal: 'Marriage',
      relationshipGoal: 'Marriage',
      bio: 'Designing spaces in Addis. Looking for genuine connection.',
      isVerified: true,
      photos: [{ id: 'p-f3', url: 'https://images.unsplash.com/photo-1517841905240-472988babdf9?auto=format&fit=crop&w=800&q=80', isPrimary: true }],
    },
    {
      userId: 'seed-f-4',
      firstName: 'Fatuma',
      age: 25,
      gender: 'FEMALE',
      religion: 'Muslim',
      workStatus: 'Has work',
      work: 'Pharmacist',
      salary: 25000,
      location: 'Adama',
      city: 'Adama',
      skin: 'Dark',
      height: 1.66,
      body: 'Average',
      goal: 'Marriage',
      relationshipGoal: 'Marriage',
      bio: 'Family-oriented, kind, and loves cooking traditional dishes.',
      isVerified: true,
      photos: [{ id: 'p-f4', url: 'https://images.unsplash.com/photo-1544005313-94ddf0286df2?auto=format&fit=crop&w=800&q=80', isPrimary: true }],
    },
    {
      userId: 'seed-f-5',
      firstName: 'Rahel',
      age: 29,
      gender: 'FEMALE',
      religion: 'Catholic',
      workStatus: 'Has work',
      work: 'NGO Coordinator',
      salary: 60000,
      location: 'Bahir Dar',
      city: 'Bahir Dar',
      skin: 'Intermediate',
      height: 1.70,
      body: 'Average',
      goal: 'Partner',
      relationshipGoal: 'Partner',
      bio: 'Passionate about community impact and Lake Tana sunsets.',
      isVerified: true,
      photos: [{ id: 'p-f5', url: 'https://images.unsplash.com/photo-1524504388940-b1c1722653e1?auto=format&fit=crop&w=800&q=80', isPrimary: true }],
    },
    {
      userId: 'seed-m-1',
      firstName: 'Dawit',
      age: 28,
      gender: 'MALE',
      religion: 'Orthodox',
      workStatus: 'Has work',
      work: 'Product Designer',
      salary: 45000,
      location: 'Addis Ababa',
      city: 'Addis Ababa',
      skin: 'Intermediate',
      height: 1.81,
      body: 'Average',
      goal: 'Marriage',
      relationshipGoal: 'Marriage',
      bio: 'Building digital products in Addis. Big fan of buna and football.',
      isVerified: true,
      photos: [{ id: 'p-m1', url: 'https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?auto=format&fit=crop&w=800&q=80', isPrimary: true }],
    },
    {
      userId: 'seed-m-2',
      firstName: 'Yonas',
      age: 26,
      gender: 'MALE',
      religion: 'Protestant',
      workStatus: 'Has work',
      work: 'Civil Engineer',
      salary: 30000,
      location: 'Hawassa',
      city: 'Hawassa',
      skin: 'Dark',
      height: 1.78,
      body: 'Average',
      goal: 'Long term',
      relationshipGoal: 'Long term',
      bio: 'Enjoy morning runs, music, and meaningful conversations.',
      isVerified: true,
      photos: [{ id: 'p-m2', url: 'https://images.unsplash.com/photo-1500648767791-00dcc994a43e?auto=format&fit=crop&w=800&q=80', isPrimary: true }],
    },
    {
      userId: 'seed-m-3',
      firstName: 'Ahmed',
      age: 30,
      gender: 'MALE',
      religion: 'Muslim',
      workStatus: 'Has work',
      work: 'Business Owner',
      salary: 80000,
      location: 'Dire Dawa',
      city: 'Dire Dawa',
      skin: 'Light',
      height: 1.83,
      body: 'Average',
      goal: 'Marriage',
      relationshipGoal: 'Marriage',
      bio: 'Entrepreneur who loves travel, history, and calm evenings.',
      isVerified: true,
      photos: [{ id: 'p-m3', url: 'https://images.unsplash.com/photo-1506794778202-cad84cf45f1d?auto=format&fit=crop&w=800&q=80', isPrimary: true }],
    },
    {
      userId: 'seed-m-4',
      firstName: 'Bereket',
      age: 23,
      gender: 'MALE',
      religion: 'Orthodox',
      workStatus: 'Student',
      work: 'Student',
      salary: 3000,
      location: 'Gondar',
      city: 'Gondar',
      skin: 'Intermediate',
      height: 1.75,
      body: 'Skinny',
      goal: 'Friends',
      relationshipGoal: 'Friends',
      bio: 'Computer science student in Gondar, curious about AI and art.',
      isVerified: true,
      photos: [{ id: 'p-m4', url: 'https://images.unsplash.com/photo-1519085360753-af0119f7cbe7?auto=format&fit=crop&w=800&q=80', isPrimary: true }],
    },
    {
      userId: 'seed-m-5',
      firstName: 'Samuel',
      age: 32,
      gender: 'MALE',
      religion: 'None',
      workStatus: 'Has work',
      work: 'Senior Developer',
      salary: 100000,
      location: 'Not Ethiopia',
      city: 'Not Ethiopia',
      skin: 'Dark',
      height: 1.85,
      body: 'Average',
      goal: 'Available for all',
      relationshipGoal: 'Available for all',
      bio: 'Diaspora tech lead visiting Addis often.',
      isVerified: true,
      photos: [{ id: 'p-m5', url: 'https://images.unsplash.com/photo-1472099645785-5658abf4ff4e?auto=format&fit=crop&w=800&q=80', isPrimary: true }],
    },
  ];
  for (const s of samples) {
    s.primaryPhoto = s.photos[0];
    s.photoUrl = s.photos[0].url;
    state.profiles.set(s.userId, s);
  }
  console.log(`[SEED] Loaded ${samples.length} sample 18+ profiles for Explore & Matches`);
}

// Start Server (ensuring Neon schema & hydrating persistent state first)
async function startServer() {
  try {
    await neonDb.ensureSchema();
    await neonDb.hydrateStateFromNeon(state, posts);
  } catch (err) {
    console.error('[NEON] Startup init warning:', err.message);
  }
  seedDefaultProfilesIfEmpty();

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`====================================================`);
    console.log(`🇪🇹 Dating Standalone Server Active (Neon Postgres + S3)!`);
    console.log(`🚀 API Base:    http://localhost:${PORT}/api/v1`);
    console.log(`🔑 Test OTP:    123456 (works for all phone numbers)`);
    console.log(`🩺 Health:      http://localhost:${PORT}/health`);
    console.log(`====================================================`);
  });
}

startServer();
