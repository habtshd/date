// Sends the 3D game files gzipped (about half the download) and lets the phone keep them for a
// while. Anything it cannot handle falls through to express.static.
'use strict';
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');

const TYPES = {
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.bin': 'application/octet-stream',
};

module.exports = function gzipStatic(folder, maxAge = 600) {
  const root = path.resolve(folder);
  const made = new Map(); // file -> { tag, body }
  return (req, res, next) => {
    if ((req.method !== 'GET' && req.method !== 'HEAD') || !/\bgzip\b/.test(req.headers['accept-encoding'] || '')) return next();
    let file;
    try { file = path.join(root, decodeURIComponent(req.url.split('?')[0])); } catch (_) { return next(); }
    const type = TYPES[path.extname(file)];
    if (!type || !file.startsWith(root + path.sep)) return next();
    fs.stat(file, (err, stat) => {
      if (err || !stat.isFile()) return next();
      const tag = `"gz-${stat.size.toString(36)}-${Math.floor(stat.mtimeMs).toString(36)}"`;
      res.setHeader('Cache-Control', `public, max-age=${maxAge}`);
      res.setHeader('ETag', tag);
      res.setHeader('Vary', 'Accept-Encoding');
      if (req.headers['if-none-match'] === tag) { res.statusCode = 304; return res.end(); }
      let hit = made.get(file);
      if (!hit || hit.tag !== tag) {
        hit = { tag, body: new Promise((ok, fail) => fs.readFile(file, (e, raw) => (e ? fail(e) : zlib.gzip(raw, (z, out) => (z ? fail(z) : ok(out)))))) };
        made.set(file, hit);
      }
      hit.body.then((body) => {
        res.setHeader('Content-Type', type);
        res.setHeader('Content-Encoding', 'gzip');
        res.setHeader('Content-Length', body.length);
        res.end(req.method === 'HEAD' ? undefined : body);
      }).catch((e) => { made.delete(file); next(e); });
    });
  };
};
