// Physically based surfaces painted on canvases: colour, relief (normal map) and shine for
// clay, wood, iron, soil and porcelain. Every texture tiles and is made once.
import { T } from './engine.mjs';
import { makeRng } from './levels.mjs';

// Tileable value noise: a lattice that wraps after `cells` steps.
function lattice(cells, seed) {
  const rng = makeRng(seed);
  const v = Float32Array.from({ length: cells * cells }, () => rng.next());
  const at = (x, y) => v[(((y % cells) + cells) % cells) * cells + (((x % cells) + cells) % cells)];
  return (u, w) => {
    const x = u * cells;
    const y = w * cells;
    const x0 = Math.floor(x);
    const y0 = Math.floor(y);
    const fx = (x - x0) ** 2 * (3 - 2 * (x - x0));
    const fy = (y - y0) ** 2 * (3 - 2 * (y - y0));
    const top = at(x0, y0) + (at(x0 + 1, y0) - at(x0, y0)) * fx;
    const low = at(x0, y0 + 1) + (at(x0 + 1, y0 + 1) - at(x0, y0 + 1)) * fx;
    return top + (low - top) * fy;
  };
}
const fractal = (cells, seed, octaves = 4) => {
  const layers = Array.from({ length: octaves }, (_, i) => lattice(cells << i, seed + i));
  const scale = 1 - 1 / (1 << octaves);
  // A plain loop: this runs for every pixel of every texture while the game opens.
  return (u, v) => {
    let sum = 0;
    for (let i = 0; i < octaves; i += 1) sum += layers[i](u, v) / (2 << i);
    return sum / scale;
  };
};

const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * Math.max(0, Math.min(1, t)));
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

function canvasTexture(size, pixel, colour, repeat) {
  const c = document.createElement('canvas');
  c.width = c.height = size;
  const g = c.getContext('2d');
  const img = g.createImageData(size, size);
  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) {
      const c = pixel(x, y);
      const i = (y * size + x) * 4;
      img.data[i] = c[0];
      img.data[i + 1] = c[1];
      img.data[i + 2] = c[2];
      img.data[i + 3] = 255;
    }
  }
  g.putImageData(img, 0, 0);
  const t = new T.CanvasTexture(c);
  if (colour) t.colorSpace = T.SRGBColorSpace;
  t.wrapS = t.wrapT = T.RepeatWrapping;
  t.repeat.set(...repeat);
  t.anisotropy = 8;
  t.userData.keep = true;
  return t;
}

// height(u, v) → 0..1 gives the relief; colour(u, v, h) → [r, g, b]; rough(h) → 0..1.
function build({ size = 256, height, colour, rough, strength, repeat = [1, 1] }) {
  const h = new Float32Array(size * size);
  for (let y = 0; y < size; y += 1) for (let x = 0; x < size; x += 1) h[y * size + x] = height(x / size, y / size);
  const at = (x, y) => h[((y + size) % size) * size + ((x + size) % size)];
  const map = canvasTexture(size, (x, y) => colour(x / size, y / size, at(x, y)), true, repeat);
  const normalMap = canvasTexture(size, (x, y) => {
    const dx = (at(x - 1, y) - at(x + 1, y)) * strength;
    const dy = (at(x, y + 1) - at(x, y - 1)) * strength;
    const len = Math.hypot(dx, dy, 1);
    return [(dx / len) * 127 + 128, (dy / len) * 127 + 128, (1 / len) * 127 + 128];
  }, false, repeat);
  const roughnessMap = canvasTexture(size, (x, y) => {
    const v = rough(at(x, y)) * 255;
    return [v, v, v];
  }, false, repeat);
  return { map, normalMap, roughnessMap };
}

const made = new Map();
function material(key, make) {
  if (!made.has(key)) {
    const m = make();
    m.userData.keep = true;
    made.set(key, m);
  }
  return made.get(key);
}
const standard = (maps, extra = {}) => new T.MeshStandardMaterial({ ...maps, roughness: 1, ...extra });

// Burnished black pottery: fine grit, soft smoke marks, a shine where it was rubbed.
export const blackClay = () => material('blackClay', () => {
  const grain = fractal(48, 11);
  const cloud = fractal(5, 12);
  return standard(build({
    height: (u, v) => grain(u, v),
    colour: (u, v, h) => mix(mix(rgb('#17100e'), rgb('#3a2a23'), (cloud(u, v) - 0.3) * 1.6), rgb('#5a4438'), (h - 0.72) * 3),
    rough: (h) => 0.26 + h * 0.22,
    strength: 1.3,
    repeat: [3, 2],
  }), { metalness: 0.08 });
});

