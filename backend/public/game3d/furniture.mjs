// Every piece of furniture, built to real proportions with cloth, wood, steel and ceramic surfaces.
// A piece stands on y = 0, faces +z and fits its cells (1 cell = 1 m). Wall pieces keep their back
// at the -z edge. Each is built once and merged to one mesh per material.
import { T } from './engine.mjs';
import { ITEMS, makeRng } from './levels.mjs';
import { cloth, glassy, glowing, paintwork, porcelain, projectUVs, wood } from './surfaces.mjs';

// ── Materials ───────────────────────────────────────────────────────────────
const M = {
  walnut: () => wood('#6b4128', '#2b160a'),
  oak: () => wood('#b98a56', '#7a5230'),
  mahogany: () => wood('#7d3f24', '#35150a'),
  white: () => paintwork('#f1f0ec', 0.3),
  cream: () => paintwork('#e9e2d0', 0.4),
  black: () => paintwork('#15171a', 0.35),
  screen: () => paintwork('#07090c', 0.06, 0.4),
  steel: () => paintwork('#c4c9cd', 0.28, 0.85),
  chrome: () => paintwork('#e6e9ec', 0.1, 0.95),
  brass: () => paintwork('#c99a3c', 0.25, 0.9),
  iron: () => paintwork('#2c2f33', 0.45, 0.7),
  ceramic: () => porcelain(),
  water: () => glassy('#9fd4ea', 0.55),
  glass: () => glassy('#d5ecf5', 0.25),
  teal: () => cloth('#2f7f86'),
  ochre: () => cloth('#c9862f'),
  brick: () => cloth('#b4503c'),
  plum: () => cloth('#7c5aa6'),
  sky: () => cloth('#3d86b8'),
  linen: () => cloth('#f3efe6'),
  sage: () => cloth('#4f8d68'),
  slate: () => cloth('#38475a'),
  red: () => cloth('#b9423c'),
  gold: () => cloth('#e0b450'),
  fur: () => cloth('#a9713f'),
  muzzle: () => cloth('#e3c49a'),
  soil: () => paintwork('#3b2a1c', 1, 0),
  clay: () => paintwork('#b5613c', 0.8, 0),
  leaf: () => paintwork('#3f7d35', 0.6, 0),
  leafLight: () => paintwork('#6aa043', 0.6, 0),
  shade: () => glowing('#f6dfae', 0.45),
};

// ── Shapes ──────────────────────────────────────────────────────────────────
function pieces() {
  const list = [];
  const add = (geo, material, x, y, z, rx = 0, ry = 0, rz = 0) => {
    geo.applyMatrix4(new T.Matrix4().compose(new T.Vector3(x, y, z), new T.Quaternion().setFromEuler(new T.Euler(rx, ry, rz)), new T.Vector3(1, 1, 1)));
    list.push({ geo, material });
  };
  const kit = {
    list,
    // A box with rounded edges; y is its bottom.
    box(material, w, h, d, x, y, z, round = 0.012, turn = [0, 0, 0]) {
      add(round < 0.007 ? new T.BoxGeometry(w, h, d) : new T.RoundedBoxGeometry(w, h, d, 3, Math.min(round, Math.min(w, h, d) * 0.48)), material, x, y + h / 2, z, ...turn);
    },
    cyl(material, r1, r2, h, x, y, z, seg = 24, turn = [0, 0, 0]) {
      add(new T.CylinderGeometry(r1, r2, h, seg), material, x, y + h / 2, z, ...turn);
    },
    ball(material, r, x, y, z, sx = 1, sy = 1, sz = 1) {
      add(new T.SphereGeometry(r, r < 0.06 ? 10 : 20, r < 0.06 ? 7 : 14).scale(sx, sy, sz), material, x, y, z);
    },
    lathe(material, pts, x, y, z, seg = 32) {
      add(new T.LatheGeometry(pts.map(([r, h]) => new T.Vector2(r, h)), seg), material, x, y, z);
    },
    torus(material, r, t, x, y, z, turn = [Math.PI / 2, 0, 0], arc = Math.PI * 2) {
      add(new T.TorusGeometry(r, t, 8, 32, arc), material, x, y, z, ...turn);
    },
    tube(material, pts, r, seg = 24) {
      add(new T.TubeGeometry(new T.CatmullRomCurve3(pts.map((p) => new T.Vector3(...p))), seg, r, 8), material, 0, 0, 0);
    },
    // Four tapered legs under a top of w × d.
    legs(material, w, d, h, x = 0, z = 0, r = 0.028) {
      for (const sx of [-1, 1]) for (const sz of [-1, 1]) kit.cyl(material, r, r * 0.6, h, x + sx * (w / 2 - r * 1.6), 0, z + sz * (d / 2 - r * 1.6), 12);
    },
    // A row of book spines standing on a shelf.
    books(x0, x1, y, z, seed) {
      const rng = makeRng(seed);
      const covers = ['#8d2f2f', '#2f5d8d', '#2f7a4b', '#c99a3c', '#5b3b6e', '#d9d2c0', '#33373d'];
      let x = x0;
      while (x < x1 - 0.03) {
        const w = 0.022 + rng.next() * 0.026;
        const h = 0.17 + rng.next() * 0.09;
        const lean = rng.next() < 0.08 ? 0.22 : 0;
        const cover = paintwork(covers[Math.floor(rng.next() * covers.length)], 0.7, 0);
        kit.box(cover, w, h, 0.16 + rng.next() * 0.04, x + w / 2 + lean * 0.08, y, z, 0.004, [0, 0, -lean]);
        kit.box(M.brass(), w * 0.9, 0.008, 0.003, x + w / 2 + lean * 0.1, y + h * 0.72, z + 0.105, 0.001, [0, 0, -lean]);
        x += w + 0.004 + lean * 0.12;
      }
    },
    // Leaves on curved stems, for pot plants.
    foliage(x, y, z, count, spread, height, seed) {
      const rng = makeRng(seed);
      for (let i = 0; i < count; i += 1) {
        const a = i * 2.4;
        const out = spread * (0.35 + rng.next() * 0.65);
        const up = height * (0.35 + rng.next() * 0.65);
        const end = [x + Math.cos(a) * out, y + up, z + Math.sin(a) * out];
        kit.tube(M.leaf(), [[x, y, z], [x + Math.cos(a) * out * 0.35, y + up * 0.8, z + Math.sin(a) * out * 0.35], end], 0.0045, 8);
        add(new T.SphereGeometry(1, 10, 6).scale(0.075, 0.006, 0.038), i % 3 ? M.leaf() : M.leafLight(), end[0] + Math.cos(a) * 0.05, end[1] - 0.012, end[2] + Math.sin(a) * 0.05, 0, -a, -0.45 + rng.next() * 0.5);
      }
    },
  };
  return kit;
}

