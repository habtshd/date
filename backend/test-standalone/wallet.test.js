// Tests for standalone-server.js: wallet coins, interest cost, top-ups, Agar game earnings.
// Runs without installing anything: the server's dependencies are replaced with stubs.
//   node test-standalone/wallet.test.js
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
function initDataFor(tgId) {
  const params = new URLSearchParams({ auth_date: String(Math.floor(Date.now() / 1000)), user: JSON.stringify({ id: Number(tgId), first_name: 'T' }) });
  const check = Array.from(params.entries()).map(([k, v]) => `${k}=${v}`).sort().join('\n');
  const secret = crypto.createHmac('sha256', 'WebAppData').update(process.env.TELEGRAM_BOT_TOKEN).digest();
  params.set('hash', crypto.createHmac('sha256', secret).update(check).digest('hex'));
  return params.toString();
}
function oldRound(userId, kind, secondsAgo) {
  const startedAt = Date.now() - secondsAgo * 1000;
  const nonce = crypto.randomBytes(8).toString('hex');
  const sig = crypto.createHmac('sha256', 'testsecret').update(`game|${userId}|${kind}|${startedAt}|${nonce}`).digest('base64url');
  return `${kind}.${startedAt}.${nonce}.${sig}`;
}
const tgOf = (id) => state.users.get(id).telegramId;
const coins = (id) => state.users.get(id).coins;
const sendInterest = (from, to) => call('POST', '/api/v1/connections/request/:targetUserId', { params: { targetUserId: to }, user: from });

const tests = [];
const test = (name, fn) => tests.push({ name, fn });

test('new members start with 0 coins', async () => {
  const a = member({ coins: undefined });
  const r = await call('GET', '/api/v1/wallet', { user: a });
  assert.strictEqual(r.body.wallet.balance, 0);
  assert.strictEqual(r.body.wallet.interestCost, 10);
});

test('sending interest with too few coins -> 402 INSUFFICIENT_COINS, nothing created', async () => {
  const a = member({ coins: 9 });
  const b = member();
  const before = state.connectionRequests.size;
  const r = await sendInterest(a, b);
  assert.strictEqual(r.status, 402);
  assert.strictEqual(r.body.error, 'INSUFFICIENT_COINS');
  assert.strictEqual(r.body.needed, 10);
  assert.strictEqual(state.connectionRequests.size, before);
  assert.strictEqual(coins(a), 9);
});

test('sending interest takes 10 coins and logs it; a repeat tap is free', async () => {
  const a = member({ coins: 25 });
  const b = member();
  const r = await sendInterest(a, b);
  assert.strictEqual(r.status, 200);
  assert.strictEqual(coins(a), 15);
  const again = await sendInterest(a, b);
  assert.strictEqual(again.body.alreadyPending, true);
  assert.strictEqual(coins(a), 15);
  const log = state.walletTx.get(a);
  assert.strictEqual(log[log.length - 1].type, 'INTEREST');
  assert.strictEqual(log[log.length - 1].delta, -10);
});

test('top-up: 50 ETB -> 100 coins, 100 ETB -> 220 coins, other amounts refused', async () => {
  const a = member();
  let r = await call('POST', '/api/v1/wallet/topup', { user: a, body: { reference: 'FT111', amountEtb: 50 } });
  assert.strictEqual(r.body.added, 100);
  r = await call('POST', '/api/v1/wallet/topup', { user: a, body: { reference: 'FT222', amountEtb: 100 } });
  assert.strictEqual(r.body.added, 220);
  assert.strictEqual(coins(a), 320);
  r = await call('POST', '/api/v1/wallet/topup', { user: a, body: { reference: 'FT333', amountEtb: 75 } });
  assert.strictEqual(r.body.error, 'INVALID_PACKAGE');
});

