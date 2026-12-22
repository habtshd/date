// Items and textures shared by both games. Coffee tools and people are modelled here because no free
// pack has a jebena, rekebot, mesob or habesha kemis.
import { T } from './engine.mjs';
import { ITEMS, makeRng } from './levels.mjs';
import { wares } from './wares.mjs';
import { furniture, hasFurniture } from './furniture.mjs';

// ── Canvas textures (made once, reused by every level) ──────────────────────
const textures = new Map();
export function texture(key, size, draw, repeat = null) {
  if (textures.has(key)) return textures.get(key);
  const c = document.createElement('canvas');
  c.width = c.height = size;
  draw(c.getContext('2d'), size);
  const t = new T.CanvasTexture(c);
  t.colorSpace = T.SRGBColorSpace;
  t.anisotropy = 4;
  if (repeat) {
    t.wrapS = t.wrapT = T.RepeatWrapping;
    t.repeat.set(...repeat);
  }
  t.userData.keep = true;
  textures.set(key, t);
  return t;
}
const shade = (hex, k) => `#${new T.Color(hex).offsetHSL(0, 0, k).getHexString()}`;
function speckle(g, s, n, alpha, rng = Math.random) {
  for (let i = 0; i < n; i += 1) {
    g.fillStyle = rng() < 0.5 ? `rgba(0,0,0,${alpha})` : `rgba(255,255,255,${alpha})`;
    g.fillRect(rng() * s, rng() * s, 1 + rng() * 3, 1 + rng() * 3);
  }
}
export const TEX = {
  wood: (base) => texture(`wood${base}`, 256, (g, s) => {
    const rng = makeRng(7);
    for (let i = 0; i < 4; i += 1) {
      g.fillStyle = shade(base, (rng.next() - 0.5) * 0.07);
      g.fillRect(0, (i * s) / 4, s, s / 4);
      for (let k = 0; k < 16; k += 1) {
        g.strokeStyle = `rgba(40,20,5,${0.03 + rng.next() * 0.07})`;
        const y = (i * s) / 4 + rng.next() * (s / 4);
        g.beginPath();
        g.moveTo(0, y);
        g.bezierCurveTo(s / 3, y + rng.next() * 6 - 3, (2 * s) / 3, y + rng.next() * 6 - 3, s, y);
        g.stroke();
      }
      g.fillStyle = 'rgba(30,14,4,.45)';
      g.fillRect(0, (i * s) / 4, s, 2);
      g.fillRect(((i * 0.37 + 0.2) % 1) * s, (i * s) / 4, 2, s / 4);
    }
  }, [1, 1]),
  tile: (a, b) => texture(`tile${a}${b}`, 256, (g, s) => {
    for (let i = 0; i < 4; i += 1) {
      g.fillStyle = (i + (i >> 1)) % 2 ? b : a;
      g.fillRect((i % 2) * s / 2, (i >> 1) * s / 2, s / 2, s / 2);
    }
    speckle(g, s, 260, 0.03, makeRng(3).next);
    g.strokeStyle = 'rgba(70,70,70,.35)';
    g.lineWidth = 4;
    g.strokeRect(0, 0, s, s);
    g.beginPath();
    g.moveTo(s / 2, 0); g.lineTo(s / 2, s); g.moveTo(0, s / 2); g.lineTo(s, s / 2);
    g.stroke();
  }, [1, 1]),
  grass: () => texture('grass', 256, (g, s) => {
    g.fillStyle = '#fff';
    g.fillRect(0, 0, s, s);
    const rng = makeRng(9);
    for (let i = 0; i < 1500; i += 1) {
      g.strokeStyle = `rgba(${rng.int(0, 90)},${rng.int(60, 120)},20,${0.05 + rng.next() * 0.12})`;
      const x = rng.next() * s;
      const y = rng.next() * s;
      g.beginPath(); g.moveTo(x, y); g.lineTo(x + rng.next() * 6 - 3, y - 3 - rng.next() * 7); g.stroke();
    }
  }, [16, 16]),
  // Corrugated iron sheets: the everyday roof of an Ethiopian house.
  iron: () => texture('iron', 128, (g, s) => {
    for (let x = 0; x < s; x += 1) {
      const k = Math.sin((x / s) * Math.PI * 16) * 0.5 + 0.5;
      g.fillStyle = `rgb(${165 + k * 90},${165 + k * 90},${165 + k * 90})`;
      g.fillRect(x, 0, 1, s);
    }
    g.fillStyle = 'rgba(0,0,0,.22)';
    g.fillRect(0, s - 3, s, 3);
  }, [1, 1]),
  grid: () => texture('grid', 128, (g, s) => {
    g.clearRect(0, 0, s, s);
    g.strokeStyle = 'rgba(255,255,255,.95)';
    g.lineWidth = 5;
    g.setLineDash([10, 6]);
    g.strokeRect(1, 1, s - 2, s - 2);
  }, [1, 1]),
  // Woven basket (mesob, sefed)
  weave: (a, b, c) => texture(`weave${a}${b}${c}`, 256, (g, s) => {
    g.fillStyle = a;
    g.fillRect(0, 0, s, s);
    const rows = 16;
    for (let r = 0; r < rows; r += 1) {
      const y = (r * s) / rows;
      const band = r % 8;
      for (let i = 0; i < 32; i += 1) {
        const x = (i * s) / 32;
        const up = Math.abs((i % 8) - 4);
        if (up === (band % 5)) g.fillStyle = b;
        else if (up === ((band + 2) % 5)) g.fillStyle = c;
        else g.fillStyle = shade(a, i % 2 ? 0.02 : -0.03);
        g.fillRect(x, y, s / 32 - 1, s / rows - 1);
      }
      g.fillStyle = 'rgba(60,30,5,.28)';
      g.fillRect(0, y + s / rows - 1.5, s, 1.5);
    }
  }, [2, 1]),
  // Tibeb: the coloured woven border on white cotton.
  tibeb: (a, b, c) => texture(`tibeb${a}${b}${c}`, 256, (g, s) => {
    g.fillStyle = '#fbf8f1';
    g.fillRect(0, 0, s, s);
    speckle(g, s, 500, 0.02, makeRng(4).next);
    const y0 = s * 0.76;
    g.fillStyle = a;
    g.fillRect(0, y0, s, s * 0.19);
    for (let i = 0; i < 16; i += 1) {
      const x = (i * s) / 16;
      const w = s / 16;
      g.fillStyle = i % 2 ? b : c;
      g.beginPath();
      g.moveTo(x + w / 2, y0 + 5); g.lineTo(x + w - 1, y0 + s * 0.095); g.lineTo(x + w / 2, y0 + s * 0.185); g.lineTo(x + 1, y0 + s * 0.095);
      g.fill();
      g.fillStyle = '#fff6d8';
      g.fillRect(x + w / 2 - 2, y0 + s * 0.095 - 2, 4, 4);
    }
    g.fillStyle = b;
    g.fillRect(0, y0 - 6, s, 3);
  }, [3, 1]),
};