// Upholstered seat of a given width: base, cushions, arms and back.
function seat(k, fabric, pillow, width, seats) {
  const arm = 0.16;
  const inner = width - arm * 2;
  k.box(fabric, width, 0.17, 0.82, 0, 0.1, 0, 0.05);
  for (let i = 0; i < seats; i += 1) {
    const x = -inner / 2 + (inner / seats) * (i + 0.5);
    k.box(fabric, inner / seats - 0.012, 0.15, 0.64, x, 0.26, 0.08, 0.065);
    k.box(fabric, inner / seats - 0.02, 0.42, 0.17, x, 0.38, -0.24, 0.08, [-0.12, 0, 0]);
  }
  k.box(fabric, width, 0.5, 0.14, 0, 0.22, -0.34, 0.06);
  for (const s of [-1, 1]) k.box(fabric, arm, 0.36, 0.84, s * (width / 2 - arm / 2), 0.22, 0, 0.075);
  k.box(pillow, 0.3, 0.3, 0.1, -inner / 2 + 0.17, 0.42, -0.11, 0.06, [-0.28, 0.25, 0.06]);
  k.legs(M.walnut(), width - 0.06, 0.76, 0.1);
}

// A kitchen base unit with doors, drawer and worktop.
function counter(k, front = M.teal, top = M.walnut) {
  k.box(M.black(), 0.82, 0.08, 0.54, 0, 0, -0.02);
  k.box(paintwork('#4f7f7c', 0.45), 0.9, 0.79, 0.6, 0, 0.08, 0, 0.008);
  k.box(top(), 0.94, 0.045, 0.64, 0, 0.87, 0.01, 0.01);
  k.box(paintwork('#5d8a86', 0.4), 0.84, 0.17, 0.02, 0, 0.66, 0.305, 0.006);
  for (const s of [-1, 1]) {
    k.box(paintwork('#5d8a86', 0.4), 0.41, 0.52, 0.02, s * 0.215, 0.11, 0.305, 0.006);
    k.cyl(M.chrome(), 0.008, 0.008, 0.14, s * 0.05, 0.42, 0.33, 10);
  }
  k.cyl(M.chrome(), 0.008, 0.008, 0.2, 0, 0.745, 0.33, 10, [0, 0, Math.PI / 2]);
  return front;
}

const tap = (k, x, y, z) => {
  k.cyl(M.chrome(), 0.028, 0.032, 0.04, x, y, z);
  k.tube(M.chrome(), [[x, y, z], [x, y + 0.24, z], [x, y + 0.27, z + 0.08], [x, y + 0.2, z + 0.16]], 0.014);
  k.box(M.chrome(), 0.09, 0.014, 0.02, x + 0.07, y + 0.05, z, 0.005);
};

