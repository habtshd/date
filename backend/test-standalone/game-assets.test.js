// The 3D games load their files from /game3d, so the server must serve that folder.
//   node test-standalone/game-assets.test.js   (no install needed: dependencies are stubbed)
'use strict';
const Module = require('module');
const path = require('path');
const fs = require('fs');
const assert = require('assert');

process.env.DATABASE_URL = '';
process.env.LOCAL_DB_PATH = path.join(require('os').tmpdir(), `assets-test-${process.pid}.json`);
global.fetch = async () => ({ ok: true, json: async () => ({ ok: true }) });

const mounts = new Map(); // url prefix -> folder served there
const pass = (q, s, n) => n();
function fakeExpress() {
  const app = { listen: (port, host, cb) => (cb && cb(), {}) };
  for (const m of ['get', 'post', 'put', 'patch', 'delete', 'all']) app[m] = () => {};
  app.use = (prefix, fn) => { if (fn && fn.folder) mounts.set(prefix, fn.folder); };
  return app;
}
for (const k of ['json', 'urlencoded', 'raw']) fakeExpress[k] = () => pass;
fakeExpress.static = (folder) => Object.assign((q, s, n) => n(), { folder });
fakeExpress.Router = fakeExpress;
class Stub {}
const stubs = {
  express: fakeExpress,
  cors: () => pass,
  dotenv: { config() {} },
  pg: { Pool: class { query() { return Promise.resolve({ rows: [] }); } on() {} } },
  '@aws-sdk/client-s3': new Proxy({}, { get: () => Stub }),
  '@aws-sdk/s3-request-presigner': { getSignedUrl: async () => '' },
};
const realLoad = Module._load;
Module._load = function (request, ...rest) {
  return Object.prototype.hasOwnProperty.call(stubs, request) ? stubs[request] : realLoad.call(this, request, ...rest);
};
const say = console.log;
console.log = console.warn = console.error = () => {};
require(path.join(__dirname, '..', 'standalone-server.js'));

const folder = mounts.get('/game3d');
assert.ok(folder, 'standalone-server.js does not serve /game3d');
for (const file of ['app.mjs', 'game.css', 'vendor/three.min.mjs', 'assets/models.bin', 'assets/people.bin']) {
  assert.ok(fs.existsSync(path.join(folder, file)), `missing ${file}`);
}
say('ok   3D game files are served');

// The gzip layer, against a real HTTP server.
const http = require('http');
const zlib = require('zlib');
const serve = require('../gzip-static')(folder);
const server = http.createServer((req, res) => serve(req, res, () => { res.statusCode = 404; res.end(); }));
const get = (p, headers = { 'accept-encoding': 'gzip' }) => new Promise((ok) => {
  http.get({ port: server.address().port, path: p, headers }, (res) => {
    const parts = [];
    res.on('data', (d) => parts.push(d));
    res.on('end', () => ok({ status: res.statusCode, headers: res.headers, body: Buffer.concat(parts) }));
  });
});
server.listen(0, async () => {
  const r = await get('/assets/people.bin?v=1');
  assert.strictEqual(r.headers['content-encoding'], 'gzip');
  assert.ok(zlib.gunzipSync(r.body).equals(fs.readFileSync(path.join(folder, 'assets/people.bin'))));
  assert.strictEqual((await get('/assets/people.bin', { 'accept-encoding': 'gzip', 'if-none-match': r.headers.etag })).status, 304);
  assert.strictEqual((await get('/app.mjs', {})).status, 404); // no gzip support: left to express.static
  assert.strictEqual((await get('/..%2f..%2fstandalone-server.js')).status, 404);
  assert.strictEqual((await get('/..%2fagar-game.html')).status, 404);
  say('ok   3D game files are gzipped');
  process.exit(0);
});