export const terracotta = () => material('terracotta', () => {
  const grain = fractal(40, 21);
  const cloud = fractal(4, 22);
  return standard(build({
    height: grain,
    colour: (u, v, h) => mix(mix(rgb('#8e421f'), rgb('#bd6a3c'), cloud(u, v) * 1.4 - 0.2), rgb('#3a1d10'), (0.34 - h) * 3 + (cloud(v, u) - 0.62) * 2),
    rough: (h) => 0.75 + h * 0.2,
    strength: 2.6,
    repeat: [3, 2],
  }));
});

// Oiled hardwood: long grain, growth bands and open pores. `carved` cuts a diamond frieze into it.
export const wood = (base = '#7a4526', dark = '#3a1d0d', carved = false) => material(`wood${base}${carved}`, () => {
  const bend = fractal(3, 31);
  const pores = lattice(150, 33);
  const fine = fractal(64, 34, 2);
  const grain = (u, v) => {
    const ring = Math.sin((v * 11 + bend(u, v) * 5) * Math.PI * 2) * 0.5 + 0.5;
    return ring ** 3 * 0.65 + fine(u * 0.25, v) * 0.35;
  };
  const carve = (u, v) => {
    if (!carved) return 0;
    const x = Math.abs(((u * 10) % 1) - 0.5);
    const y = Math.abs(v - 0.5);
    const diamond = Math.abs(x * 0.9 + y * 2.2 - 0.45) < 0.07 ? 1 : 0;
    const border = Math.abs(y - 0.33) < 0.035 ? 1 : 0;
    return Math.max(diamond * (y < 0.3), border);
  };
  return standard(build({
    size: 256,
    height: (u, v) => 0.6 - carve(u, v) * 0.55 + grain(u, v) * 0.12 - (pores(u * 0.3, v) > 0.83 ? 0.1 : 0),
    colour: (u, v, h) => mix(mix(rgb(base), rgb(dark), grain(u, v) * 0.6), rgb('#1c0c04'), carve(u, v) * 0.6 + (0.5 - h)),
    rough: (h) => 0.8 - h * 0.25,
    strength: 2,
  }));
});

export const hammeredIron = () => material('iron', () => {
  const dents = fractal(14, 41, 3);
  const rust = fractal(6, 42);
  return standard(build({
    height: dents,
    colour: (u, v) => mix(mix(rgb('#1d1e20'), rgb('#3b3d40'), rust(u, v) - 0.2), rgb('#4d2c1a'), (rust(v, u) - 0.62) * 3.5),
    rough: (h) => 0.35 + h * 0.35,
    strength: 3,
    repeat: [2, 2],
  }), { metalness: 0.7 });
});

export const soil = () => material('soil', () => {
  const clods = fractal(24, 51, 5);
  const patch = fractal(5, 52);
  const map = build({
    size: 256,
    height: clods,
    colour: (u, v, h) => mix(mix(rgb('#6d5335'), rgb('#4f6b2a'), (patch(u, v) - 0.34) * 3.2), rgb('#a38a5f'), (h - 0.66) * 2.5),
    rough: () => 0.95,
    strength: 4,
    repeat: [34, 34],
  });
  return standard(map);
});

// Glazed white porcelain: a clear coat over the body gives the sharp highlight of a sini.
export const porcelain = () => material('porcelain', () =>
  new T.MeshPhysicalMaterial({ color: '#f7f4ec', roughness: 0.28, clearcoat: 1, clearcoatRoughness: 0.08 }));

function painted(w, h, draw) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new T.CanvasTexture(c);
  t.colorSpace = T.SRGBColorSpace;
  t.wrapS = T.RepeatWrapping;
  t.anisotropy = 8;
  t.userData.keep = true;
  return t;
}

// The painted band round a sini: green ground, gold rules, red flowers between gold diamonds.
export const siniBand = () => material('siniBand', () => new T.MeshPhysicalMaterial({
  roughness: 0.25,
  clearcoat: 1,
  clearcoatRoughness: 0.08,
  map: painted(1024, 64, (g, w, h) => {
    g.fillStyle = '#1f7449';
    g.fillRect(0, 0, w, h);
    g.fillStyle = '#d9a52e';
    g.fillRect(0, 3, w, 6);
    g.fillRect(0, h - 9, w, 6);
    for (let i = 0; i < 12; i += 1) {
      const x = (i + 0.5) * (w / 12);
      g.fillStyle = '#b92f2a';
      for (let p = 0; p < 6; p += 1) {
        g.beginPath();
        g.arc(x + Math.cos((p * Math.PI) / 3) * 11, h / 2 + Math.sin((p * Math.PI) / 3) * 11, 7, 0, 7);
        g.fill();
      }
      g.fillStyle = '#f6d373';
      g.beginPath(); g.arc(x, h / 2, 6, 0, 7); g.fill();
      g.beginPath();
      g.moveTo(x + w / 24, h / 2 - 14); g.lineTo(x + w / 24 + 10, h / 2); g.lineTo(x + w / 24, h / 2 + 14); g.lineTo(x + w / 24 - 10, h / 2);
      g.fill();
    }
  }),
}));

