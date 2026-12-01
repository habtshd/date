/**
 * standalone-server.js — Minimal backend strictly matching the Agar dating bot flowchart.
 *
 * Routes:
 *   GET  /health
 *   POST /api/v1/users/sync
 *   GET  /api/v1/users/me
 *   POST /api/v1/verify
 *   PUT  /api/v1/profile
 *   PUT  /api/v1/preferences
 *   POST /api/v1/terms/accept
 *   GET  /api/v1/explore
 *   GET  /api/v1/matches
 */
'use strict';

const path = require('path');
require('dotenv').config({ path: path.resolve(__dirname, '../.env.local') });
require('dotenv').config({ path: path.resolve(__dirname, '.env') });

const express = require('express');
const cors = require('cors');
const neonDb = require('./neon-db');

const app = express();
const PORT = process.env.PORT || 3001;

app.use(cors({ origin: '*' }));
app.use(express.json({ limit: '20mb' }));

const MIN_AGE = 18;
const TOP_LIMIT = 5;
const ETHIOPIAN_CITIES = new Set([
  'addis ababa',
  'adama',
  'bahir dar',
  'gondar',
  'jimma',
  'hawassa',
  'harar',
  'dire dawa',
  'tigray',
  'all ethiopia',
]);

const state = {
  users: new Map(),
};

function norm(val) {
  return String(val || '').trim().toLowerCase();
}

function asInt(val) {
  if (val === null || val === undefined || val === '') return null;
  const n = Number(val);
  return Number.isFinite(n) ? Math.trunc(n) : null;
}

function asFloat(val) {
  if (val === null || val === undefined || val === '') return null;
  const n = Number(val);
  return Number.isFinite(n) ? n : null;
}

function resolveUserId(req) {
  const auth = String(req.headers.authorization || '').replace(/^Bearer\s+/i, '').trim();
  if (auth) return auth.replace(/^token-/, '');
  const tg = req.headers['x-telegram-id'] || req.body?.telegramId;
  if (tg) return `tg-${tg}`;
  return '';
}

function getOrCreateUser(userId, telegramId = null) {
  let u = state.users.get(userId);
  if (!u) {
    u = {
      userId,
      telegramId: telegramId ? String(telegramId) : null,
      language: 'en',
      state: 'new', // 'new' | 'verified' | 'profile_complete'
      isVerified: false,
      termsAccepted: false,
      photoFileId: '',
      photoStorageKey: '',
      photoUrl: '',
      profile: {},
      preferences: {
        age: '',
        physical: [],
        work_and_money: [],
        location: [],
        relationship_goal: [],
        religion: [],
        sensitive_enabled: false,
        sensitive: [],
      },
    };
    state.users.set(userId, u);
  } else if (telegramId && !u.telegramId) {
    u.telegramId = String(telegramId);
  }
  return u;
}

function sanitizeProfile(user, viewerIsVerified) {
  const p = user.profile || {};
  return {
    user_id: user.userId,
    telegram_id: user.telegramId ? Number(user.telegramId) || user.telegramId : null,
    name: p.name || 'Member',
    age: asInt(p.age),
    gender: p.gender || '',
    religion: p.religion || '',
    work_status: p.work_status || '',
    work: p.work || '',
    salary: asInt(p.salary),
    location: p.location || '',
    skin: p.skin || '',
    height: asFloat(p.height),
    body: p.body || '',
    goal: p.goal || '',
    bio: p.bio || '',
    is_verified: Boolean(user.isVerified),
    photos_locked: !viewerIsVerified,
    photo_file_id: viewerIsVerified ? user.photoFileId || '' : '',
    photo_url: viewerIsVerified ? user.photoUrl || '' : '',
    // Private sensitive fields are NEVER included on profiles.
  };
}

