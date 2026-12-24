// Tests for the critical fixes: ID review, private data, Telegram IDs, account deletion, OTP limits.
//   node test-standalone/critical-fixes.test.js
'use strict';
const Module = require('module');
const path = require('path');
const assert = require('assert');

process.env.BOT_API_SECRET = 'botsecret';
process.env.AUTH_TOKEN_SECRET = 'testsecret';
process.env.DATABASE_URL = '';
process.env.LOCAL_DB_PATH = path.join(require('os').tmpdir(), `agar-test-${process.pid}.json`); // never the real data
process.env.CREDIT_GRACE_HOURS = '24';
process.env.CREDIT_MODE = 'automatic';
process.env.REPORT_CANCELS_CREDIT = 'true';
process.env.REPORT_WINDOW_MINUTES = '30';
process.env.TELEGRAM_BOT_TOKEN = '123456:TEST';
global.fetch = async () => ({ ok: true, json: async () => ({ ok: true }) });

// ── Stub modules ────────────────────────────────────────────────────────────
const routes = [];
const middleware = [];
function fakeExpress() {
  const app = {};
  for (const m of ['get', 'post', 'put', 'patch', 'delete', 'all']) {
    app[m] = (p, ...h) => (Array.isArray(p) ? p : [p]).forEach((pp) => routes.push({ m: m.toUpperCase(), p: pp, h }));
  }
  app.use = (...a) => {
    const p = typeof a[0] === 'string' ? a.shift() : '';
    a.forEach((f) => middleware.push({ p, f }));
  };
  app.listen = (port, host, cb) => (cb && cb(), {});
  return app;
}
for (const k of ['json', 'urlencoded', 'raw']) fakeExpress[k] = () => (q, s, n) => n();
fakeExpress.static = () => (q, s, n) => n();
fakeExpress.Router = fakeExpress;
class Stub {}
const stubs = {
  express: fakeExpress,
  cors: () => (q, s, n) => n(),
  dotenv: { config() {} },
  pg: { Pool: class { query() { return Promise.resolve({ rows: [] }); } on() {} } },
  '@aws-sdk/client-s3': new Proxy({}, { get: () => Stub }),
  '@aws-sdk/s3-request-presigner': { getSignedUrl: async () => '' },
};
const realLoad = Module._load;
Module._load = function (request, parent, isMain) {
  if (Object.prototype.hasOwnProperty.call(stubs, request)) return stubs[request];
  return realLoad.call(this, request, parent, isMain);
};
const realLog = console.log;
console.log = () => {};
console.warn = () => {};
const { state, processConnectionCredits, signUserToken } = require(path.join(__dirname, '..', 'standalone-server.js'));

// ── Helpers ─────────────────────────────────────────────────────────────────
async function call(method, routePath, { params = {}, body = {}, user, bot = true } = {}) {
  const r = routes.find((x) => x.m === method && x.p === routePath);
  if (!r) throw new Error(`no route ${method} ${routePath}`);
  const headers = {};
  if (user) headers.authorization = `Bearer ${signUserToken(user)}`;
  if (bot) headers['x-bot-secret'] = 'botsecret';
  const req = { method, url: routePath, originalUrl: routePath, path: routePath, params, body, headers, query: {}, ip: '1.1.1.1', socket: {} };
  const out = { status: 200, body: null };
  const res = {
    status(c) { out.status = c; return res; },
    json(b) { out.body = b; return res; },
    send(b) { out.body = b; return res; },
    set() { return res; },
  };
  for (const { p, f } of middleware) {
    if (p && !routePath.startsWith(p)) continue;
    if (f.length === 3) {
      let next = false;
      await f(req, res, () => { next = true; });
      if (!next) return out;
    }
  }
  for (const fn of r.h) await fn(req, res, () => {});
  return out;
}

const crypto = require('crypto');

let n = 0;
function member(extra = {}) {
  n += 1;
  const id = `w${n}`;
  state.users.set(id, { id, phoneNumber: `+25991000${n}`, isVerified: true, telegramId: String(9000 + n), coins: 0, ...extra });
  return id;
}