// ── The pieces ──────────────────────────────────────────────────────────────
const BUILD = {
  sofa: (k) => seat(k, M.teal(), M.gold(), 1.86, 3),
  armchair: (k) => seat(k, M.ochre(), M.linen(), 0.9, 1),
  ottoman(k) {
    k.box(M.brick(), 0.62, 0.27, 0.62, 0, 0.12, 0, 0.09);
    for (const x of [-0.14, 0.14]) for (const z of [-0.14, 0.14]) k.ball(M.brick(), 0.02, x, 0.385, z, 1, 0.5, 1);
    k.torus(M.gold(), 0.01, 0.006, 0, 0.39, 0);
    k.legs(M.walnut(), 0.58, 0.58, 0.12);
  },
  coffeeTable(k) {
    k.box(M.oak(), 1.3, 0.055, 0.7, 0, 0.4, 0, 0.018);
    k.box(M.walnut(), 1.14, 0.035, 0.54, 0, 0.14, 0, 0.01);
    k.legs(M.walnut(), 1.24, 0.64, 0.4, 0, 0, 0.038);
    [['#8d2f2f', 0.3, 0.22], ['#2f5d8d', 0.27, 0.2], ['#e9e2d0', 0.25, 0.18]].forEach(([c, w, d], i) =>
      k.box(paintwork(c, 0.7, 0), w, 0.032, d, 0.28, 0.455 + i * 0.033, 0, 0.005, [0, i * 0.17 - 0.1, 0]));
    k.lathe(M.ceramic(), [[0, 0], [0.04, 0], [0.085, 0.02], [0.11, 0.07], [0.098, 0.07], [0.07, 0.025], [0, 0.018]], -0.3, 0.455, 0);
    for (const [x, z] of [[-0.33, -0.02], [-0.27, 0.03], [-0.29, -0.04]]) k.ball(paintwork('#e08b1e', 0.5, 0), 0.038, x, 0.515, z);
  },
  tv(k) {
    k.box(M.walnut(), 1.6, 0.42, 0.44, 0, 0.12, -0.18);
    k.legs(M.iron(), 1.52, 0.4, 0.12, 0, -0.18, 0.022);
    for (const x of [-0.52, 0, 0.52]) {
      k.box(M.mahogany(), 0.49, 0.34, 0.018, x, 0.16, 0.047, 0.004);
      k.ball(M.brass(), 0.014, x + 0.17, 0.33, 0.065);
    }
    k.box(M.black(), 0.34, 0.016, 0.2, 0, 0.54, -0.2, 0.006);
    k.box(M.black(), 0.06, 0.12, 0.03, 0, 0.55, -0.24);
    k.box(M.black(), 1.2, 0.69, 0.045, 0, 0.63, -0.23, 0.012);
    k.box(M.screen(), 1.16, 0.645, 0.006, 0, 0.655, -0.204, 0.002);
    k.ball(glowing('#4cff8a', 1.5), 0.005, 0.55, 0.64, -0.2);
  },
  oldTv(k) {
    k.box(M.oak(), 0.9, 0.5, 0.46, 0, 0.12, -0.17);
    k.legs(M.walnut(), 0.82, 0.4, 0.12, 0, -0.17);
    for (const x of [-0.21, 0.21]) {
      k.box(M.walnut(), 0.39, 0.3, 0.016, x, 0.22, 0.066, 0.004);
      k.ball(M.brass(), 0.013, x * 0.18, 0.37, 0.082);
    }
    k.box(M.mahogany(), 0.68, 0.48, 0.4, 0, 0.62, -0.2, 0.06);
    k.box(M.cream(), 0.45, 0.37, 0.012, -0.08, 0.675, 0.006, 0.05);
    k.box(M.screen(), 0.41, 0.33, 0.012, -0.08, 0.695, 0.012, 0.07);
    for (const y of [0.98, 0.9]) k.cyl(M.chrome(), 0.028, 0.028, 0.03, 0.24, y, 0.005, 18, [Math.PI / 2, 0, 0]);
    for (let i = 0; i < 5; i += 1) k.box(M.black(), 0.11, 0.008, 0.006, 0.24, 0.7 + i * 0.024, 0.002, 0.002);
    for (const s of [-1, 1]) k.tube(M.chrome(), [[s * 0.03, 1.09, -0.2], [s * 0.2, 1.35, -0.22]], 0.006, 4);
    k.ball(M.black(), 0.05, 0, 1.095, -0.2, 1, 0.45, 1);
  },
  bookcase(k) {
    k.box(M.walnut(), 1.66, 1.82, 0.025, 0, 0.04, -0.39);
    for (const x of [-0.82, 0, 0.82]) k.box(M.walnut(), 0.045, 1.86, 0.34, x, 0.02, -0.23);
    for (const y of [0.04, 0.49, 0.94, 1.39, 1.85]) k.box(M.walnut(), 1.69, 0.04, 0.35, 0, y, -0.225);
    let seed = 3;
    for (const y of [0.08, 0.53, 0.98, 1.43]) {
      k.books(-0.78, -0.1 - (seed % 3) * 0.08, y, -0.24, seed += 1);
      k.books(0.05, 0.78 - (seed % 4) * 0.07, y, -0.24, seed += 1);
    }
    k.lathe(M.clay(), [[0, 0], [0.05, 0], [0.075, 0.07], [0.04, 0.17], [0.05, 0.19], [0, 0.19]], 0.68, 1.89, -0.23);
  },
  shelf(k) {
    for (const x of [-0.39, 0.39]) for (const z of [-0.39, -0.09]) k.box(M.iron(), 0.028, 1.6, 0.028, x, 0, z, 0.006);
    [0.12, 0.6, 1.08, 1.56].forEach((y) => k.box(M.oak(), 0.84, 0.035, 0.34, 0, y, -0.24));
    k.books(-0.36, 0.05, 0.635, -0.24, 21);
    k.books(-0.1, 0.36, 1.115, -0.24, 22);
    k.lathe(M.ceramic(), [[0, 0], [0.04, 0], [0.085, 0.08], [0.05, 0.18], [0.03, 0.22], [0.038, 0.24], [0, 0.24]], 0.22, 0.635, -0.24);
    k.lathe(M.clay(), [[0, 0], [0.09, 0], [0.11, 0.13], [0, 0.13]], -0.2, 0.155, -0.24);
    k.box(M.sage(), 0.24, 0.16, 0.26, 0.2, 0.155, -0.24, 0.02);
    k.foliage(0.19, 1.6, -0.24, 10, 0.15, 0.2, 23);
    k.lathe(M.clay(), [[0, 0], [0.05, 0], [0.065, 0.08], [0, 0.08]], 0.19, 1.595, -0.24);
  },
  lowShelf(k) {
    k.box(M.oak(), 0.86, 0.72, 0.025, 0, 0.05, -0.39);
    for (const x of [-0.42, 0.42]) k.box(M.oak(), 0.035, 0.74, 0.34, x, 0.03, -0.23);
    for (const y of [0.05, 0.39, 0.76]) k.box(M.oak(), 0.9, 0.035, 0.36, 0, y, -0.225);
    k.books(-0.38, 0.2, 0.085, -0.24, 31);
    k.books(-0.38, 0.38, 0.425, -0.24, 32);
    k.lathe(M.ceramic(), [[0, 0], [0.055, 0], [0.075, 0.1], [0.064, 0.1], [0, 0.08]], 0.22, 0.795, -0.23);
    k.foliage(0.22, 0.88, -0.23, 11, 0.14, 0.2, 33);
    k.box(M.brass(), 0.15, 0.2, 0.012, -0.18, 0.795, -0.3, 0.004, [-0.16, 0, 0]);
    k.box(M.sky(), 0.12, 0.17, 0.006, -0.18, 0.81, -0.29, 0.002, [-0.16, 0, 0]);
  },
  lamp(k) {
    k.lathe(M.brass(), [[0, 0], [0.17, 0], [0.17, 0.018], [0.05, 0.035], [0, 0.04]], 0, 0, 0);
    k.cyl(M.brass(), 0.016, 0.016, 1.38, 0, 0.03, 0, 12);
    k.lathe(M.shade(), [[0.235, 1.3], [0.225, 1.31], [0.15, 1.6], [0.14, 1.605]], 0, 0, 0, 40);
    k.torus(M.brass(), 0.232, 0.007, 0, 1.302, 0);
    k.torus(M.brass(), 0.143, 0.006, 0, 1.603, 0);
    k.ball(glowing('#fff0c4', 2.2), 0.055, 0, 1.43, 0);
  },
  squareLamp(k) {
    k.box(M.iron(), 0.3, 0.03, 0.3, 0, 0, 0);
    for (const x of [-0.13, 0.13]) for (const z of [-0.13, 0.13]) k.box(M.walnut(), 0.028, 1.34, 0.028, x, 0.02, z, 0.006);
    k.box(M.shade(), 0.24, 0.62, 0.24, 0, 0.7, 0, 0.012);
    for (const y of [0.68, 1.32]) {
      for (const s of [-0.13, 0.13]) {
        k.box(M.walnut(), 0.29, 0.028, 0.028, 0, y, s, 0.004);
        k.box(M.walnut(), 0.028, 0.028, 0.29, s, y, 0, 0.004);
      }
    }
  },
  plant(k) {
    k.lathe(M.clay(), [[0, 0], [0.13, 0], [0.15, 0.02], [0.2, 0.34], [0.215, 0.36], [0.215, 0.4], [0.185, 0.4], [0.17, 0.35], [0, 0.35]], 0, 0, 0);
    k.cyl(M.soil(), 0.175, 0.175, 0.02, 0, 0.345, 0);
    k.foliage(0, 0.36, 0, 34, 0.33, 0.78, 41);
  },
  speaker(k) {
    k.box(M.walnut(), 0.4, 0.98, 0.34, 0, 0.08, -0.22, 0.03);
    k.legs(M.iron(), 0.36, 0.3, 0.08, 0, -0.22, 0.02);
    k.box(M.black(), 0.34, 0.9, 0.012, 0, 0.12, -0.046, 0.02);
    for (const [y, r] of [[0.34, 0.125], [0.65, 0.09], [0.9, 0.04]]) {
      k.torus(M.chrome(), r, 0.009, 0, y, -0.036, [0, 0, 0]);
      k.lathe(M.iron(), [[r, 0], [r * 0.7, -0.012], [r * 0.28, -0.022], [0, -0.01]].reverse(), 0, y, -0.03);
      k.ball(M.black(), r * 0.3, 0, y, -0.04, 1, 1, 0.5);
    }
  },
  radio(k) {
    k.box(M.oak(), 0.66, 0.46, 0.44, 0, 0.14, -0.18);
    k.legs(M.walnut(), 0.62, 0.4, 0.14, 0, -0.18);
    k.box(M.walnut(), 0.58, 0.18, 0.016, 0, 0.36, 0.047, 0.004);
    k.ball(M.brass(), 0.014, 0, 0.45, 0.063);
    k.box(M.mahogany(), 0.5, 0.3, 0.2, 0, 0.6, -0.2, 0.06);
    k.box(M.cream(), 0.26, 0.2, 0.012, -0.09, 0.65, -0.096, 0.03);
    for (let i = 0; i < 9; i += 1) k.box(M.brass(), 0.008, 0.18, 0.008, -0.19 + i * 0.025, 0.66, -0.087, 0.003);
    k.box(glowing('#ffd27a', 0.7), 0.13, 0.07, 0.008, 0.14, 0.76, -0.096, 0.004);
    k.box(M.black(), 0.004, 0.07, 0.004, 0.16, 0.76, -0.09, 0.001);
    for (const x of [0.1, 0.19]) k.cyl(M.brass(), 0.028, 0.028, 0.03, x, 0.66, -0.095, 18, [Math.PI / 2, 0, 0]);
    k.tube(M.chrome(), [[0.2, 0.9, -0.24], [0.34, 1.2, -0.26]], 0.005, 4);
  },

  fridge(k) {
    k.box(M.steel(), 0.78, 1.82, 0.68, 0, 0.03, -0.05, 0.05);
    k.box(M.black(), 0.76, 0.012, 0.02, 0, 1.22, 0.29, 0.002);
    k.box(M.steel(), 0.76, 0.6, 0.03, 0, 1.235, 0.295, 0.015);
    k.box(M.steel(), 0.76, 1.15, 0.03, 0, 0.06, 0.295, 0.015);
    for (const [y, h] of [[1.3, 0.38], [0.62, 0.52]]) k.tube(M.chrome(), [[-0.29, y, 0.31], [-0.29, y + 0.04, 0.355], [-0.29, y + h - 0.04, 0.355], [-0.29, y + h, 0.31]], 0.016);
    k.box(M.black(), 0.16, 0.2, 0.008, 0.12, 0.86, 0.312, 0.02);
    k.box(glowing('#7fd4ff', 0.8), 0.1, 0.04, 0.004, 0.12, 0.99, 0.317, 0.004);
  },
  stove(k) {
    k.box(M.steel(), 0.82, 0.86, 0.62, 0, 0.03, -0.06, 0.025);
    k.box(M.black(), 0.82, 0.03, 0.62, 0, 0.89, -0.06, 0.008);
    for (const x of [-0.2, 0.2]) {
      for (const z of [-0.2, 0.08]) {
        k.cyl(M.iron(), 0.07, 0.075, 0.018, x, 0.92, z);
        k.cyl(M.brass(), 0.032, 0.035, 0.026, x, 0.92, z);
        for (let i = 0; i < 4; i += 1) k.box(M.black(), 0.17, 0.016, 0.014, x, 0.945, z, 0.004, [0, (i * Math.PI) / 4, 0]);
      }
    }
    k.box(M.black(), 0.66, 0.44, 0.014, 0, 0.16, 0.253, 0.015);
    k.box(M.screen(), 0.54, 0.3, 0.008, 0, 0.22, 0.263, 0.008);
    k.cyl(M.chrome(), 0.015, 0.015, 0.6, 0, 0.625, 0.29, 12, [0, 0, Math.PI / 2]);
    for (let i = 0; i < 5; i += 1) k.cyl(M.black(), 0.028, 0.03, 0.035, -0.28 + i * 0.14, 0.76, 0.255, 18, [Math.PI / 2, 0, 0]);
    k.box(M.steel(), 0.82, 0.16, 0.03, 0, 0.9, -0.36, 0.008);
    k.lathe(M.chrome(), [[0, 0], [0.085, 0], [0.095, 0.09], [0.09, 0.1], [0, 0.11]], -0.2, 0.95, 0.08);
    k.box(M.black(), 0.13, 0.016, 0.022, -0.33, 1.03, 0.08, 0.006);
  },
  sink(k) {
    counter(k);
    k.box(M.steel(), 0.66, 0.012, 0.46, 0, 0.915, 0.02, 0.004);
    k.box(M.iron(), 0.44, 0.006, 0.34, -0.06, 0.928, 0.04, 0.05);
    k.box(M.water(), 0.4, 0.004, 0.3, -0.06, 0.933, 0.04, 0.05);
    for (const [x, w, d] of [[-0.06, 0.48, 0.025], [-0.06, 0.48, 0.025]]) k.box(M.steel(), w, 0.025, d, x, 0.92, d > 0.1 ? 0 : 0.225, 0.01);
    tap(k, -0.06, 0.925, -0.2);
    for (let i = 0; i < 3; i += 1) k.cyl(M.ceramic(), 0.08, 0.08, 0.012, 0.27, 0.99, -0.05 + i * 0.07, 28, [Math.PI / 2 - 0.25, 0, 0]);
  },
  drawers(k) {
    k.box(M.black(), 0.82, 0.08, 0.54, 0, 0, -0.02);
    k.box(M.oak(), 0.9, 0.79, 0.6, 0, 0.08, 0, 0.008);
    k.box(M.walnut(), 0.94, 0.045, 0.64, 0, 0.87, 0.01);
    for (let i = 0; i < 4; i += 1) {
      k.box(M.oak(), 0.84, 0.175, 0.022, 0, 0.1 + i * 0.19, 0.305, 0.006);
      k.cyl(M.iron(), 0.01, 0.01, 0.24, 0, 0.2 + i * 0.19, 0.34, 10, [0, 0, Math.PI / 2]);
    }
    for (const [x, c] of [[-0.25, '#8d2f2f'], [-0.12, '#c99a3c'], [0.01, '#2f7a4b']]) {
      k.cyl(M.glass(), 0.052, 0.052, 0.15, x, 0.916, -0.12);
      k.cyl(paintwork(c, 0.9, 0), 0.047, 0.047, 0.1, x, 0.918, -0.12);
      k.cyl(M.walnut(), 0.055, 0.055, 0.025, x, 1.066, -0.12);
    }
  },
  microwave(k) {
    counter(k);
    k.box(M.black(), 0.66, 0.36, 0.42, 0, 0.93, -0.05, 0.025);
    k.box(M.screen(), 0.42, 0.26, 0.008, -0.08, 0.98, 0.163, 0.01);
    k.box(M.glass(), 0.38, 0.22, 0.006, -0.08, 1.0, 0.17, 0.008);
    k.cyl(M.chrome(), 0.012, 0.012, 0.26, 0.16, 0.98, 0.185, 10);
    k.box(glowing('#6dffb0', 0.9), 0.09, 0.035, 0.004, 0.25, 1.2, 0.163, 0.003);
    for (let i = 0; i < 9; i += 1) k.cyl(M.chrome(), 0.011, 0.011, 0.012, 0.22 + (i % 3) * 0.033, 1.0 + Math.floor(i / 3) * 0.05, 0.158, 10, [Math.PI / 2, 0, 0]);
  },
  coffeeMachine(k) {
    counter(k);
    k.box(M.brick(), 0.3, 0.06, 0.34, 0, 0.915, -0.03, 0.02);
    k.box(paintwork('#8f2f28', 0.25, 0.3), 0.3, 0.34, 0.14, 0, 0.97, -0.15, 0.035);
    k.box(paintwork('#8f2f28', 0.25, 0.3), 0.32, 0.12, 0.34, 0, 1.27, -0.04, 0.045);
    k.cyl(M.chrome(), 0.052, 0.052, 0.035, 0, 1.235, 0.04);
    k.cyl(M.chrome(), 0.015, 0.012, 0.05, 0, 1.19, 0.04, 10);
    k.box(M.black(), 0.035, 0.02, 0.15, 0, 1.215, 0.13, 0.008);
    k.lathe(M.ceramic(), [[0, 0], [0.028, 0], [0.042, 0.065], [0.036, 0.065], [0, 0.012]], 0, 0.975, 0.04);
    k.torus(M.ceramic(), 0.018, 0.005, 0.048, 1.01, 0.04, [0, 0, -Math.PI / 2], Math.PI);
    k.box(M.chrome(), 0.24, 0.012, 0.18, 0, 0.966, 0.03, 0.004);
    for (const x of [-0.08, 0.08]) k.cyl(M.chrome(), 0.022, 0.022, 0.02, x, 1.33, 0.13, 16, [Math.PI / 2, 0, 0]);
  },
  blender(k) {
    counter(k);
    k.lathe(M.black(), [[0, 0], [0.11, 0], [0.115, 0.02], [0.09, 0.13], [0.065, 0.14], [0, 0.14]], 0, 0.915, -0.03);
    k.cyl(M.chrome(), 0.03, 0.03, 0.025, 0, 0.965, 0.07, 16, [Math.PI / 2, 0, 0]);
    k.lathe(M.glass(), [[0.055, 0], [0.066, 0.05], [0.092, 0.26], [0.096, 0.27]], 0, 1.055, -0.03);
    k.lathe(paintwork('#e8732a', 0.4, 0), [[0, 0], [0.052, 0], [0.074, 0.15], [0, 0.152]], 0, 1.06, -0.03);
    k.cyl(M.black(), 0.098, 0.098, 0.035, 0, 1.325, -0.03);
    k.cyl(M.black(), 0.035, 0.035, 0.025, 0, 1.36, -0.03, 16);
    k.tube(M.black(), [[0.085, 1.29, -0.03], [0.16, 1.24, -0.03], [0.14, 1.12, -0.03], [0.07, 1.1, -0.03]], 0.014);
    for (const x of [-0.28, -0.2]) k.ball(paintwork('#f08c1e', 0.55, 0), 0.05, x, 0.965, 0.1);
  },
  trash(k) {
    k.lathe(M.steel(), [[0, 0], [0.17, 0], [0.18, 0.02], [0.205, 0.56], [0, 0.56]], 0, 0, 0);
    k.torus(M.black(), 0.206, 0.012, 0, 0.56, 0);
    k.ball(M.steel(), 0.205, 0, 0.565, 0, 1, 0.34, 1);
    k.ball(M.black(), 0.03, 0, 0.64, 0, 1, 0.7, 1);
    k.box(M.black(), 0.12, 0.022, 0.09, 0, 0.01, 0.2, 0.008);
  },
  stool(k) {
    k.cyl(M.brick(), 0.19, 0.19, 0.07, 0, 0.72, 0, 32);
    k.torus(M.brick(), 0.165, 0.028, 0, 0.785, 0);
    k.ball(M.brick(), 0.165, 0, 0.78, 0, 1, 0.2, 1);
    for (let i = 0; i < 4; i += 1) {
      const a = Math.PI / 4 + (i * Math.PI) / 2;
      k.tube(M.iron(), [[Math.cos(a) * 0.12, 0.72, Math.sin(a) * 0.12], [Math.cos(a) * 0.23, 0, Math.sin(a) * 0.23]], 0.018, 4);
    }
    k.torus(M.chrome(), 0.19, 0.014, 0, 0.25, 0);
  },

  bed: (k) => bed(k, 1.66, M.plum(), 2),
  singleBed: (k) => bed(k, 0.88, M.sky(), 1),
  nightstand(k) {
    k.box(M.walnut(), 0.56, 0.46, 0.44, 0, 0.12, -0.18);
    k.legs(M.walnut(), 0.54, 0.42, 0.12, 0, -0.18, 0.026);
    for (const y of [0.15, 0.36]) {
      k.box(M.oak(), 0.5, 0.18, 0.018, 0, y, 0.047, 0.005);
      k.ball(M.brass(), 0.016, 0, y + 0.09, 0.066);
    }
    k.lathe(M.ceramic(), [[0, 0], [0.065, 0], [0.04, 0.03], [0.055, 0.1], [0.015, 0.16], [0, 0.16]], -0.12, 0.58, -0.2);
    k.lathe(M.shade(), [[0.11, 0.15], [0.07, 0.28]], -0.12, 0.58, -0.2);
    k.box(M.black(), 0.13, 0.09, 0.05, 0.13, 0.58, -0.17, 0.015);
    k.box(glowing('#ff5b4a', 0.9), 0.09, 0.035, 0.004, 0.13, 0.61, -0.142, 0.003);
  },
  wardrobe(k) {
    k.box(M.mahogany(), 0.92, 1.9, 0.56, 0, 0.08, -0.13, 0.015);
    k.box(M.walnut(), 0.98, 0.07, 0.62, 0, 1.98, -0.12, 0.02);
    k.box(M.walnut(), 0.96, 0.08, 0.6, 0, 0, -0.12, 0.01);
    for (const s of [-1, 1]) {
      k.box(M.mahogany(), 0.43, 1.4, 0.02, s * 0.222, 0.5, 0.155, 0.006);
      k.box(M.walnut(), 0.33, 1.26, 0.012, s * 0.222, 0.57, 0.167, 0.004);
      k.cyl(M.brass(), 0.01, 0.01, 0.17, s * 0.04, 1.12, 0.19, 10);
    }
    k.box(M.walnut(), 0.84, 0.3, 0.02, 0, 0.14, 0.155, 0.006);
    for (const x of [-0.2, 0.2]) k.ball(M.brass(), 0.018, x, 0.29, 0.178);
  },
  desk(k) {
    k.box(M.oak(), 1.6, 0.045, 0.68, 0, 0.72, -0.06);
    k.box(M.walnut(), 0.44, 0.66, 0.6, 0.55, 0.05, -0.08);
    for (let i = 0; i < 3; i += 1) {
      k.box(M.oak(), 0.39, 0.19, 0.018, 0.55, 0.09 + i * 0.205, 0.228, 0.005);
      k.cyl(M.iron(), 0.008, 0.008, 0.14, 0.55, 0.19 + i * 0.205, 0.25, 8, [0, 0, Math.PI / 2]);
    }
    for (const z of [-0.36, 0.22]) k.box(M.iron(), 0.05, 0.72, 0.05, -0.74, 0, z, 0.008);
    k.box(M.steel(), 0.4, 0.016, 0.28, -0.1, 0.765, -0.02, 0.006);
    k.box(M.black(), 0.34, 0.004, 0.14, -0.1, 0.781, -0.05, 0.002);
    k.box(M.steel(), 0.4, 0.27, 0.012, -0.1, 0.775, -0.2, 0.006, [-0.18, 0, 0]);
    k.box(glowing('#3f6fb0', 0.55), 0.36, 0.23, 0.003, -0.1, 0.795, -0.19, 0.002, [-0.18, 0, 0]);
    k.lathe(M.ceramic(), [[0, 0], [0.035, 0], [0.042, 0.09], [0.035, 0.09], [0, 0.015]], 0.3, 0.765, 0.08);
    k.cyl(M.iron(), 0.07, 0.08, 0.02, -0.6, 0.765, -0.24);
    k.tube(M.iron(), [[-0.6, 0.78, -0.24], [-0.66, 1.05, -0.28], [-0.5, 1.16, -0.16]], 0.011);
    k.lathe(M.brick(), [[0.085, 0], [0.04, 0.09], [0, 0.095]], -0.49, 1.09, -0.15);
  },
  deskChair(k) {
    for (let i = 0; i < 5; i += 1) {
      const a = (i * Math.PI * 2) / 5;
      k.tube(M.black(), [[0, 0.1, 0], [Math.cos(a) * 0.3, 0.07, Math.sin(a) * 0.3]], 0.022, 3);
      k.ball(M.black(), 0.035, Math.cos(a) * 0.3, 0.035, Math.sin(a) * 0.3);
    }
    k.cyl(M.chrome(), 0.028, 0.036, 0.34, 0, 0.1, 0);
    k.box(M.slate(), 0.5, 0.09, 0.48, 0, 0.44, 0.02, 0.04);
    k.tube(M.black(), [[0, 0.47, -0.18], [0, 0.52, -0.27], [0, 0.72, -0.27]], 0.022);
    k.box(M.slate(), 0.46, 0.56, 0.08, 0, 0.66, -0.25, 0.038, [-0.07, 0, 0]);
    for (const s of [-1, 1]) {
      k.tube(M.black(), [[s * 0.22, 0.47, -0.05], [s * 0.29, 0.55, -0.05], [s * 0.29, 0.68, -0.05]], 0.016);
      k.box(M.black(), 0.065, 0.035, 0.28, s * 0.29, 0.68, 0.01, 0.015);
    }
  },
  coatRack(k) {
    k.cyl(M.walnut(), 0.028, 0.034, 1.72, 0, 0.04, 0);
    for (let i = 0; i < 4; i += 1) {
      const a = (i * Math.PI) / 2 + 0.4;
      const c = Math.cos(a);
      const s = Math.sin(a);
      k.tube(M.walnut(), [[0, 0.3, 0], [c * 0.16, 0.16, s * 0.16], [c * 0.28, 0.02, s * 0.28]], 0.022);
      k.tube(M.brass(), [[0, 1.58, 0], [c * 0.13, 1.58, s * 0.13], [c * 0.17, 1.68, s * 0.17]], 0.012);
      k.ball(M.brass(), 0.02, c * 0.17, 1.69, s * 0.17);
    }
    k.ball(M.walnut(), 0.045, 0, 1.79, 0);
    k.lathe(M.red(), [[0.13, 0], [0.15, 0.2], [0.09, 0.52], [0.035, 0.6], [0, 0.6]], 0.11, 1.0, 0.07);
    k.lathe(M.gold(), [[0.13, 0], [0.1, 0.02], [0.075, 0.09], [0, 0.11]], -0.12, 1.66, -0.06);
  },
  bear(k) {
    k.ball(M.fur(), 0.2, 0, 0.22, 0, 1, 1.12, 0.9);
    k.ball(M.muzzle(), 0.13, 0, 0.21, 0.09, 0.9, 1.05, 0.7);
    k.ball(M.fur(), 0.16, 0, 0.55, 0.01);
    k.ball(M.muzzle(), 0.072, 0, 0.51, 0.14, 1.1, 0.85, 0.9);
    k.ball(M.black(), 0.022, 0, 0.535, 0.205);
    for (const s of [-1, 1]) {
      k.ball(M.black(), 0.017, s * 0.058, 0.59, 0.152);
      k.ball(M.fur(), 0.065, s * 0.12, 0.69, 0, 1, 1, 0.6);
      k.ball(M.muzzle(), 0.035, s * 0.12, 0.69, 0.032, 1, 1, 0.4);
      k.ball(M.fur(), 0.075, s * 0.2, 0.3, 0.05, 0.85, 1.6, 0.85);
      k.ball(M.fur(), 0.095, s * 0.15, 0.085, 0.14, 0.95, 0.9, 1.5);
      k.ball(M.muzzle(), 0.055, s * 0.15, 0.085, 0.27, 1, 1, 0.3);
    }
    k.torus(M.red(), 0.105, 0.022, 0, 0.42, 0.01);
    k.box(M.red(), 0.08, 0.05, 0.04, 0, 0.385, 0.13, 0.018);
  },

  toilet(k) {
    k.box(M.ceramic(), 0.46, 0.38, 0.19, 0, 0.42, -0.3, 0.04);
    k.box(M.ceramic(), 0.5, 0.04, 0.22, 0, 0.8, -0.3, 0.018);
    k.cyl(M.chrome(), 0.022, 0.022, 0.02, 0, 0.84, -0.3);
    k.lathe(M.ceramic(), [[0, 0], [0.13, 0], [0.14, 0.03], [0.1, 0.16], [0.15, 0.3], [0.21, 0.41], [0.2, 0.43], [0.15, 0.4], [0.07, 0.3], [0, 0.28]], 0, 0, -0.02, 40);
    k.cyl(M.water(), 0.11, 0.11, 0.004, 0, 0.32, -0.02);
    k.torus(M.white(), 0.175, 0.032, 0, 0.445, 0);
    k.box(M.white(), 0.4, 0.42, 0.028, 0, 0.47, -0.19, 0.014, [-0.08, 0, 0]);
    k.box(M.ceramic(), 0.24, 0.34, 0.2, 0, 0.04, -0.24, 0.05);
  },
  tub(k) {
    k.box(M.ceramic(), 1.72, 0.1, 0.72, 0, 0.1, -0.04, 0.045);
    for (const z of [-0.36, 0.28]) k.box(M.ceramic(), 1.72, 0.42, 0.09, 0, 0.14, z, 0.045);
    for (const x of [-0.82, 0.82]) k.box(M.ceramic(), 0.09, 0.42, 0.68, x, 0.14, -0.04, 0.045);
    for (const z of [-0.36, 0.28]) k.box(M.ceramic(), 1.8, 0.05, 0.13, 0, 0.55, z, 0.024);
    for (const x of [-0.82, 0.82]) k.box(M.ceramic(), 0.13, 0.05, 0.74, x, 0.55, -0.04, 0.024);
    k.box(M.water(), 1.55, 0.006, 0.55, 0, 0.4, -0.04, 0.003);
    for (const x of [-0.72, 0.72]) for (const z of [-0.3, 0.22]) k.ball(M.brass(), 0.06, x, 0.055, z, 1, 0.95, 1);
    tap(k, -0.6, 0.6, -0.36);
    const rng = makeRng(61);
    for (let i = 0; i < 46; i += 1) k.ball(M.ceramic(), 0.022 + rng.next() * 0.035, 0.25 + rng.next() * 0.45, 0.41 + rng.next() * 0.025, -0.24 + rng.next() * 0.4, 1, 0.7, 1);
  },
  shower(k) {
    k.box(M.ceramic(), 0.92, 0.09, 0.82, 0, 0, -0.01, 0.03);
    k.cyl(M.chrome(), 0.035, 0.035, 0.004, 0, 0.09, 0);
    for (const [x, z] of [[-0.44, -0.4], [0.44, -0.4], [-0.44, 0.38], [0.44, 0.38]]) k.box(M.chrome(), 0.028, 1.9, 0.028, x, 0.08, z, 0.008);
    k.box(M.glass(), 0.86, 1.82, 0.008, 0, 0.1, -0.41, 0.002);
    k.box(M.glass(), 0.008, 1.82, 0.76, -0.445, 0.1, -0.01, 0.002);
    for (const z of [-0.4, 0.38]) k.box(M.chrome(), 0.9, 0.028, 0.028, 0, 1.97, z, 0.008);
    for (const x of [-0.44, 0.44]) k.box(M.chrome(), 0.028, 0.028, 0.8, x, 1.97, -0.01, 0.008);
    k.tube(M.chrome(), [[0.2, 0.9, -0.38], [0.2, 1.8, -0.38], [0.2, 1.9, -0.28], [0.2, 1.87, -0.18]], 0.014);
    k.lathe(M.chrome(), [[0.085, 0], [0.04, 0.035], [0, 0.04]], 0.2, 1.83, -0.17);
    k.cyl(M.chrome(), 0.055, 0.055, 0.03, 0.2, 1.05, -0.385, 20, [Math.PI / 2, 0, 0]);
    k.box(M.chrome(), 0.11, 0.018, 0.02, 0.2, 1.07, -0.35, 0.007);
    for (const [x, c] of [[-0.25, '#2f8f6a'], [-0.15, '#c9563f']]) k.cyl(paintwork(c, 0.35, 0), 0.032, 0.032, 0.17, x, 1.1, -0.37, 14);
    k.box(M.glass(), 0.3, 0.012, 0.09, -0.2, 1.085, -0.37, 0.004);
  },
  basin(k) {
    k.lathe(M.ceramic(), [[0, 0], [0.13, 0], [0.1, 0.08], [0.075, 0.45], [0.11, 0.72], [0, 0.72]], 0, 0, -0.2);
    k.lathe(M.ceramic(), [[0, 0.72], [0.12, 0.72], [0.25, 0.8], [0.3, 0.87], [0.285, 0.885], [0.24, 0.86], [0.16, 0.81], [0, 0.79]], 0, 0, -0.14, 44);
    k.box(M.ceramic(), 0.52, 0.06, 0.13, 0, 0.83, -0.37, 0.02);
    tap(k, 0, 0.89, -0.35);
    k.cyl(M.chrome(), 0.025, 0.025, 0.004, 0, 0.793, -0.14);
    k.box(M.brass(), 0.52, 0.72, 0.022, 0, 1.12, -0.4, 0.008);
    k.box(paintwork('#cfe3ee', 0.02, 1), 0.46, 0.66, 0.006, 0, 1.15, -0.385, 0.002);
    k.box(M.sky(), 0.1, 0.028, 0.07, 0.17, 0.89, -0.36, 0.012);
  },
  washer: (k) => machine(k, M.white(), true),
  dryer: (k) => machine(k, M.steel(), false),
  bathCabinet(k) {
    k.box(M.white(), 0.66, 1.4, 0.3, 0, 0.14, -0.26, 0.02);
    k.legs(M.chrome(), 0.62, 0.28, 0.14, 0, -0.26, 0.022);
    for (const s of [-1, 1]) {
      k.box(M.white(), 0.31, 0.62, 0.018, s * 0.16, 0.18, -0.1, 0.006);
      k.cyl(M.chrome(), 0.008, 0.008, 0.11, s * 0.035, 0.46, -0.082, 8);
    }
    for (const y of [0.86, 1.18]) k.box(M.white(), 0.62, 0.02, 0.28, 0, y, -0.24, 0.004);
    ['#f3efe6', '#2f7f86', '#e0b450'].forEach((c, i) => k.cyl(cloth(c), 0.055, 0.055, 0.24, -0.17 + i * 0.17, 0.88, -0.14, 16, [Math.PI / 2, 0, 0]));
    for (const [x, c, h] of [[-0.18, '#c9563f', 0.19], [-0.06, '#3d86b8', 0.14], [0.08, '#4f8d68', 0.22]]) {
      k.cyl(paintwork(c, 0.3, 0), 0.04, 0.04, h, x, 1.2, -0.17, 14);
      k.cyl(M.white(), 0.018, 0.018, 0.035, x, 1.2 + h, -0.17, 10);
    }
  },

  diningTable(k) {
    k.box(M.mahogany(), 1.62, 0.055, 0.86, 0, 0.72, 0, 0.016);
    k.box(M.walnut(), 1.42, 0.08, 0.68, 0, 0.64, 0, 0.006);
    for (const x of [-0.7, 0.7]) for (const z of [-0.33, 0.33]) k.lathe(M.walnut(), [[0, 0], [0.028, 0], [0.04, 0.08], [0.028, 0.14], [0.046, 0.5], [0.042, 0.72], [0, 0.72]], x, 0, z, 18);
    k.box(M.red(), 1.2, 0.006, 0.42, 0, 0.775, 0, 0.002);
    for (const x of [-0.5, 0.5]) {
      k.lathe(M.ceramic(), [[0, 0], [0.09, 0], [0.14, 0.018], [0.13, 0.024], [0.085, 0.01], [0, 0.008]], x, 0.781, 0.16);
      k.lathe(M.glass(), [[0, 0], [0.028, 0], [0.035, 0.11]], x + 0.19, 0.781, 0.08);
      k.box(M.chrome(), 0.016, 0.005, 0.18, x - 0.17, 0.781, 0.16, 0.002);
    }
    k.lathe(M.clay(), [[0, 0], [0.05, 0], [0.085, 0.08], [0.04, 0.17], [0.052, 0.19], [0, 0.19]], 0, 0.781, -0.05);
    k.foliage(0, 0.95, -0.05, 9, 0.13, 0.2, 71);
  },
  chair(k) {
    chairFrame(k);
    k.box(M.oak(), 0.46, 0.045, 0.45, 0, 0.45, 0.01, 0.012);
    for (const x of [-0.1, 0, 0.1]) k.box(M.walnut(), 0.04, 0.36, 0.018, x, 0.52, -0.2, 0.006);
  },
  cushionChair(k) {
    chairFrame(k);
    k.box(M.walnut(), 0.46, 0.035, 0.45, 0, 0.45, 0.01);
    k.box(M.sage(), 0.43, 0.075, 0.42, 0, 0.48, 0.015, 0.035);
    k.box(M.sage(), 0.36, 0.27, 0.06, 0, 0.62, -0.19, 0.028);
  },
};