function matchCandidate(viewerProfile, prefs, candidateUser) {
  const cand = candidateUser.profile || {};
  const candAge = asInt(cand.age);
  if (candAge === null || candAge < MIN_AGE) {
    return { matched: false, score: 0 };
  }

  // Opposite gender when both specify Male/Female
  const vGender = norm(viewerProfile.gender);
  const cGender = norm(cand.gender);
  if ((vGender === 'male' || vGender === 'female') && (cGender === 'male' || cGender === 'female') && vGender === cGender) {
    return { matched: false, score: 0 };
  }

  let score = 0;

  // 1. Age (pick one: Above my age, Under my age, Any) — Always 18+
  const prefAge = norm(prefs.age);
  const viewerAge = asInt(viewerProfile.age);
  if (prefAge && prefAge !== 'any' && viewerAge !== null) {
    if (prefAge === 'above my age') {
      if (!(candAge > viewerAge)) return { matched: false, score: 0 };
      score += 1;
    } else if (prefAge === 'under my age') {
      if (!(candAge >= MIN_AGE && candAge < viewerAge)) return { matched: false, score: 0 };
      score += 1;
    }
  }

  // 2. Physical (pick many — OR within type)
  const phys = Array.isArray(prefs.physical) ? prefs.physical : [];
  if (phys.length > 0) {
    const vh = asFloat(viewerProfile.height);
    const ch = asFloat(cand.height);
    const cSkin = norm(cand.skin);
    const cBody = norm(cand.body);
    let hits = 0;
    for (const opt of phys) {
      const o = norm(opt);
      if (o === 'taller than me' && vh !== null && ch !== null && ch > vh) hits += 1;
      else if (o === 'shorter than me' && vh !== null && ch !== null && ch < vh) hits += 1;
      else if (['dark', 'light', 'intermediate', 'white'].includes(o) && cSkin === o) hits += 1;
      else if (['fat', 'skinny'].includes(o) && cBody === o) hits += 1;
    }
    if (hits === 0) return { matched: false, score: 0 };
    score += hits;
  }

  // 3. Work and money (pick many — OR within type)
  const wm = Array.isArray(prefs.work_and_money) ? prefs.work_and_money : [];
  if (wm.length > 0) {
    const cws = norm(cand.work_status);
    const cw = norm(cand.work);
    const vs = asInt(viewerProfile.salary);
    const cs = asInt(cand.salary);
    const isStudent = cws === 'student' || cw === 'student';
    const isNoWork = cws === 'no work' || cw === 'no work';
    const hasWork = cws === 'has work' || (Boolean(cw) && !isStudent && !isNoWork);

    let hits = 0;
    for (const opt of wm) {
      const o = norm(opt);
      if (o === 'has work' && hasWork) hits += 1;
      else if (o === 'no work' && isNoWork) hits += 1;
      else if (o === 'student' && isStudent) hits += 1;
      else if (o === 'above my salary' && vs !== null && cs !== null && cs > vs) hits += 1;
      else if (o === 'below my salary' && vs !== null && cs !== null && cs < vs) hits += 1;
    }
    if (hits === 0) return { matched: false, score: 0 };
    score += hits;
  }

  // 4. Location (pick many — OR within type)
  const locs = Array.isArray(prefs.location) ? prefs.location : [];
  if (locs.length > 0) {
    const cLoc = norm(cand.location);
    if (!cLoc) return { matched: false, score: 0 };
    let hits = 0;
    for (const opt of locs) {
      const o = norm(opt);
      if (o === 'all ethiopia') {
        if (ETHIOPIAN_CITIES.has(cLoc)) hits += 1;
      } else if (o === 'not ethiopia') {
        if (cLoc === 'not ethiopia' || cLoc === 'abroad') hits += 1;
      } else if (cLoc === o || cLoc === 'all ethiopia') {
        hits += 1;
      }
    }
    if (hits === 0) return { matched: false, score: 0 };
    score += hits;
  }

  // 5. Relationship goal (pick many — OR within type)
  const goals = Array.isArray(prefs.relationship_goal) ? prefs.relationship_goal : [];
  if (goals.length > 0) {
    const cGoal = norm(cand.goal);
    if (!cGoal) return { matched: false, score: 0 };
    let hits = 0;
    for (const opt of goals) {
      const o = norm(opt);
      if (o === 'available for all' || o === 'all' || cGoal === 'available for all' || cGoal === 'all') {
        hits += 1;
      } else if (cGoal === o) {
        hits += 1;
      }
    }
    if (hits === 0) return { matched: false, score: 0 };
    score += hits;
  }

  // 6. Religion (pick many — OR within type)
  const rels = Array.isArray(prefs.religion) ? prefs.religion : [];
  if (rels.length > 0) {
    const cRel = norm(cand.religion);
    if (!cRel) return { matched: false, score: 0 };
    const hits = rels.filter((opt) => norm(opt) === cRel).length;
    if (hits === 0) return { matched: false, score: 0 };
    score += hits;
  }

  // 7. Sensitive (optional, off by default — private, OR within type)
  const sensEnabled = Boolean(prefs.sensitive_enabled);
  const sens = Array.isArray(prefs.sensitive) ? prefs.sensitive : [];
  if (sensEnabled && sens.length > 0) {
    const cSens = norm(cand.sensitive_status);
    if (!cSens) return { matched: false, score: 0 };
    const hits = sens.filter((opt) => norm(opt) === cSens).length;
    if (hits === 0) return { matched: false, score: 0 };
    score += hits;
  }

  if (candidateUser.isVerified) score += 1;
  return { matched: true, score };
}

