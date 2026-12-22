// The things of the ceremony: jebena, sini, rekebot, mukecha and zenezena, brazier, pan and beans.
// Real size in metres, standing on y = 0. Sizes match what the mini games expect.
import { T } from './engine.mjs';
import { makeRng } from './levels.mjs';
import { blackClay, coffeeSurface, hammeredIron, porcelain, siniBand, terracotta, wood } from './surfaces.mjs';

const beans = new Map();
// A coffee bean: a flattened oval with the crease down its face.
export function beanGeometry(r) {
  if (!beans.has(r)) {
    const geo = new T.SphereGeometry(r, 16, 12);
    const p = geo.attributes.position;
    for (let i = 0; i < p.count; i += 1) {
      const x = p.getX(i) / r;
      const z = p.getZ(i) / r;
      let y = (p.getY(i) / r) * 0.68;
      if (y > 0) {
        const wave = x - Math.sin(z * 2.6) * 0.09;
        y = y * 0.8 - 0.3 * Math.exp(-((wave / 0.13) ** 2)) * Math.max(0, 1 - z * z);
      }
      p.setXYZ(i, x * r, y * r, z * r * 1.3);
    }
    geo.computeVertexNormals();
    geo.userData.keep = true;
    beans.set(r, geo);
  }
  return beans.get(r);
}

// A tube that changes thickness along its length (spouts, handles, fibres).
function taper(points, radii, segments = 28, sides = 10) {
  const curve = new T.CatmullRomCurve3(points.map((p) => new T.Vector3(...p)));
  const geo = new T.TubeGeometry(curve, segments, 1, sides);
  const pos = geo.attributes.position;
  const v = new T.Vector3();
  for (let i = 0; i <= segments; i += 1) {
    const t = i / segments;
    const k = Math.min(radii.length - 2, Math.floor(t * (radii.length - 1)));
    const r = radii[k] + (radii[k + 1] - radii[k]) * (t * (radii.length - 1) - k);
    const centre = curve.getPointAt(t);
    for (let j = 0; j <= sides; j += 1) {
      const at = i * (sides + 1) + j;
      v.fromBufferAttribute(pos, at).sub(centre).multiplyScalar(r).add(centre);
      pos.setXYZ(at, v.x, v.y, v.z);
    }
  }
  return geo;
}