export function label(text, { size = 0.6, color = '#fff', back = 'rgba(20,14,10,.78)' } = {}) {
  const g = document.createElement('canvas').getContext('2d');
  const font = '700 54px system-ui, "Noto Sans Ethiopic", "Nyala", sans-serif';
  g.font = font;
  const w = Math.ceil(g.measureText(text).width) + 56;
  g.canvas.width = w;
  g.canvas.height = 96;
  g.font = font;
  if (back) {
    g.fillStyle = back;
    g.beginPath();
    g.roundRect(0, 0, w, 96, 40);
    g.fill();
  }
  g.fillStyle = color;
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(text, w / 2, 51);
  const t = new T.CanvasTexture(g.canvas);
  t.colorSpace = T.SRGBColorSpace;
  const s = new T.Sprite(new T.SpriteMaterial({ map: t, depthTest: false, transparent: true, toneMapped: false }));
  s.scale.set((size * w) / 96, size, 1);
  s.renderOrder = 20;
  return s;
}

// ── Building helpers ────────────────────────────────────────────────────────
const mats = new Map();
export function mat(color, rough = 0.7, extra = {}) {
  const key = JSON.stringify([color, rough, extra.map?.uuid, { ...extra, map: undefined }]);
  if (!mats.has(key)) {
    const m = new T.MeshStandardMaterial({ color, roughness: rough, ...extra });
    m.userData.keep = true;
    mats.set(key, m);
  }
  return mats.get(key);
}
const geos = new Map();
const keepGeo = (key, make) => {
  if (!geos.has(key)) {
    const g = make();
    g.userData.keep = true;
    geos.set(key, g);
  }
  return geos.get(key);
};
export function mesh(key, make, material, x = 0, y = 0, z = 0) {
  const m = new T.Mesh(keepGeo(key, make), material);
  m.position.set(x, y, z);
  m.castShadow = true;
  m.receiveShadow = true;
  return m;
}
export const lathe = (key, pts, material, seg = 32) => mesh(key, () => new T.LatheGeometry(pts.map(([r, y]) => new T.Vector2(r, y)), seg), material);
const cyl = (r1, r2, h, material, x, y, z, seg = 18) => mesh(`c${r1},${r2},${h},${seg}`, () => new T.CylinderGeometry(r1, r2, h, seg), material, x, y, z);
const ball = (r, material, x, y, z) => mesh(`s${r}`, () => new T.SphereGeometry(r, 18, 13), material, x, y, z);
const box = (w, h, d, material, x, y, z) => mesh(`b${w},${h},${d}`, () => new T.RoundedBoxGeometry(w, h, d, 2, Math.min(w, h, d) * 0.2), material, x, y, z);
const tube = (key, pts, r, material, seg = 20) => mesh(key, () => new T.TubeGeometry(new T.CatmullRomCurve3(pts.map((p) => new T.Vector3(...p))), seg, r, 8), material);
const group = (...kids) => {
  const g = new T.Group();
  if (kids.length) g.add(...kids);
  return g;
};