function chairFrame(k) {
  for (const x of [-0.2, 0.2]) {
    k.cyl(M.walnut(), 0.024, 0.018, 0.46, x, 0, 0.2, 12);
    k.tube(M.walnut(), [[x, 0, -0.22], [x, 0.45, -0.19], [x, 0.95, -0.23]], 0.022);
    k.box(M.walnut(), 0.02, 0.025, 0.4, x, 0.18, 0, 0.006);
  }
  k.box(M.walnut(), 0.46, 0.085, 0.032, 0, 0.87, -0.225, 0.014);
}

function bed(k, width, cover, pillows) {
  k.box(M.walnut(), width + 0.1, 0.22, 1.9, 0, 0.1, 0, 0.02);
  k.legs(M.walnut(), width + 0.08, 1.86, 0.1, 0, 0, 0.04);
  k.box(M.linen(), width, 0.2, 1.82, 0, 0.29, 0.01, 0.07);
  k.box(cover, width + 0.05, 0.1, 1.25, 0, 0.42, 0.31, 0.045);
  k.box(M.linen(), width + 0.06, 0.035, 0.2, 0, 0.505, -0.3, 0.016);
  k.box(M.gold(), width + 0.065, 0.022, 0.16, 0, 0.515, 0.62, 0.01);
  for (let i = 0; i < pillows; i += 1) {
    const x = pillows > 1 ? (i - 0.5) * (width / 2) : 0;
    k.box(M.linen(), Math.min(0.6, width / pillows - 0.12), 0.16, 0.38, x, 0.46, -0.66, 0.075, [0.12, (i - 0.4) * 0.08, 0]);
  }
  k.box(M.mahogany(), width + 0.14, 0.9, 0.09, 0, 0.1, -0.92, 0.035);
  k.box(cover, width - 0.1, 0.34, 0.035, 0, 0.6, -0.862, 0.016);
  k.box(M.mahogany(), width + 0.14, 0.42, 0.07, 0, 0.08, 0.94, 0.03);
}