function findTopMatches(viewerUser, limit = TOP_LIMIT) {
  const viewerProfile = viewerUser.profile || {};
  const prefs = viewerUser.preferences || {};
  const scored = [];

  for (const cand of state.users.values()) {
    if (cand.userId === viewerUser.userId) continue;
    const res = matchCandidate(viewerProfile, prefs, cand);
    if (res.matched) {
      scored.push({ score: res.score, user: cand });
    }
  }

  scored.sort((a, b) => {
    if (b.score !== a.score) return b.score - a.score;
    return Number(b.user.isVerified) - Number(a.user.isVerified);
  });

  return scored.slice(0, limit).map((item) => sanitizeProfile(item.user, Boolean(viewerUser.isVerified)));
}

// ─── Routes ──────────────────────────────────────────────────────────────────

app.get('/health', async (req, res) => {
  const neon = await neonDb.checkNeonHealth();
  res.json({ status: 'ok', timestamp: new Date().toISOString(), neon });
});

app.post('/api/v1/users/sync', async (req, res) => {
  const userId = resolveUserId(req) || req.body?.userId;
  if (!userId) return res.status(400).json({ success: false, message: 'userId required' });

  const u = getOrCreateUser(userId, req.body?.telegramId);
  if (req.body?.language) u.language = String(req.body.language);
  if (['new', 'verified', 'profile_complete'].includes(req.body?.state)) {
    u.state = req.body.state;
  }
  if (typeof req.body?.isVerified === 'boolean') u.isVerified = req.body.isVerified;
  if (typeof req.body?.termsAccepted === 'boolean') u.termsAccepted = req.body.termsAccepted;

  await neonDb.upsertAgarUser(u).catch((err) => console.error('[NEON] sync error:', err.message));
  res.json({ success: true, user: u });
});

app.get('/api/v1/users/me', (req, res) => {
  const userId = resolveUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });
  const u = getOrCreateUser(userId);
  res.json({
    success: true,
    user: {
      userId: u.userId,
      language: u.language,
      state: u.state,
      isVerified: u.isVerified,
      termsAccepted: u.termsAccepted,
      profile: sanitizeProfile(u, true),
      preferences: u.preferences,
    },
  });
});

app.post('/api/v1/verify', async (req, res) => {
  const userId = resolveUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });

  const u = getOrCreateUser(userId, req.body?.telegramId);
  const { base64Data = '', photoFileId = '', mimeType = 'image/jpeg' } = req.body || {};

  if (photoFileId) u.photoFileId = String(photoFileId);

  if (base64Data && typeof base64Data === 'string') {
    const cleaned = base64Data.replace(/^data:image\/\w+;base64,/, '');
    const buf = Buffer.from(cleaned, 'base64');
    if (buf.length > 0) {
      const ext = String(mimeType).includes('png') ? 'png' : 'jpg';
      const key = `verify/${userId}/${Date.now()}.${ext}`;
      const uploadedUrl = await neonDb.uploadBufferToS3(key, buf, mimeType).catch(() => '');
      if (uploadedUrl) {
        u.photoStorageKey = key;
        u.photoUrl = uploadedUrl;
      }
    }
  }

  u.isVerified = true;
  if (u.state === 'new') u.state = 'verified';

  await neonDb.upsertAgarUser(u).catch((err) => console.error('[NEON] verify error:', err.message));
  res.json({
    success: true,
    isVerified: true,
    state: u.state,
    photoUrl: u.photoUrl,
  });
});