test('top-up: the same receipt can only be used once (also not for a connection)', async () => {
  const a = member();
  const b = member();
  await call('POST', '/api/v1/wallet/topup', { user: a, body: { reference: 'FT-999', amountEtb: 50 } });
  const r = await call('POST', '/api/v1/wallet/topup', { user: b, body: { reference: 'ft999', amountEtb: 50 } });
  assert.strictEqual(r.status, 409);
  state.connectionRequests.set('cr-w', { id: 'cr-w', reference: 'CR-W', senderId: b, receiverId: a, status: 'ACCEPTED' });
  const pay = await call('POST', '/api/v1/connections/:id/pay', { params: { id: 'cr-w' }, user: b, body: { reference: 'FT999' } });
  assert.strictEqual(pay.status, 409);
});

test('top-up is bot-only', async () => {
  const a = member();
  const r = await call('POST', '/api/v1/wallet/topup', { user: a, bot: false, body: { reference: 'FT444', amountEtb: 50 } });
  assert.strictEqual(r.status, 403);
  assert.strictEqual(coins(a), 0);
});

test('game earn: needs signed Telegram data and a server round of minimum length', async () => {
  const a = member();
  let r = await call('POST', '/api/v1/games/agar/earn', { body: { initData: 'user=%7B%22id%22%3A1%7D&hash=x', round: oldRound(a, 'cards', 30) } });
  assert.strictEqual(r.status, 401);
  r = await call('POST', '/api/v1/games/agar/earn', { body: { initData: initDataFor(tgOf(a)), round: oldRound(a, 'cards', 2) } });
  assert.strictEqual(r.body.error, 'ROUND_TIME');
  r = await call('POST', '/api/v1/games/agar/earn', { body: { initData: initDataFor(tgOf(a)), round: 'cards.1.2.forged' } });
  assert.strictEqual(r.body.error, 'BAD_ROUND');
  const round = oldRound(a, 'cards', 30);
  r = await call('POST', '/api/v1/games/agar/earn', { body: { initData: initDataFor(tgOf(a)), round } });
  assert.strictEqual(r.body.earned, 2);
  r = await call('POST', '/api/v1/games/agar/earn', { body: { initData: initDataFor(tgOf(a)), round } });
  assert.strictEqual(r.body.error, 'ROUND_USED');
  assert.strictEqual(coins(a), 2);
});

test('game earn stops at 10 coins a day', async () => {
  const a = member();
  let total = 0;
  for (let i = 0; i < 6; i += 1) {
    const r = await call('POST', '/api/v1/games/agar/earn', { body: { initData: initDataFor(tgOf(a)), round: oldRound(a, 'coffee', 30) } });
    total += r.body.earned;
  }
  assert.strictEqual(total, 10);
  assert.strictEqual(coins(a), 10);
});

test('game earn supports house rounds (male game) with 20s minimum and 3 coins', async () => {
  const m = member({ faydaProfile: { gender: 'MALE' } });
  let r = await call('POST', '/api/v1/games/agar/start', { body: { initData: initDataFor(tgOf(m)), kind: 'house' } });
  assert.strictEqual(r.status, 200);
  assert.ok(r.body.round.startsWith('house.'));
  r = await call('POST', '/api/v1/games/agar/earn', { body: { initData: initDataFor(tgOf(m)), round: oldRound(m, 'house', 5) } });
  assert.strictEqual(r.body.error, 'ROUND_TIME');
  r = await call('POST', '/api/v1/games/agar/earn', { body: { initData: initDataFor(tgOf(m)), round: oldRound(m, 'house', 30) } });
  assert.strictEqual(r.body.earned, 3);
  assert.strictEqual(coins(m), 3);
});