// Fresh coffee: almost black in the middle, a ring of golden foam and bubbles at the edge.
export const coffeeSurface = () => material('coffeeSurface', () => new T.MeshStandardMaterial({
  roughness: 0.08,
  metalness: 0.1,
  map: painted(256, 256, (g, s) => {
    const rng = makeRng(61);
    const glow = g.createRadialGradient(s / 2, s / 2, 0, s / 2, s / 2, s / 2);
    glow.addColorStop(0, '#1d0b04');
    glow.addColorStop(0.72, '#2c1307');
    glow.addColorStop(0.9, '#7a4a1f');
    glow.addColorStop(1, '#a9743c');
    g.fillStyle = glow;
    g.fillRect(0, 0, s, s);
    for (let i = 0; i < 260; i += 1) {
      const a = rng.next() * 6.29;
      const r = s * (0.4 + rng.next() * 0.09);
      g.strokeStyle = `rgba(232,190,130,${0.25 + rng.next() * 0.5})`;
      g.beginPath();
      g.arc(s / 2 + Math.cos(a) * r, s / 2 + Math.sin(a) * r, 1 + rng.next() * 3.5, 0, 7);
      g.stroke();
    }
  }),
}));

// ── House surfaces ──────────────────────────────────────────────────────────
// Tintable maps are near white, so one set of textures serves every colour.
const tintable = new Map();
function maps(key, make) {
  if (!tintable.has(key)) tintable.set(key, make());
  return tintable.get(key);
}
const grey = (v) => [v, v, v];

// Lime plaster: trowel sweeps under a fine sand grain.
const plasterMaps = () => maps('plaster', () => {
  const sweep = fractal(7, 71, 3);
  const sand = fractal(64, 72, 2);
  return build({
    height: (u, v) => sweep(u, v) * 0.6 + sand(u, v) * 0.4,
    colour: (u, v) => grey(236 + (sweep(u, v) - 0.5) * 34),
    rough: () => 0.92,
    strength: 2.2,
  });
});
// Walls take their two colours from the vertices.
export const plasterWall = () => material('plasterWall', () => standard(plasterMaps(), { vertexColors: true }));
export const plaster = (color) => material(`plaster${color}`, () => standard(plasterMaps(), { color }));

// Woven upholstery.
const clothMaps = () => maps('cloth', () => {
  const slub = fractal(48, 73, 2);
  const weave = (u, v) => (Math.sin(u * Math.PI * 96) * Math.sin(v * Math.PI * 96)) * 0.5 + 0.5;
  return build({
    height: (u, v) => weave(u, v) * 0.7 + slub(u, v) * 0.3,
    colour: (u, v, h) => grey(212 + h * 45),
    rough: () => 0.95,
    strength: 2.4,
  });
});
export const cloth = (color) => material(`cloth${color}`, () => standard(clothMaps(), { color }));

// Floor boards, four to the metre, each a slightly different shade.
export const planks = (base) => material(`planks${base}`, () => {
  const bend = fractal(3, 74);
  const fine = fractal(64, 75, 2);
  const tone = makeRng(76);
  const shades = Array.from({ length: 8 }, () => (tone.next() - 0.5) * 0.3);
  const board = (u, v) => Math.floor(v * 8);
  const seam = (u, v) => ((v * 8) % 1 < 0.04 || (u + board(u, v) * 0.37) % 1 < 0.004 ? 1 : 0);
  const grain = (u, v) => (Math.sin((v * 90 + bend(u, v) * 26) + board(u, v) * 2.1) * 0.5 + 0.5) ** 3 * 0.6 + fine(u * 0.2, v) * 0.4;
  return standard(build({
    size: 256,
    height: (u, v) => 0.7 - seam(u, v) * 0.6 + grain(u, v) * 0.06,
    colour: (u, v) => rgb(base).map((c) => Math.max(0, Math.min(255, c * (1 + shades[board(u, v)] - grain(u, v) * 0.2 - seam(u, v) * 0.45 + 0.12)))),
    rough: (h) => 0.72 - h * 0.32,
    strength: 3,
  }));
});

