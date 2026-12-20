// Tests for standalone-server.js: block after payment, connection credits, pay checks.
// Runs without installing anything: the server's dependencies are replaced with stubs.
//   node test-standalone/credits.test.js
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
delete process.env.TELEGRAM_BOT_TOKEN;
delete process.env.BOT_TOKEN;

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

let n = 0;
function setup({ paidHoursAgo = 1 } = {}) {
  n += 1;
  const payer = `payer${n}`;
  const recv = `recv${n}`;
  for (const id of [payer, recv]) state.users.set(id, { id, phoneNumber: `+2519000000${n}`, isVerified: true, connectionCredits: 0 });
  const id = `cr-${n}`;
  state.connectionRequests.set(id, {
    id, reference: `CR-${n}`, senderId: payer, receiverId: recv, status: 'PAID', amountEtb: 150,
    paidAt: new Date(Date.now() - paidHoursAgo * 3600 * 1000).toISOString(),
  });
  return { payer, recv, id };
}
const block = (by, target) => call('POST', '/api/v1/blocks/:userId', { params: { userId: target }, user: by });
const later = () => processConnectionCredits(Date.now() + 31 * 60 * 1000);
const credits = (id) => state.users.get(id).connectionCredits;

const tests = [];
const test = (name, fn) => tests.push({ name, fn });

// ── Tests ───────────────────────────────────────────────────────────────────
test('receiver blocks within 24h -> credit after the report window', async () => {
  const { payer, recv, id } = setup({ paidHoursAgo: 2 });
  const r = await block(recv, payer);
  assert.strictEqual(r.body.creditPending, true);
  assert.strictEqual(r.body.payerId, payer);
  assert.strictEqual(state.connectionRequests.get(id).status, 'BLOCKED');
  processConnectionCredits(); // window not over yet
  assert.strictEqual(credits(payer), 0);
  later();
  assert.strictEqual(credits(payer), 1);
  assert.strictEqual(state.connectionRequests.get(id).creditOutcome, 'GRANTED');
  later(); // never twice
  assert.strictEqual(credits(payer), 1);
});

test('receiver blocks and reports the payer -> no credit', async () => {
  const { payer, recv, id } = setup();
  await block(recv, payer);
  const rep = await call('POST', '/api/v1/reports', { body: { reportedUserId: payer, reason: 'HARASSMENT' }, user: recv });
  assert.strictEqual(rep.status, 201);
  later();
  assert.strictEqual(credits(payer), 0);
  assert.strictEqual(state.connectionRequests.get(id).creditOutcome, 'CANCELLED_BY_REPORT');
});

test('block after the 24h grace -> no credit', async () => {
  const { payer, recv } = setup({ paidHoursAgo: 25 });
  const r = await block(recv, payer);
  assert.strictEqual(r.body.creditPending, false);
  later();
  assert.strictEqual(credits(payer), 0);
});

test('payer blocks -> no credit', async () => {
  const { payer, recv } = setup();
  const r = await block(payer, recv);
  assert.strictEqual(r.body.creditPending, false);
  later();
  assert.strictEqual(credits(payer), 0);
});

test('pay with useCredit consumes exactly one credit, no receipt needed', async () => {
  const { payer } = setup();
  state.users.get(payer).connectionCredits = 2;
  const other = `other${n}`;
  state.users.set(other, { id: other, phoneNumber: '+251911111111', isVerified: true });
  state.connectionRequests.set('cr-credit', { id: 'cr-credit', reference: 'CR-C', senderId: payer, receiverId: other, status: 'ACCEPTED', amountEtb: 150 });
  const r = await call('POST', '/api/v1/connections/:id/pay', { params: { id: 'cr-credit' }, body: { useCredit: true }, user: payer });
  assert.strictEqual(r.status, 200, JSON.stringify(r.body));
  assert.strictEqual(credits(payer), 1);
  const c = state.connectionRequests.get('cr-credit');
  assert.strictEqual(c.status, 'PAID');
  assert.strictEqual(c.paymentProvider, 'CREDIT');
  assert.strictEqual(c.paymentReference, 'credit-cr-credit');
});

test('pay with useCredit and no credit -> refused', async () => {
  const { payer } = setup();
  const other = `other${n}`;
  state.users.set(other, { id: other, phoneNumber: '+251922222222', isVerified: true });
  state.connectionRequests.set('cr-nocredit', { id: 'cr-nocredit', reference: 'CR-N', senderId: payer, receiverId: other, status: 'ACCEPTED' });
  const r = await call('POST', '/api/v1/connections/:id/pay', { params: { id: 'cr-nocredit' }, body: { useCredit: true }, user: payer });
  assert.strictEqual(r.status, 400);
  assert.strictEqual(r.body.error, 'NO_CREDIT');
});

test('pay is refused when either person blocked the other', async () => {
  const { payer } = setup();
  const other = `other${n}`;
  state.users.set(other, { id: other, phoneNumber: '+251933333333', isVerified: true });
  state.connectionRequests.set('cr-blk', { id: 'cr-blk', reference: 'CR-B', senderId: payer, receiverId: other, status: 'ACCEPTED' });
  state.blocks.set(other, new Set([payer]));
  const r = await call('POST', '/api/v1/connections/:id/pay', { params: { id: 'cr-blk' }, body: { reference: 'FT123456789' }, user: payer });
  assert.strictEqual(r.status, 403);
  assert.strictEqual(r.body.error, 'BLOCKED');
  assert.strictEqual(state.connectionRequests.get('cr-blk').status, 'ACCEPTED');
});

test('blocking declines an accepted (unpaid) interest', async () => {
  const { payer } = setup();
  const other = `other${n}`;
  state.users.set(other, { id: other, phoneNumber: '+251944444444', isVerified: true });
  state.connectionRequests.set('cr-acc', { id: 'cr-acc', reference: 'CR-A', senderId: payer, receiverId: other, status: 'ACCEPTED' });
  await block(other, payer);
  assert.strictEqual(state.connectionRequests.get('cr-acc').status, 'DECLINED');
});

test('/users/me shows connectionCredits', async () => {
  const { payer } = setup();
  state.users.get(payer).connectionCredits = 3;
  const r = await call('GET', '/api/v1/users/me', { user: payer });
  assert.strictEqual(r.body.connectionCredits, 3);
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