export function wares({ mesh, lathe, mat, group }) {
  const tapered = (key, pts, radii, material) => mesh(key, () => taper(pts, radii), material);
  const torus = (key, r, t, material, y) => mesh(key, () => new T.TorusGeometry(r, t, 6, 40).rotateX(Math.PI / 2), material, 0, y, 0);
  // A smooth turned profile: the listed points are joined by a curve before turning.
  const turned = (key, pts, material, seg = 40) => mesh(key, () => {
    const curve = new T.CatmullRomCurve3(pts.map(([r, y]) => new T.Vector3(r, y, 0)), false, 'centripetal');
    return new T.LatheGeometry(curve.getPoints(pts.length * 3).map((p) => new T.Vector2(Math.max(0, p.x), p.y)), seg);
  }, material);
  const ball = (key, r, material, x, y, z) => mesh(key, () => new T.SphereGeometry(r, 24, 16), material, x, y, z);
  // Merges a group of small meshes into one mesh per material (one draw call each), built once.
  const merged = new Map();
  const bake = (key, make) => {
    if (!merged.has(key)) {
      const byMaterial = new Map();
      const root = make();
      root.updateMatrixWorld(true);
      root.traverse((o) => {
        if (!o.isMesh) return;
        if (!byMaterial.has(o.material)) byMaterial.set(o.material, []);
        byMaterial.get(o.material).push(o.geometry.clone().applyMatrix4(o.matrixWorld));
      });
      merged.set(key, [...byMaterial].map(([material, list]) => {
        const geo = T.mergeGeometries(list);
        geo.userData.keep = true;
        return [material, geo];
      }));
    }
    return group(...merged.get(key).map(([material, geo], i) => mesh(`${key}:${i}`, () => geo, material)));
  };

  const kit = {
    jebena() {
      const clay = blackClay();
      const body = turned('w:jebena', [
        [0, 0.004], [0.052, 0.004], [0.06, 0], [0.07, 0.004], [0.104, 0.028], [0.128, 0.072], [0.129, 0.11], [0.112, 0.15],
        [0.076, 0.188], [0.044, 0.212], [0.031, 0.245], [0.029, 0.29], [0.031, 0.328], [0.043, 0.348], [0.045, 0.355],
        [0.036, 0.358], [0.024, 0.34], [0.021, 0.28], [0.022, 0.23],
      ], clay);
      const g = group(body);
      // Incised rings at the shoulder and the throat.
      g.add(torus('w:jebR1', 0.1205, 0.0028, clay, 0.135), torus('w:jebR2', 0.1225, 0.0022, clay, 0.124), torus('w:jebR3', 0.0325, 0.0045, clay, 0.236), torus('w:jebR4', 0.031, 0.003, clay, 0.322));
      // Spout: thick at the belly, fine at the lip.
      g.add(tapered('w:jebSpout', [[0.09, 0.128, 0], [0.137, 0.157, 0], [0.16, 0.196, 0], [0.174, 0.238, 0]], [0.028, 0.017, 0.0125, 0.0108], clay));
      g.add(mesh('w:jebLip', () => new T.TorusGeometry(0.0108, 0.0028, 8, 24).rotateX(Math.PI / 2).rotateZ(-0.32), clay, 0.174, 0.238, 0));
      g.add(tapered('w:jebHandle', [[-0.027, 0.314, 0], [-0.092, 0.312, 0], [-0.138, 0.245, 0], [-0.137, 0.165, 0], [-0.108, 0.118, 0]], [0.015, 0.012, 0.0125, 0.013, 0.018], clay));
      // The stopper: a twist of dry fibre.
      const plug = bake('w:plug', () => {
      const plug = group();
      const straw = mat('#c9a45c', 0.95);
      const rng = makeRng(71);
      for (let i = 0; i < 34; i += 1) {
        const a = i * 2.4;
        const r = 0.0032 * Math.sqrt(i);
        const x = Math.cos(a) * r;
        const z = Math.sin(a) * r;
        const lean = 1.2 + rng.next() * 1.3;
        plug.add(tapered(`w:fibre${i}`, [[x * 0.8, -0.012, z * 0.8], [x, 0.028, z], [x * lean * 1.4, 0.05 + rng.next() * 0.022, z * lean * 1.4]], [0.0024, 0.0018, 0.0005], straw));
      }
      plug.add(torus('w:fibreTie', 0.019, 0.0035, mat('#7a5a2a', 0.9), 0.012));
      return plug;
      });
      plug.position.y = 0.352;
      g.add(plug);
      g.userData.plug = plug;
      return g;
    },

    // The woven ring the hot jebena stands on.
    matot() {
      const straw = [mat('#c99b55', 0.95), mat('#8f2f28', 0.95), mat('#2f6a43', 0.95)];
      return bake('w:matot', () => {
      const g = group();
      for (let i = 0; i < 48; i += 1) {
        const a = (i / 48) * Math.PI * 2;
        const wrap = mesh('w:wrap', () => new T.TorusGeometry(0.017, 0.0055, 8, 16), straw[i % 8 < 5 ? 0 : i % 16 < 8 ? 1 : 2], Math.cos(a) * 0.082, 0.02, Math.sin(a) * 0.082);
        wrap.rotation.y = -a;
        g.add(wrap);
      }
      return g;
      });
    },

    sini(fill = 0) {
      const white = porcelain();
      const gold = mat('#d9a52e', 0.22, { metalness: 0.85 });
      const cup = turned('w:sini', [
        [0, 0.005], [0.016, 0.004], [0.019, 0], [0.024, 0.001], [0.0245, 0.005], [0.03, 0.014], [0.036, 0.029], [0.0402, 0.048],
        [0.0418, 0.0565], [0.0405, 0.058], [0.0388, 0.0555], [0.0365, 0.042], [0.0305, 0.022], [0.021, 0.011], [0, 0.0095],
      ], white, 32);
      const band = mesh('w:siniBand', () => new T.LatheGeometry([[0.0347, 0.025], [0.0374, 0.0325], [0.0395, 0.0415], [0.0409, 0.049]].map((p) => new T.Vector2(...p)), 32), siniBand());
      const coffee = mesh('w:siniCoffee', () => new T.CircleGeometry(1, 28).rotateX(-Math.PI / 2), coffeeSurface());
      const g = group(cup, band, torus('w:siniRim', 0.0411, 0.0009, gold, 0.0574), torus('w:siniFoot', 0.0238, 0.0008, gold, 0.004), coffee);
      g.userData.setFill = (k) => {
        coffee.visible = k > 0.02;
        const y = 0.012 + 0.042 * Math.min(1, k);
        coffee.position.y = y;
        coffee.scale.setScalar(y < 0.022 ? 0.02 + (y - 0.01) * 0.9 : 0.0305 + ((y - 0.022) / 0.033) * 0.007);
      };
      g.userData.setFill(fill);
      return g;
    },

    rekebot() {
      const top = wood('#8a5030', '#40210f');
      const carved = wood('#7c4527', '#34190b', true);
      const dark = wood('#54301a', '#1f0e05');
      const brass = mat('#c99a3c', 0.28, { metalness: 0.9 });
      const slab = (key, w, h, d, material, x, y, z) => mesh(key, () => new T.RoundedBoxGeometry(w, h, d, 3, Math.min(w, h, d) * 0.28), material, x, y, z);
      const g = group(
        slab('w:rkTop', 0.86, 0.028, 0.42, top, 0, 0.178, 0),
        slab('w:rkLip', 0.89, 0.012, 0.45, dark, 0, 0.162, 0),
        slab('w:rkSkirt', 0.77, 0.092, 0.34, carved, 0, 0.11, 0),
        slab('w:rkBase', 0.81, 0.014, 0.37, dark, 0, 0.06, 0),
        slab('w:rkDrawer', 0.24, 0.058, 0.012, top, 0, 0.11, 0.171),
      );
      // A low rail keeps the cups from sliding off.
      for (const z of [-0.2, 0.2]) g.add(slab('w:rkRailX', 0.86, 0.022, 0.018, dark, 0, 0.2, z));
      for (const x of [-0.421, 0.421]) g.add(slab('w:rkRailZ', 0.018, 0.022, 0.4, dark, x, 0.2, 0));
      for (const [x, z] of [[-0.375, -0.155], [0.375, -0.155], [-0.375, 0.155], [0.375, 0.155]]) {
        const leg = turned('w:rkLeg', [[0, 0], [0.018, 0], [0.024, 0.008], [0.014, 0.022], [0.028, 0.044], [0.02, 0.06], [0.026, 0.072], [0.026, 0.165], [0, 0.166]], dark, 28);
        leg.position.set(x, 0, z);
        g.add(leg);
      }
      g.add(ball('w:rkKnob', 0.012, brass, 0, 0.11, 0.184));
      for (const x of [-0.4, -0.3, 0.3, 0.4]) g.add(ball('w:rkStud', 0.006, brass, x * 0.93, 0.11, 0.173));
      for (let i = 0; i < 8; i += 1) {
        const c = kit.sini();
        c.position.set(-0.3 + (i % 4) * 0.2, 0.193, i < 4 ? -0.085 : 0.085);
        g.add(c);
      }
      return g;
    },

    pestle() {
      const hard = wood('#a9774a', '#6a4022');
      const g = group(turned('w:pestle', [[0, 0], [0.028, 0.003], [0.037, 0.02], [0.036, 0.085], [0.024, 0.13], [0.018, 0.19], [0.0175, 0.27], [0.022, 0.33], [0.031, 0.37], [0.031, 0.42], [0.022, 0.447], [0, 0.452]], hard, 40));
      g.add(torus('w:pestleBand', 0.0195, 0.003, mat('#4a2a14', 0.7), 0.3), torus('w:pestleCap', 0.034, 0.004, mat('#3d3e42', 0.4, { metalness: 0.8 }), 0.022));
      return g;
    },

    mortar(withPestle = true) {
      const outer = wood('#8b5532', '#42210e');
      const g = group(turned('w:mortar', [
        [0, 0], [0.104, 0], [0.114, 0.012], [0.106, 0.028], [0.074, 0.062], [0.07, 0.086], [0.09, 0.11], [0.116, 0.155],
        [0.122, 0.22], [0.131, 0.262], [0.126, 0.276], [0.11, 0.272], [0.098, 0.24], [0.09, 0.18], [0.052, 0.136], [0, 0.128],
      ], outer));
      const band = wood('#5a3018', '#241005', true);
      g.add(mesh('w:mortBand', () => new T.CylinderGeometry(0.1235, 0.1182, 0.05, 64, 1, true), band, 0, 0.196, 0));
      for (const [r, y] of [[0.1192, 0.17], [0.1246, 0.222], [0.075, 0.074]]) g.add(torus(`w:mortR${y}`, r, 0.0045, mat('#3f2210', 0.6), y));
      if (withPestle) {
        const p = kit.pestle();
        p.position.set(0.03, 0.14, 0);
        p.rotation.z = -0.22;
        g.add(p);
        g.userData.pestle = p; // the grind game swaps in one it can animate
      }
      return g;
    },

    brazier() {
      const clay = terracotta();
      const g = group(turned('w:brazier', [
        [0, 0], [0.118, 0], [0.134, 0.012], [0.122, 0.028], [0.078, 0.06], [0.07, 0.092], [0.1, 0.122], [0.152, 0.162],
        [0.176, 0.212], [0.182, 0.228], [0.168, 0.234], [0.152, 0.22], [0.134, 0.18], [0, 0.166],
      ], clay, 56));
      g.add(torus('w:brR1', 0.163, 0.006, clay, 0.192), torus('w:brR2', 0.0725, 0.007, clay, 0.084));
      g.add(bake('w:brDots', () => group(...Array.from({ length: 18 }, (_, i) => {
        const a = (i / 18) * Math.PI * 2;
        return ball('w:brDot', 0.007, mat('#e6c9a0', 0.9), Math.cos(a) * 0.171, 0.208, Math.sin(a) * 0.171);
      }))));
      // Charcoal: broken lumps, glowing where they face the draught, ash on some.
      const lump = () => {
        const geo = new T.SphereGeometry(0.03, 10, 8);
        const p = geo.attributes.position;
        for (let i = 0; i < p.count; i += 1) {
          const k = 1 + Math.sin(p.getX(i) * 260) * Math.sin(p.getY(i) * 310 + 1) * Math.sin(p.getZ(i) * 230 + 2) * 0.42;
          p.setXYZ(i, p.getX(i) * k, p.getY(i) * k * 0.8, p.getZ(i) * k);
        }
        geo.computeVertexNormals();
        return geo;
      };
      const looks = [
        mat('#2a0f08', 0.9, { emissive: '#d63c06', emissiveIntensity: 0.85 }),
        mat('#1b1412', 0.95),
        mat('#2a140d', 0.95, { emissive: '#8a1c02', emissiveIntensity: 0.7 }),
        mat('#8d837b', 1),
      ];
      g.add(bake('w:coals', () => {
      const heap = group();
      const rng = makeRng(5);
      for (let i = 0; i < 26; i += 1) {
        const a = i * 2.4;
        const r = 0.025 * Math.sqrt(i);
        const c = mesh('w:coal', lump, looks[i % 7 === 6 ? 3 : i % 3], Math.cos(a) * r, 0.17 + rng.next() * 0.01, Math.sin(a) * r);
        c.rotation.set(rng.next() * 3, rng.next() * 3, rng.next() * 3);
        c.scale.setScalar(0.55 + rng.next() * 0.3);
        heap.add(c);
      }
      return heap;
      }));
      return g;
    },

    // The flat iron pan the beans are roasted on.
    pan(r = 0.16) {
      const iron = hammeredIron();
      const g = group(lathe(`w:pan${r}`, [[0, 0], [r * 0.82, 0], [r, r * 0.2], [r * 0.985, r * 0.225], [r * 0.955, r * 0.2], [r * 0.79, r * 0.045], [0, r * 0.045]], iron, 56));
      g.add(mesh(`w:panH${r}`, () => taper([[0, r * 0.18, r * 0.95], [0, r * 0.24, r * 1.7], [0, r * 0.34, r * 2.65]], [0.009, 0.008, 0.011], 20, 10), iron));
      g.add(mesh(`w:panG${r}`, () => taper([[0, r * 0.3, r * 2.2], [0, r * 0.35, r * 2.75]], [0.014, 0.015], 10, 12), wood('#8a5a34', '#3d2210')));
      return g;
    },
  };
  return kit;
}
