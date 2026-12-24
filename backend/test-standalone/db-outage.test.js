// The database being down: nothing is served before loading, saves wait and replay in order,
// and no payment is taken while it can't be saved.
//   node test-standalone/db-outage.test.js
'use strict';
const Module = require('module');
const path = require('path');
const assert = require('assert');

process.env.BOT_API_SECRET = 'botsecret';
process.env.AUTH_TOKEN_SECRET = 'testsecret';
process.env.DATABASE_URL = 'postgres://stub';
process.env.LOCAL_DB_PATH = path.join(require('os').tmpdir(), `agar-test-${process.pid}.json`); // never the real data
process.env.CREDIT_GRACE_HOURS = '24';
process.env.CREDIT_MODE = 'automatic';
process.env.REPORT_CANCELS_CREDIT = 'true';
process.env.REPORT_WINDOW_MINUTES = '30';
process.env.TELEGRAM_BOT_TOKEN = '123456:TEST';
global.fetch = async () => ({ ok: true, json: async () => ({ ok: true }) });

// ── Stub modules ────────────────────────────────────────────────────────────
const db = { up: false, log: [] };
console.error = () => {};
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
  pg: { Pool: class {
    query(sql, params = []) {
      if (!db.up) return Promise.reject(Object.assign(new Error('connect ECONNREFUSED'), { code: 'ECONNREFUSED' }));
      db.log.push({ sql, params });
      return Promise.resolve({ rows: [] });
    }
    on() {}
    end() { return Promise.resolve(); }
  } },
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

const neon = require(path.join(__dirname, '..', 'neon-db.js'));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const init = () => call('POST', '/api/v1/auth/telegram-init', { body: { telegramUserId: '777' } });

(async () => {
  assert.strictEqual((await init()).status, 503, 'served before loading');
  assert.strictEqual((await call('GET', '/health')).status, 503);
  assert.strictEqual(state.users.size, 0);
  realLog('ok - nothing is served while the database is unreachable');

  db.up = true;
  for (let i = 0; i < 150 && (await call('GET', '/health')).status !== 200; i += 1) await wait(100);
  assert.strictEqual((await init()).status, 200);
  realLog('ok - it loads on a later try');

  await neon.flushWrites(5000);
  db.up = false;
  db.log = [];
  const save = (v) => neon.write('UPDATE t SET v = $2 WHERE id = $1', ['row1', v]);
  assert.strictEqual(await save(1), false);
  assert.strictEqual(await save(2), false);
  assert.strictEqual(neon.pendingWrites().length >= 2, true);
  for (const [method, route] of [['POST', '/api/v1/wallet/topup'], ['DELETE', '/api/v1/account']]) {
    const r = await call(method, route, { user: 'usr-tg-777', body: { amountEtb: 100, transactionRef: 'FT1' } });
    assert.strictEqual(r.status, 503, route);
    assert.strictEqual(r.body.error, 'SAVE_UNAVAILABLE');
  }
  assert.ok(state.users.has('usr-tg-777'));
  realLog('ok - payments and deletion are refused while nothing can be saved');

  db.up = true;
  assert.strictEqual(await neon.flushWrites(8000), true);
  assert.deepStrictEqual(db.log.filter((q) => q.params[0] === 'row1').map((q) => q.params[1]), [1, 2]);
  realLog('ok - waiting saves are replayed in order');
  process.exit(0);
})().catch((err) => {
  realLog(`FAIL\n${err.stack}`);
  process.exit(1);
});