function machine(k, body, washer) {
  k.box(body, 0.8, 0.95, 0.66, 0, 0.03, -0.05, 0.035);
  k.box(M.black(), 0.76, 0.13, 0.012, 0, 0.82, 0.285, 0.008);
  k.cyl(M.chrome(), 0.045, 0.045, 0.04, 0.2, 0.84, 0.295, 24, [Math.PI / 2, 0, 0]);
  k.box(glowing(washer ? '#6fd4ff' : '#ffb35a', 0.8), 0.14, 0.045, 0.004, -0.04, 0.865, 0.294, 0.004);
  k.box(M.white(), 0.18, 0.085, 0.006, -0.27, 0.845, 0.293, 0.004);
  k.torus(M.chrome(), 0.235, 0.038, 0, 0.45, 0.295, [0, 0, 0]);
  k.lathe(M.glass(), [[0.2, 0], [0.15, 0.05], [0, 0.065]].map(([r, y]) => [r, y]), 0, 0.45, 0.29);
  k.cyl(M.iron(), 0.2, 0.2, 0.01, 0, 0.445, 0.283, 32, [Math.PI / 2, 0, 0]);
  if (washer) for (const [x, y, c] of [[-0.08, 0.36, '#c9563f'], [0.05, 0.33, '#3d86b8'], [0.09, 0.42, '#e0b450']]) k.ball(cloth(c), 0.07, x, y, 0.293, 1, 0.75, 0.2);
  else for (let i = 0; i < 6; i += 1) k.box(M.black(), 0.3, 0.008, 0.006, 0, 0.09 + i * 0.018, 0.286, 0.002);
  k.box(M.chrome(), 0.035, 0.14, 0.04, 0.27, 0.39, 0.31, 0.012);
}