const tests = [];
const test = (name, fn) => tests.push({ name, fn });
const ADMIN = 'admin:standalone';
const dump = (v) => JSON.stringify(v);
const card = (user, fan, extra = {}) =>
  call('POST', '/api/v1/verification/start', {
    user,
    body: { provider: 'FAYDA', faydaIdNumber: fan, cardFileId: 'file-1', extractedData: { fullName: 'Abel Kebede Tesfaye', firstName: 'Abel', age: 25, gender: 'MALE', address: 'Woreda 3, Bole, Addis Ababa', dateOfBirth: '1999-01-01', ...extra } },
  });
const decide = (action, userId) => call('POST', `/api/v1/admin/verification/:userId/${action}`, { user: ADMIN, params: { userId } });
function person(extra = {}) {
  const id = `usr-tg-${5550000 + (n += 1)}`;
  const tg = id.slice(7);
  state.users.set(id, { id, telegramId: tg, phoneNumber: `+tg-${tg}`, isVerified: false, coins: 100 });
  return id;
}
function profile(userId, extra = {}) {
  state.profiles.set(userId, { userId, firstName: 'Sara', fullName: 'Sara Alemu Bekele', lastName: 'Bekele', age: 24, gender: 'FEMALE', city: 'Woreda 7, Addis Ababa', address: 'Woreda 7, House 12', faydaIdNumber: '999988887777', dateOfBirth: '2000-02-02', phoneNumber: '+251911000000', ...extra });
}
const SECRETS = ['999988887777', 'Bekele', 'Alemu', '2000-02-02', 'House 12', 'Woreda', '+251911000000'];

test('a new Fayda ID waits for an admin; approval verifies', async () => {
  const a = person();
  const r = await card(a, '123456789012');
  assert.strictEqual(r.body.isVerified, false);
  assert.strictEqual(r.body.reviewPending, true);
  assert.strictEqual(r.body.status, 'PENDING_REVIEW');
  const queue = await call('GET', '/api/v1/admin/verification', { user: ADMIN });
  assert.deepStrictEqual(queue.body.queue.map((q) => q.id), [a]);
  assert.strictEqual(queue.body.queue[0].review.cardFileId, 'file-1');
  const ok = await decide('approve', a);
  assert.strictEqual(ok.status, 200);
  assert.strictEqual(state.users.get(a).isVerified, true);
  assert.strictEqual(state.users.get(a).faydaGender, 'MALE');
  assert.strictEqual((await decide('approve', a)).body.error, 'NOT_WAITING');
});

test('rejection, under-18, duplicate ID and photo-only never verify', async () => {
  const a = person();
  await card(a, '223456789012');
  await decide('reject', a);
  assert.strictEqual(state.users.get(a).isVerified, false);
  assert.strictEqual(state.users.get(a).verificationStatus, 'REJECTED');
  const young = await card(person(), '323456789012', { dateOfBirth: '2015-01-01' });
  assert.strictEqual(young.body.error, 'UNDERAGE');
  assert.strictEqual((await card(person(), '123456789012')).body.error, 'FAYDA_ALREADY_USED');
  const b = person();
  await call('POST', '/api/v1/verification/start', { user: b, body: { provider: 'PHOTO', photoFileId: 'x' } });
  assert.strictEqual(state.users.get(b).isVerified, false);
});

test('other members never get ID numbers, legal names, birth dates, addresses or phones', async () => {
  const me = person();
  const her = person();
  profile(her);
  profile(me, { gender: 'MALE', firstName: 'Abel' });
  state.users.get(me).isVerified = true;
  const feed = await call('GET', '/api/v1/discovery', { user: me });
  assert.ok(feed.body.profiles.some((p) => p.userId === her));
  await call('POST', '/api/v1/connections/request/:targetUserId', { user: me, params: { targetUserId: her } });
  const sent = await call('GET', '/api/v1/connections/sent', { user: me });
  const incoming = await call('GET', '/api/v1/connections/incoming', { user: her });
  assert.strictEqual(sent.body.requests.length, 1);
  assert.strictEqual(incoming.body.requests.length, 1);
  for (const body of [feed.body, sent.body.requests[0].targetProfile, incoming.body.requests[0].senderProfile]) {
    for (const s of SECRETS) assert.ok(!dump(body).includes(s), `${s} leaked in ${dump(body)}`);
  }
});