app.put('/api/v1/profile', async (req, res) => {
  const userId = resolveUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });

  const incoming = req.body?.profile || {};
  const incomingAge = asInt(incoming.age);
  if (incomingAge !== null && incomingAge < MIN_AGE) {
    return res.status(400).json({
      success: false,
      error: 'AGE_UNDER_18',
      message: '18+ only: hard age check failed.',
    });
  }

  const u = getOrCreateUser(userId, req.body?.telegramId);
  u.profile = { ...u.profile, ...incoming };
  if (['new', 'verified', 'profile_complete'].includes(req.body?.state)) {
    u.state = req.body.state;
  }
  if (typeof req.body?.termsAccepted === 'boolean') {
    u.termsAccepted = req.body.termsAccepted;
  }

  await neonDb.upsertAgarUser(u).catch((err) => console.error('[NEON] profile error:', err.message));
  res.json({ success: true, profile: sanitizeProfile(u, true) });
});

app.put('/api/v1/preferences', async (req, res) => {
  const userId = resolveUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });

  const u = getOrCreateUser(userId, req.body?.telegramId);
  const incoming = req.body?.preferences || {};
  u.preferences = {
    age: '',
    physical: [],
    work_and_money: [],
    location: [],
    relationship_goal: [],
    religion: [],
    sensitive_enabled: false,
    sensitive: [],
    ...u.preferences,
    ...incoming,
  };

  await neonDb.upsertAgarUser(u).catch((err) => console.error('[NEON] prefs error:', err.message));
  res.json({ success: true, preferences: u.preferences });
});

app.post('/api/v1/terms/accept', async (req, res) => {
  const userId = resolveUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });

  const u = getOrCreateUser(userId, req.body?.telegramId);
  u.termsAccepted = true;
  await neonDb.upsertAgarUser(u).catch((err) => console.error('[NEON] terms error:', err.message));
  res.json({ success: true, termsAccepted: true });
});

app.get('/api/v1/explore', (req, res) => {
  const userId = resolveUserId(req);
  const viewer = userId ? state.users.get(userId) : null;
  const viewerIsVerified = Boolean(viewer?.isVerified);
  const limitRaw = asInt(req.query?.limit);

  let eligible = Array.from(state.users.values()).filter((u) => {
    if (userId && u.userId === userId) return false;
    const age = asInt(u.profile?.age);
    return age !== null && age >= MIN_AGE;
  });

  eligible.sort((a, b) => Number(b.isVerified) - Number(a.isVerified));
  if (limitRaw !== null && limitRaw > 0) {
    eligible = eligible.slice(0, limitRaw);
  }

  const profiles = eligible.map((u) => sanitizeProfile(u, viewerIsVerified));
  res.json({ success: true, profiles });
});

app.get('/api/v1/matches', (req, res) => {
  const userId = resolveUserId(req);
  if (!userId) return res.status(401).json({ success: false, message: 'Unauthorized' });
  const viewer = getOrCreateUser(userId);
  const limit = Math.min(TOP_LIMIT, Math.max(1, asInt(req.query?.limit) || TOP_LIMIT));
  const matches = findTopMatches(viewer, limit);
  res.json({ success: true, matches });
});

async function startServer() {
  try {
    await neonDb.ensureSchema();
    await neonDb.hydrateAgarUsers(state.users);
  } catch (err) {
    console.error('[NEON] Startup warning:', err.message);
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`Agar Backend Active on http://localhost:${PORT}/api/v1`);
  });
}

if (require.main === module) {
  startServer();
}

module.exports = {
  app,
  state,
  matchCandidate,
  findTopMatches,
  sanitizeProfile,
};