const CLAY = '#241c19';
const TERRA = '#a4532d';

// ── Ceremony tools. Real size in metres, standing on y = 0. ─────────────────
export const PROPS = {
  incense() {
    const g = group(lathe('incense', [[0, 0], [0.07, 0], [0.075, 0.012], [0.03, 0.04], [0.028, 0.075], [0.075, 0.12], [0.085, 0.165], [0.074, 0.165], [0.06, 0.13], [0, 0.125]], mat('#7e3c22', 0.8), 26));
    g.add(ball(0.021, mat('#2a1a14', 0.9, { emissive: '#ff5a1a', emissiveIntensity: 1.7 }), 0.012, 0.14, 0), ball(0.017, mat('#e8c98a', 0.7), -0.022, 0.146, 0.016));
    g.userData.smoke = 0.17;
    return g;
  },
  popcorn() {
    const g = group(lathe('popBasket', [[0, 0], [0.1, 0], [0.13, 0.03], [0.175, 0.095], [0.168, 0.098], [0.12, 0.035], [0, 0.03]], mat('#ffffff', 0.9, { map: TEX.weave('#d9b06a', '#b23a34', '#2f7a4b') }), 30));
    const corn = new T.InstancedMesh(keepGeo('pop', () => {
      const geo = new T.SphereGeometry(0.016, 7, 5);
      const p = geo.attributes.position;
      for (let i = 0; i < p.count; i += 1) {
        const k = 1 + Math.sin(p.getX(i) * 400) * Math.cos(p.getZ(i) * 370 + p.getY(i) * 300) * 0.34;
        p.setXYZ(i, p.getX(i) * k, p.getY(i) * k, p.getZ(i) * k);
      }
      geo.computeVertexNormals();
      return geo;
    }), mat('#fff6df', 0.85), 110);
    const o = new T.Object3D();
    const rng = makeRng(12);
    for (let i = 0; i < 110; i += 1) {
      const a = i * 2.399;
      const r = 0.0135 * Math.sqrt(i);
      o.position.set(Math.cos(a) * r, 0.095 + (1 - (r / 0.145) ** 2) * 0.055 + rng.next() * 0.01, Math.sin(a) * r);
      o.rotation.set(rng.next() * 6, rng.next() * 6, 0);
      o.updateMatrix();
      corn.setMatrixAt(i, o.matrix);
    }
    corn.castShadow = true;
    g.add(corn);
    return g;
  },
  sugar() {
    const g = group(lathe('sugarBowl', [[0, 0], [0.045, 0], [0.05, 0.01], [0.085, 0.045], [0.095, 0.085], [0.088, 0.085], [0.075, 0.05], [0, 0.03]], mat('#f7f3ea', 0.25), 28));
    g.add(mesh('sugarHeap', () => new T.SphereGeometry(0.08, 20, 10, 0, 6.29, 0, 1.2), mat('#ffffff', 0.95), 0, 0.045, 0));
    const spoon = group(cyl(0.004, 0.004, 0.14, mat('#cfd4d8', 0.25, { metalness: 0.9 }), 0, 0.07, 0, 8));
    spoon.position.set(0.02, 0.09, 0);
    spoon.rotation.z = -0.6;
    g.add(spoon);
    return g;
  },
  mesob() {
    const w = mat('#ffffff', 0.92, { map: TEX.weave('#dcb36a', '#a8322f', '#27653f') });
    const w2 = mat('#ffffff', 0.92, { map: TEX.weave('#c9954a', '#3b2a78', '#c4402f') });
    return group(
      lathe('mesobBase', [[0, 0], [0.13, 0], [0.12, 0.03], [0.065, 0.12], [0.065, 0.16], [0.185, 0.23], [0.2, 0.27], [0, 0.27]], w, 34),
      (() => {
        const lid = lathe('mesobLid', [[0.205, 0], [0.2, 0.05], [0.15, 0.13], [0.07, 0.21], [0.022, 0.26], [0.022, 0.29], [0, 0.3]], w2, 34);
        lid.position.y = 0.27;
        return lid;
      })()
    );
  },
  dabo() {
    const g = group(lathe('daboPlate', [[0, 0], [0.13, 0], [0.19, 0.02], [0.185, 0.026], [0, 0.012]], mat('#ffffff', 0.9, { map: TEX.weave('#d2a55c', '#7a2a5e', '#d9772d') }), 30));
    const bread = lathe('dabo', [[0, 0.09], [0.06, 0.088], [0.12, 0.07], [0.15, 0.04], [0.148, 0.018], [0, 0.012]].reverse(), mat('#b9742f', 0.78), 34);
    g.add(bread);
    for (let i = 0; i < 4; i += 1) {
      const cut = box(0.2, 0.006, 0.008, mat('#7d4618', 0.9), 0, 0.09, 0);
      cut.rotation.y = (i * Math.PI) / 4;
      g.add(cut);
    }
    return g;
  },
  berchuma() {
    const wood = mat('#6a3c20', 0.6, { map: TEX.wood('#7b4a2a') });
    const g = group(lathe('stoolTop', [[0, 0.27], [0.12, 0.275], [0.17, 0.295], [0.178, 0.285], [0.15, 0.25], [0, 0.24]].reverse(), wood, 30));
    for (let i = 0; i < 3; i += 1) {
      const a = (i * Math.PI * 2) / 3;
      const leg = cyl(0.02, 0.016, 0.27, wood, Math.cos(a) * 0.115, 0.13, Math.sin(a) * 0.115, 10);
      leg.rotation.set(Math.sin(a) * -0.22, 0, Math.cos(a) * 0.22);
      g.add(leg);
    }
    return g;
  },
  water() {
    const clay = mat(TERRA, 0.82);
    return group(
      lathe('ensera', [[0, 0], [0.07, 0], [0.135, 0.07], [0.165, 0.16], [0.145, 0.26], [0.07, 0.32], [0.05, 0.36], [0.062, 0.4], [0.05, 0.4], [0.04, 0.36], [0.04, 0.34], [0, 0.335]], clay, 32),
      tube('ensHandle', [[0.05, 0.375, 0], [0.115, 0.36, 0], [0.13, 0.27, 0]], 0.012, clay),
      mesh('ensBand', () => new T.TorusGeometry(0.162, 0.006, 8, 34).rotateX(Math.PI / 2), mat('#e6c79a', 0.8), 0, 0.19, 0)
    );
  },
  tenaAdam() {
    const g = group(lathe('herbPot', [[0, 0], [0.05, 0], [0.075, 0.09], [0.08, 0.1], [0.068, 0.1], [0, 0.085]], mat('#c0663a', 0.8), 24));
    const leaf = keepGeo('herb', () => new T.SphereGeometry(0.016, 6, 4).scale(1, 0.35, 0.6));
    const leaves = new T.InstancedMesh(leaf, mat('#5f9e63', 0.8), 90);
    const o = new T.Object3D();
    const rng = makeRng(21);
    for (let i = 0; i < 90; i += 1) {
      const a = rng.next() * 6.28;
      const h = rng.next();
      const r = (0.02 + h * 0.075) * (0.5 + rng.next() * 0.6);
      o.position.set(Math.cos(a) * r, 0.09 + h * 0.16, Math.sin(a) * r);
      o.rotation.set(rng.next() * 2, a, rng.next() * 2);
      o.updateMatrix();
      leaves.setMatrixAt(i, o.matrix);
    }
    leaves.castShadow = true;
    g.add(leaves);
    return g;
  },
};