test('callers other than the bot see no Telegram IDs; stand-in ids still work; a bio cannot decode one', async () => {
  const me = person();
  const her = person();
  profile(her);
  profile(me, { gender: 'MALE' });
  const feed = await call('GET', '/api/v1/discovery', { user: me, bot: false });
  assert.ok(!dump(feed.body).includes('usr-tg-'), dump(feed.body));
  const standIn = feed.body.profiles.find((p) => p.userId.startsWith('mbr_')).userId;
  state.profiles.get(me).bio = standIn;
  const again = await call('GET', '/api/v1/connections/sent', { user: me, bot: false });
  assert.ok(!dump(again.body).includes('usr-tg-'));
  const blocked = await call('POST', '/api/v1/reports', { user: me, bot: false, body: { reportedUserId: standIn, reason: 'x', details: standIn } });
  assert.ok(blocked.status < 300, dump(blocked.body));
  assert.ok(state.reports.some((x) => x.reportedUserId.startsWith('usr-tg-') && !dump(x.details || '').includes('usr-tg-')), dump(state.reports));
});

test('the leaderboard shows no Telegram ID or username', async () => {
  const neon = require(path.join(__dirname, '..', 'neon-db.js'));
  const real = neon.getGameLeaderboard;
  neon.getGameLeaderboard = async () => [{ playerId: '5551234', playerName: 'Abel (@abel_k)', totalScore: 5 }];
  const r = await call('GET', '/api/v1/games/leaderboard', { bot: false });
  neon.getGameLeaderboard = real;
  assert.ok(!dump(r.body).includes('5551234') && !dump(r.body).includes('abel_k'), dump(r.body));
});

test('deleting an account ends everything, and the old token stops working', async () => {
  const me = person();
  const her = person();
  profile(her);
  profile(me, { gender: 'MALE' });
  state.users.get(me).isVerified = true;
  state.connectionRequests.set('c1', { id: 'c1', senderId: me, receiverId: her, status: 'PAID', paymentReference: 'FT12345ABC', senderPhone: '+251900000001' });
  const post = await call('POST', '/api/v1/posts', { user: me, body: { content: 'hello' } });
  assert.strictEqual(post.status, 201);
  const token = signUserToken(me);
  const r = await call('DELETE', '/api/v1/account', { user: me });
  assert.strictEqual(r.status, 200);
  assert.ok(!state.users.has(me) && !state.profiles.has(me));
  assert.strictEqual(state.connectionRequests.get('c1').status, 'ACCOUNT_DELETED');
  assert.strictEqual(state.connectionRequests.get('c1').senderPhone, null);
  assert.ok(state.usedReceipts.size >= 1);
  const posts = await call('GET', '/api/v1/posts', { user: her });
  assert.strictEqual(posts.body.posts.length, 0);
  const after = await call('POST', '/api/v1/profile', { user: me, body: { firstName: 'Back' } });
  assert.strictEqual(after.status, 401, token);
  assert.ok(!state.users.has(me));
});

test('login codes are limited: sends and wrong guesses', async () => {
  const phone = '+251922000111';
  const send = () => call('POST', '/api/v1/auth/send-otp', { bot: false, body: { phoneNumber: phone } });
  const statuses = [];
  for (let i = 0; i < 4; i += 1) statuses.push((await send()).status);
  assert.strictEqual(statuses[3], 429, statuses.join());
  let last;
  for (let i = 0; i < 11; i += 1) last = await call('POST', '/api/v1/auth/verify-otp', { bot: false, body: { phoneNumber: '+251922000222', code: '000000' } });
  assert.strictEqual(last.status, 429);
});

(async () => {
  let failed = 0;
  for (const t of tests) {
    try {
      await t.fn();
      realLog(`ok - ${t.name}`);
    } catch (err) {
      failed += 1;
      realLog(`FAIL - ${t.name}\n${err.stack}`);
    }
  }
  realLog(`${tests.length - failed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