// ── Building ────────────────────────────────────────────────────────────────
const built = new Map();
function assemble(id) {
  const k = pieces();
  BUILD[id](k);
  const byMaterial = new Map();
  for (const { geo, material } of k.list) {
    const flat = geo.index ? geo.toNonIndexed() : geo;
    if (!byMaterial.has(material)) byMaterial.set(material, []);
    byMaterial.get(material).push(flat);
  }
  const def = ITEMS[id];
  const list = [...byMaterial].map(([material, geos]) => {
    const geo = T.mergeGeometries(geos);
    projectUVs(geo);
    return [material, geo];
  });
  // Keep every piece inside its cells; wall pieces end just short of the wall.
  const box = new T.Box3();
  for (const [, geo] of list) {
    geo.computeBoundingBox();
    box.union(geo.boundingBox);
  }
  const fit = Math.min(1, (def.w - 0.08) / (box.max.x - box.min.x), (def.d - 0.06) / (box.max.z - box.min.z));
  const push = def.wall ? -def.d / 2 + 0.09 - box.min.z * fit : (-(box.min.z + box.max.z) / 2) * fit;
  for (const [, geo] of list) {
    geo.scale(fit, fit, fit).translate((-(box.min.x + box.max.x) / 2) * fit, 0, push);
    geo.computeBoundingBox();
    geo.computeBoundingSphere();
    geo.userData.keep = true;
  }
  return list;
}

export const hasFurniture = (id) => id in BUILD;
export function furniture(id) {
  if (!built.has(id)) built.set(id, assemble(id));
  const g = new T.Group();
  for (const [material, geo] of built.get(id)) {
    const m = new T.Mesh(geo, material);
    m.castShadow = !material.transparent;
    m.receiveShadow = true;
    g.add(m);
  }
  g.userData.id = id;
  return g;
}