// Glazed floor tiles with sunk grout.
export const tiles = (a, b) => material(`tiles${a}${b}`, () => {
  const mottle = fractal(10, 77, 3);
  const grout = (u, v) => ((u * 4) % 1 < 0.025 || (v * 4) % 1 < 0.025 ? 1 : 0);
  return standard(build({
    size: 256,
    height: (u, v) => 0.7 - grout(u, v) * 0.55,
    colour: (u, v) => (grout(u, v) ? [150, 146, 138] : rgb((Math.floor(u * 4) + Math.floor(v * 4)) % 2 ? b : a).map((c) => c * (0.95 + mottle(u, v) * 0.09))),
    rough: (h) => (h > 0.5 ? 0.16 : 0.9),
    strength: 3,
  }));
});

// Coursed stone for the footing and the path.
export const stone = () => material('stone', () => {
  const rough = fractal(20, 78);
  const tone = fractal(6, 79, 2);
  const joint = (u, v) => {
    const row = Math.floor(v * 4);
    return (v * 4) % 1 < 0.07 || (u * 3 + row * 0.5) % 1 < 0.04 ? 1 : 0;
  };
  return standard(build({
    height: (u, v) => (joint(u, v) ? 0.1 : 0.55 + rough(u, v) * 0.45),
    colour: (u, v) => (joint(u, v) ? [196, 186, 168] : mix(rgb('#8d8275'), rgb('#b5a48c'), (tone(u, v) - 0.3) * 2.2).map((c) => c * (0.85 + rough(u, v) * 0.3))),
    rough: () => 0.95,
    strength: 4,
  }));
});

// Corrugated roofing sheet: the ribs are real relief, with rust creeping in.
export const roofIron = (color) => material(`roof${color}`, () => {
  const rust = fractal(8, 80, 4);
  const rib = (u) => Math.sin(u * Math.PI * 16) * 0.5 + 0.5;
  return standard(build({
    height: (u, v) => rib(u) - ((v * 2) % 1 < 0.02 ? 0.25 : 0),
    colour: (u, v) => mix(mix(rgb(color), [255, 255, 255], (rib(u) - 0.5) * 0.14), rgb('#8a4a25'), (rust(u, v) - 0.72) * 2.6),
    rough: () => 0.42,
    strength: 7,
  }), { metalness: 0.45, side: T.DoubleSide });
});

export const paintwork = (color, roughness = 0.35, metalness = 0.05) => material(`paint${color}${roughness}${metalness}`, () =>
  new T.MeshStandardMaterial({ color, roughness, metalness }));
export const glassy = (color, opacity) => material(`glass${color}${opacity}`, () =>
  new T.MeshStandardMaterial({ color, roughness: 0.04, metalness: 0.2, transparent: true, opacity, depthWrite: false }));
export const glowing = (color, strength) => material(`glow${color}${strength}`, () =>
  new T.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: strength, roughness: 0.8, side: T.DoubleSide }));

// Same texel size everywhere: project the texture along each face's main axis, in metres.
export function projectUVs(geo, scale = 1.6) {
  const p = geo.attributes.position;
  const n = geo.attributes.normal;
  const uv = new Float32Array(p.count * 2);
  for (let i = 0; i < p.count; i += 1) {
    const ax = Math.abs(n.getX(i));
    const ay = Math.abs(n.getY(i));
    const az = Math.abs(n.getZ(i));
    const [u, v] = ay >= ax && ay >= az ? [p.getX(i), p.getZ(i)] : ax >= az ? [p.getY(i), p.getZ(i)] : [p.getX(i), p.getY(i)];
    uv[i * 2] = u * scale;
    uv[i * 2 + 1] = v * scale;
  }
  geo.setAttribute('uv', new T.BufferAttribute(uv, 2));
}

// Trodden lawn under the grass tufts.
export const lawn = () => material('lawn', () => {
  const clods = fractal(32, 81, 4);
  const patch = fractal(4, 82);
  return standard(build({
    size: 256,
    height: clods,
    colour: (u, v, h) => mix(mix(rgb('#5d7f33'), rgb('#86974a'), (patch(u, v) - 0.4) * 3), rgb('#9c8458'), (patch(v, u) - 0.62) * 4).map((c) => c * (0.78 + h * 0.45)),
    rough: () => 0.97,
    strength: 3,
    repeat: [60, 60],
  }));
});