// Jebena, cups, rekebot, mortar, brazier and pan are modelled in wares.mjs.
Object.assign(PROPS, wares({ mesh, lathe, mat, group }));

// ── People ──────────────────────────────────────────────────────────────────
const SKIN = ['#8d5a3a', '#7a4a2e', '#a06a45', '#6b3f27', '#94623f'];
export const CLOTH = [['#1f7a4a', '#f2c230', '#c8322b'], ['#7a2a6e', '#f0b642', '#2c7f8f'], ['#1f4f9a', '#f3d15c', '#d2572f'], ['#b3262e', '#f5c843', '#27653f'], ['#0f6f72', '#f49a3a', '#8a2f58'], ['#5b3b94', '#ffd35a', '#3c9a62']];
export const WRAP = ['#2f8f5b', '#c8452f', '#2f6fb0', '#e0a02e', '#8b3f8f', '#e6e0d2'];

// ── People: modelled in Blender (scripts/build-people.py), tinted here ──────
let pack = null;
export async function loadPeople(url) {
  if (pack) return;
  const res = await fetch(url);
  if (!res.ok) throw new Error(`people ${res.status}`);
  const buf = await res.arrayBuffer();
  const head = new DataView(buf).getUint32(0, true);
  pack = { buf, base: 4 + head, index: JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, head))) };
}
// A vertex colour in the file is (palette channel, second channel, blend).
function piece(name, palette, look) {
  return mesh(`p:${name}:${look}`, () => {
    const m = pack.index[name];
    const { buf, base } = pack;
    const q = new Uint16Array(buf, base + m.p, m.n * 3);
    const pos = Float32Array.from(q, (v, i) => m.min[i % 3] + (v / 65535) * (m.max[i % 3] - m.min[i % 3]));
    const nor = Float32Array.from(new Int8Array(buf, base + m.q, m.n * 3), (v) => v / 127);
    const raw = new Uint8Array(buf, base + m.c, m.n * 3);
    const col = new Float32Array(m.n * 3);
    const c = new T.Color();
    for (let i = 0; i < raw.length; i += 3) c.copy(palette[raw[i]]).lerp(palette[raw[i + 1]], raw[i + 2] / 255).toArray(col, i);
    const geo = new T.BufferGeometry();
    geo.setAttribute('position', new T.BufferAttribute(pos, 3));
    geo.setAttribute('normal', new T.BufferAttribute(nor, 3));
    geo.setAttribute('color', new T.BufferAttribute(col, 3));
    geo.setIndex(new T.BufferAttribute(new Uint16Array(buf, base + m.x, m.i), 1));
    return geo;
  }, grain());
}
// Skin and cloth up close: a fine procedural grain (pores, weave) in the normals and the shine.
let grainy = null;
function grain() {
  if (grainy) return grainy;
  grainy = new T.MeshStandardMaterial({ vertexColors: true, roughness: 0.56 });
  grainy.userData.keep = true;
  grainy.onBeforeCompile = (shader) => {
    shader.vertexShader = `varying vec3 vSpot;\n${shader.vertexShader}`.replace('#include <begin_vertex>', '#include <begin_vertex>\n vSpot = position;');
    shader.fragmentShader = `varying vec3 vSpot;
      float hash3(vec3 p){ return fract(sin(dot(p, vec3(127.1, 311.7, 74.7))) * 43758.5453); }
      float noise3(vec3 p){
        vec3 i = floor(p); vec3 f = fract(p); f = f * f * (3.0 - 2.0 * f);
        return mix(mix(mix(hash3(i), hash3(i + vec3(1,0,0)), f.x), mix(hash3(i + vec3(0,1,0)), hash3(i + vec3(1,1,0)), f.x), f.y),
                   mix(mix(hash3(i + vec3(0,0,1)), hash3(i + vec3(1,0,1)), f.x), mix(hash3(i + vec3(0,1,1)), hash3(i + vec3(1,1,1)), f.x), f.y), f.z);
      }\n${shader.fragmentShader}`
      .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\n roughnessFactor += (noise3(vSpot * 260.0) - 0.5) * 0.22;')
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        // fades out with distance so it never sparkles
        float near = clamp(1.0 - length(fwidth(vSpot)) * 420.0, 0.0, 1.0);
        vec3 q = vSpot * 620.0;
        normal = normalize(normal + (vec3(noise3(q), noise3(q + 17.0), noise3(q + 41.0)) - 0.5) * 0.3 * near);`);
  };
  return grainy;
}

export function person(seed) {
  const rng = makeRng(seed * 977 + 31);
  const female = seed % 2 === 0;
  const tone = new T.Color(SKIN[seed % SKIN.length]);
  const darker = (k) => tone.clone().multiplyScalar(k);
  const cloth = CLOTH[seed % CLOTH.length];
  const wrap = WRAP[seed % WRAP.length];
  const cotton = mat('#ffffff', 0.92, { map: TEX.tibeb(...cloth) });
  const hair = new T.Color(seed % 5 === 3 ? '#2e2520' : '#120d0b');
  // In the order of the channels in build-people.py.
  const palette = [
    tone, darker(0.55), female ? new T.Color('#8a3532') : darker(0.72), tone.clone().lerp(new T.Color('#e2a392'), 0.45),
    hair, new T.Color('#f4efe4'), new T.Color(wrap), new T.Color(cloth[0]), new T.Color(cloth[1]),
    new T.Color('#e9ded3'), new T.Color('#3d2110'), new T.Color('#0a0504'), new T.Color('#ffffff'),
  ];
  const look = `${seed % SKIN.length}.${seed % CLOTH.length}.${seed % WRAP.length}.${female ? 1 : 0}.${seed % 5 === 3 ? 1 : 0}`;
  const part = (name) => {
    const m = piece(name, palette, look);
    if (name.startsWith('eyes') || name.startsWith('blink') || name === 'beard') m.userData.noShadow = true;
    return m;
  };
  const g = new T.Group();

  // Seated on a low stool, facing +z.
  const stool = PROPS.berchuma();
  g.add(stool);
  const skirt = lathe(female ? 'skirtF' : 'skirtM', female
    ? [[0.36, 0.02], [0.35, 0.1], [0.3, 0.26], [0.22, 0.4], [0.15, 0.5], [0.14, 0.55]]
    : [[0.26, 0.05], [0.265, 0.14], [0.25, 0.3], [0.2, 0.42], [0.155, 0.5], [0.15, 0.55]], cotton, 110);
  skirt.scale.z = 1.12;
  skirt.position.z = 0.05;
  // Gathered pleats, deeper towards the hem.
  if (!skirt.geometry.userData.pleated) {
    const p = skirt.geometry.attributes.position;
    for (let i = 0; i < p.count; i += 1) {
      const depth = Math.max(0, 1 - p.getY(i) / 0.55) * 0.075;
      const k = 1 + Math.sin(Math.atan2(p.getX(i), p.getZ(i)) * 11) * depth;
      p.setXYZ(i, p.getX(i) * k, p.getY(i), p.getZ(i) * k);
    }
    skirt.geometry.computeVertexNormals();
    skirt.geometry.userData.pleated = true;
  }
  // Lathe UVs run bottom to top; the border belongs at the hem.
  if (!skirt.geometry.userData.flipped) {
    const uv = skirt.geometry.attributes.uv;
    for (let i = 0; i < uv.count; i += 1) uv.setY(i, uv.getY(i) * 0.98 + 0.02);
    skirt.geometry.userData.flipped = true;
  }
  const upper = new T.Group();
  upper.position.y = 0.5;
  upper.add(part(female ? 'bodyF' : 'bodyM'), part('hands'));

  const head = new T.Group();
  head.position.set(0, 0.36, 0.01);
  head.add(part(female ? 'headF' : 'headM'), part(female ? 'eyesF' : 'eyesM'));
  const blink = part(female ? 'blinkF' : 'blinkM');
  blink.visible = false;
  head.add(blink);
  if (female) {
    head.add(seed % 3 === 0 ? part('wrap') : part('braids'));
    const gold = mat('#e2ab33', 0.25, { metalness: 0.8 });
    const hoop = () => new T.TorusGeometry(0.012, 0.0022, 8, 20).rotateY(Math.PI / 2);
    for (const s of [-1, 1]) head.add(mesh('hoop', hoop, gold, 0.0785 * s, 0.089, 0));
  } else {
    head.add(part('hair'));
    if (seed % 3 === 1) head.add(part('beard'));
    if (seed % 5 === 3) head.add(mesh('kufi', () => new T.CylinderGeometry(0.098, 0.106, 0.062, 32), mat(wrap, 0.85), 0, 0.252, -0.015));
  }
  upper.add(head);
  g.add(skirt, upper);

  const phase = rng.next() * 6;
  let nextBlink = 1 + rng.next() * 3;
  g.userData = {
    head, upper, wrap, happy: 0,
    idle(t, dt) {
      const u = g.userData;
      upper.scale.y = 1 + Math.sin(t * 1.5 + phase) * 0.012;
      head.rotation.y = Math.sin(t * 0.55 + phase) * 0.2;
      head.rotation.z = Math.sin(t * 0.8 + phase * 2) * 0.045;
      u.happy = Math.max(0, u.happy - dt);
      upper.position.y = 0.5 + (u.happy > 0 ? Math.abs(Math.sin(t * 9)) * 0.035 : 0);
      nextBlink -= dt;
      const shut = nextBlink < 0.12;
      blink.visible = shut;
      if (nextBlink < 0) nextBlink = 2 + Math.random() * 3.5;
    },
  };
  return g;
}

// ── Items by id: furniture is merged into one mesh, ceremony tools stay groups ─
// cell = floor cell size in metres.
export function makeItem(engine, id, cell = 1) {
  const def = ITEMS[id];
  if (def.prop) {
    const g = PROPS[id]();
    g.userData.id = id;
    return g;
  }
  if (hasFurniture(id)) return furniture(id);
  let geo = engine.itemCache.get(id);
  if (!geo) {
    const parts = def.parts.map(([name, x = 0, y = 0, z = 0, turn = 0, scale = 1]) =>
      engine.geometry(name).clone().applyMatrix4(new T.Matrix4().compose(new T.Vector3(x, y, z), new T.Quaternion().setFromEuler(new T.Euler(0, (turn * Math.PI) / 2, 0)), new T.Vector3(scale, scale, scale)))
    );
    geo = T.mergeGeometries(parts);
    geo.computeBoundingBox();
    const b = geo.boundingBox;
    const s = Math.min(1, (def.w * cell - 0.08) / (b.max.x - b.min.x), (def.d * cell - 0.06) / (b.max.z - b.min.z));
    geo.translate(-(b.min.x + b.max.x) / 2, 0, -(b.min.z + b.max.z) / 2).scale(s, s, s);
    // Wall furniture stands with its back against the wall, everything else in the middle of its cell.
    if (def.wall) geo.translate(0, 0, -(def.d * cell) / 2 + 0.09 + ((b.max.z - b.min.z) * s) / 2);
    geo.computeBoundingBox();
    geo.computeBoundingSphere();
    geo.userData.keep = true;
    engine.itemCache.set(id, geo);
  }
  const m = new T.Mesh(geo, engine.matModel);
  m.castShadow = true;
  m.receiveShadow = true;
  m.userData.id = id;
  return m;
}
// look: a material for the whole object, or null to restore its own.
export function paint(object, look) {
  object.traverse((o) => {
    if (!o.isMesh) return;
    o.userData.own ||= o.material;
    o.material = look || o.userData.own;
    o.castShadow = !(look || o.userData.own).transparent;
  });
}
const thumbs = new Map();
export function itemPicture(engine, id) {
  if (!thumbs.has(id)) thumbs.set(id, engine.thumbnail(makeItem(engine, id)));
  return thumbs.get(id);
}