test('3d game progress: only valid level strings, merged, never lowered', async () => {
  const a = member();
  let r = await call('POST', '/api/v1/games/agar/progress', { body: { initData: initDataFor(tgOf(a)), mode: 'coffee', progress: '331' } });
  assert.deepStrictEqual(r.body.levels, { coffee: '331' });
  r = await call('POST', '/api/v1/games/agar/progress', { body: { initData: initDataFor(tgOf(a)), mode: 'coffee', progress: '123' } });
  assert.strictEqual(r.body.levels.coffee, '333', 'stars merge upward and never drop');
  r = await call('POST', '/api/v1/games/agar/progress', { body: { initData: initDataFor(tgOf(a)), mode: 'house', progress: '3x9' } });
  assert.strictEqual(r.body.levels.house, '', 'anything but 1-3 digits is dropped');
  assert.strictEqual(r.body.levels.coffee, '333');
  r = await call('POST', '/api/v1/games/agar/progress', { body: { initData: initDataFor(tgOf(a)), mode: 'evil', progress: '3' } });
  assert.strictEqual(r.status, 400);
  r = await call('POST', '/api/v1/games/agar/progress', { body: { initData: 'forged', mode: 'coffee', progress: '3' } });
  assert.strictEqual(r.status, 401);
  r = await call('POST', '/api/v1/games/agar/session', { body: { initData: initDataFor(tgOf(a)) } });
  assert.strictEqual(r.body.levels.coffee, '333', 'the session hands the saved levels back');
  assert.strictEqual(r.body.player.connected, false, 'no connection yet, so coffee stays outside');
});

test('3d rounds pay coins after 25 seconds', async () => {
  const a = member();
  let r = await call('POST', '/api/v1/games/agar/start', { body: { initData: initDataFor(tgOf(a)), kind: 'coffee3d' } });
  assert.ok(r.body.round.startsWith('coffee3d.'));
  r = await call('POST', '/api/v1/games/agar/earn', { body: { initData: initDataFor(tgOf(a)), round: oldRound(a, 'house3d', 10) } });
  assert.strictEqual(r.body.error, 'ROUND_TIME');
  r = await call('POST', '/api/v1/games/agar/earn', { body: { initData: initDataFor(tgOf(a)), round: oldRound(a, 'house3d', 40) } });
  assert.strictEqual(r.body.earned, 3);
});

test('game matches: opposite gender only, with match %', async () => {
  const man = member({ faydaProfile: { gender: 'MALE' } });
  const woman = member({ faydaProfile: { gender: 'FEMALE' } });
  const otherMan = member({ faydaProfile: { gender: 'MALE' } });
  state.profiles.set(man, { userId: man, firstName: 'Abebe', age: 28, gender: 'MALE' });
  state.profiles.set(woman, { userId: woman, firstName: 'Sara', age: 26, gender: 'FEMALE', city: 'Adama' });
  state.profiles.set(otherMan, { userId: otherMan, firstName: 'Kebede', age: 30, gender: 'MALE' });
  const answers = { q1: 'a', q2: 'b', q3: 'a', q4: 'a' };
  for (const id of [man, otherMan]) await call('POST', '/api/v1/games/agar/answers', { body: { initData: initDataFor(tgOf(id)), answers } });
  await call('POST', '/api/v1/games/agar/answers', { body: { initData: initDataFor(tgOf(woman)), answers: { ...answers, q4: 'b', bad$: 'a' } } });
  assert.deepStrictEqual(Object.keys(state.gameAnswers.get(woman)).sort(), ['q1', 'q2', 'q3', 'q4']);
  const r = await call('POST', '/api/v1/games/agar/matches', { body: { initData: initDataFor(tgOf(man)) } });
  assert.strictEqual(r.body.matches.length, 1);
  assert.strictEqual(r.body.matches[0].name, 'Sara');
  assert.strictEqual(r.body.matches[0].percent, 75);
  assert.strictEqual(r.body.matches[0].userId, undefined);
  const s = await call('POST', '/api/v1/games/agar/session', { body: { initData: initDataFor(tgOf(woman)) } });
  assert.strictEqual(s.body.player.gender, 'FEMALE');
  assert.strictEqual(s.body.player.seeking, 'MALE');
});

test('/users/me shows coins', async () => {
  const a = member({ coins: 42 });
  const r = await call('GET', '/api/v1/users/me', { user: a });
  assert.strictEqual(r.body.coins, 42);
});

(async () => {
  let failed = 0;
  for (const t of tests) {
    try {
      await t.fn();
      realLog(`ok   ${t.name}`);
    } catch (err) {
      failed += 1;
      realLog(`FAIL ${t.name}\n     ${err.stack.split('\n').slice(0, 3).join('\n     ')}`);
    }
  }
  realLog(`\n${tests.length - failed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
