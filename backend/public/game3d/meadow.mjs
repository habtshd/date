// Grass that looks grown: thousands of bent blades that sway, the cut ketema strewn round the
// ceremony cloth, and small yellow adey abeba flowers.
import { T } from './engine.mjs';
import { makeRng } from './levels.mjs';

const wind = { value: 0 };
export const blow = (t) => { wind.value = t; };

let shared = null;
function kit() {
  if (shared) return shared;
  // One blade: a narrow strip, one unit tall, narrowing and bending towards the tip.
  const rows = 3;
  const pos = [];
  const col = [];
  const idx = [];
  for (let i = 0; i <= rows; i += 1) {
    const t = i / rows;
    const half = 0.5 * (1 - t ** 1.6) + 0.02;
    const bend = t * t * 0.42;
    const light = 0.45 + t * 0.55;
    for (const s of [-1, 0, 1]) {
      pos.push(s * half, t, bend - (s === 0 ? 0.12 * (1 - t) : 0));
      col.push(light, light, light * 0.9);
    }
    if (i === rows) break;
    const a = i * 3;
    for (const k of [0, 1]) idx.push(a + k, a + k + 1, a + k + 4, a + k, a + k + 4, a + k + 3);
  }
  const blade = new T.BufferGeometry();
  blade.setAttribute('position', new T.Float32BufferAttribute(pos, 3));
  blade.setAttribute('color', new T.Float32BufferAttribute(col, 3));
  blade.setIndex(idx);
  blade.computeVertexNormals();
  blade.userData.keep = true;

  const leaf = new T.MeshStandardMaterial({ vertexColors: true, roughness: 0.78, side: T.DoubleSide });
  leaf.userData.keep = true;
  leaf.onBeforeCompile = (shader) => {
    shader.uniforms.wind = wind;
    shader.vertexShader = `uniform float wind;\n${shader.vertexShader}`.replace(
      '#include <begin_vertex>',
      `#include <begin_vertex>
      vec3 root = instanceMatrix[3].xyz;
      float gust = sin(wind * 1.7 + root.x * 2.3 + root.z * 1.9) * 0.16 + sin(wind * 3.9 + root.z * 5.1) * 0.05;
      transformed.x += gust * position.y * position.y;`,
    );
  };
  shared = { blade, leaf };
  return shared;
}

// place(i, rng) → { x, y, z, yaw, lean, height, width, colour } or null.
function sow(count, seed, place) {
  const { blade, leaf } = kit();
  const rng = makeRng(seed);
  const spots = [];
  for (let i = 0; i < count; i += 1) {
    const s = place(i, rng);
    if (s) spots.push(s);
  }
  const field = new T.InstancedMesh(blade, leaf, spots.length);
  const o = new T.Object3D();
  o.rotation.order = 'YXZ';
  const colour = new T.Color();
  spots.forEach((s, i) => {
    o.position.set(s.x, s.y, s.z);
    o.rotation.set(s.lean, s.yaw, 0);
    o.scale.set(s.width, s.height, s.height);
    o.updateMatrix();
    field.setMatrixAt(i, o.matrix);
    field.setColorAt(i, colour.set(s.colour));
  });
  field.receiveShadow = true;
  return field;
}

const FRESH = ['#5f8f2e', '#739f36', '#86ad42', '#4f7d28', '#9ab84e'];
const DRY = ['#b9ad63', '#a99a52'];
const pick = (rng, list) => list[Math.floor(rng.next() * list.length)];

// Cut grass lying on the floor in a ring, crossing this way and that.
export function ketema(inner, outer, y = 0.006) {
  return sow(2800, 91, (i, rng) => {
    const a = rng.next() * Math.PI * 2;
    const r = inner + rng.next() ** 0.8 * (outer - inner);
    const height = 0.07 + rng.next() * 0.11;
    return {
      x: Math.cos(a) * r, y: y + rng.next() * 0.012, z: Math.sin(a) * r,
      yaw: a + Math.PI / 2 + (rng.next() - 0.5) * 2.6,
      lean: 1.3 + rng.next() * 0.22,
      height, width: 0.006 + rng.next() * 0.006,
      colour: rng.next() < 0.08 ? pick(rng, DRY) : pick(rng, FRESH),
    };
  });
}

// Standing tufts in the yard, everywhere outside the floor the ceremony sits on.
export function meadow(y, from = -3.6, to = 3.7, reach = 10, clear = null, start = 3.4, count = 9000) {
  let cx = 0;
  let cz = 0;
  return sow(count, 92, (i, rng) => {
    if (i % 11 === 0) {
      const a = rng.next() * Math.PI * 2;
      const r = start + rng.next() ** 1.3 * reach;
      cx = Math.cos(a) * r;
      cz = Math.sin(a) * r;
    }
    const x = cx + (rng.next() - 0.5) * 0.2;
    const z = cz + (rng.next() - 0.5) * 0.2;
    if (clear ? clear(x, z) : x > from && x < to && z > from && z < to) return null;
    return {
      x, y, z,
      yaw: rng.next() * Math.PI * 2,
      lean: (rng.next() - 0.35) * 0.7,
      height: 0.09 + rng.next() * 0.2,
      width: 0.012 + rng.next() * 0.012,
      colour: rng.next() < 0.05 ? pick(rng, DRY) : pick(rng, FRESH),
    };
  });
}

// Adey abeba: eight yellow petals round a dark gold heart.
export function flowers(spots) {
  const petal = new T.SphereGeometry(1, 8, 6).scale(0.0042, 0.0016, 0.0095).translate(0, 0, 0.0095);
  const parts = Array.from({ length: 8 }, (_, i) => petal.clone().rotateY((i * Math.PI) / 4));
  const head = T.mergeGeometries(parts);
  const heart = new T.SphereGeometry(0.0046, 10, 8).scale(1, 0.7, 1);
  const rng = makeRng(93);
  const o = new T.Object3D();
  return [[head, '#f7c81e'], [heart, '#a8620c']].map(([geo, colour], k) => {
    const m = new T.InstancedMesh(geo, new T.MeshStandardMaterial({ color: colour, roughness: 0.6 }), spots.length);
    spots.forEach(([x, y, z], i) => {
      o.position.set(x, y + k * 0.002, z);
      o.rotation.set((rng.next() - 0.5) * 0.3, rng.next() * 6, (rng.next() - 0.5) * 0.3);
      o.updateMatrix();
      m.setMatrixAt(i, o.matrix);
    });
    return m;
  });
}

// ── Trees, enset and bushes ─────────────────────────────────────────────────
// A leaf is a pointed blade one unit long, creased down the middle.
let oneLeaf = null;
function leafShape() {
  if (oneLeaf) return oneLeaf;
  const pos = [0, 0, 0, -0.3, 0.45, 0.07, 0, 0.5, 0, 0.3, 0.45, 0.07, 0, 1, 0];
  const g = new T.BufferGeometry();
  g.setAttribute('position', new T.Float32BufferAttribute(pos, 3));
  g.setAttribute('color', new T.Float32BufferAttribute(Array(15).fill(1), 3));
  g.setIndex([0, 2, 1, 0, 3, 2, 1, 2, 4, 2, 3, 4]);
  g.computeVertexNormals();
  g.userData.keep = true;
  return (oneLeaf = g);
}

// spots: { x, y, z, size, kind: 'tree' | 'bush' | 'enset' }.
export function greenery(spots, bark) {
  const rng = makeRng(94);
  const o = new T.Object3D();
  const up = new T.Vector3(0, 1, 0);
  const dir = new T.Vector3();
  const wood = [];
  const leaves = [];
  const limb = (a, b, r0, r1) => {
    dir.subVectors(b, a);
    const g = new T.CylinderGeometry(r1, r0, dir.length(), 8, 1, true);
    g.applyQuaternion(new T.Quaternion().setFromUnitVectors(up, dir.clone().normalize()));
    g.translate((a.x + b.x) / 2, (a.y + b.y) / 2, (a.z + b.z) / 2);
    wood.push(g);
  };
  const leaf = (at, towards, length, width, colour) => {
    o.position.copy(at);
    o.quaternion.setFromUnitVectors(up, towards.normalize());
    o.scale.set(width, length, width);
    o.updateMatrix();
    leaves.push([o.matrix.clone(), colour]);
  };
  const around = (spread) => new T.Vector3((rng.next() - 0.5) * spread, (rng.next() - 0.35) * spread, (rng.next() - 0.5) * spread);
  const clump = (centre, radius, count, size, colours) => {
    const tone = pick(rng, colours);
    for (let i = 0; i < count; i += 1) {
      const out = around(2).normalize().multiplyScalar(radius * (0.45 + rng.next() * 0.55));
      out.y *= 0.75;
      leaf(centre.clone().add(out), around(2), size * (0.7 + rng.next() * 0.6), size * 0.75, rng.next() < 0.75 ? tone : pick(rng, colours));
    }
  };
  for (const s of spots) {
    const base = new T.Vector3(s.x, s.y, s.z);
    const k = s.size;
    if (s.kind === 'tree') {
      const crown = base.clone().add(new T.Vector3((rng.next() - 0.5) * 0.3, 1.7 * k, (rng.next() - 0.5) * 0.3));
      limb(base, crown, 0.17 * k, 0.09 * k);
      for (let i = 0; i < 6; i += 1) {
        const a = i * 2.4 + rng.next();
        const reach = (i ? 0.95 : 0.1) * k;
        const tip = crown.clone().add(new T.Vector3(Math.cos(a) * reach, (0.55 + rng.next() * 0.9) * k, Math.sin(a) * reach));
        limb(crown, tip, 0.075 * k, 0.02 * k);
        clump(tip, 0.9 * k, 230, 0.21 * k, ['#3f6b25', '#517f2c', '#668f34', '#35601f']);
      }
    } else if (s.kind === 'bush') {
      clump(base.clone().add(new T.Vector3(0, 0.25 * k, 0)), 0.42 * k, 220, 0.09 * k, ['#47732a', '#5c8c33', '#6f9b3c']);
    } else {
      // Enset: a thick stem and great paddle leaves.
      const top = base.clone().add(new T.Vector3(0, 0.9 * k, 0));
      limb(base, top, 0.14 * k, 0.09 * k);
      for (let i = 0; i < 11; i += 1) {
        const a = i * 2.4;
        const lift = 0.35 + rng.next() * 1.4;
        leaf(top, new T.Vector3(Math.cos(a), lift, Math.sin(a)), (1.1 + rng.next() * 0.7) * k, 0.6 * k, pick(rng, ['#4f8a2f', '#6aa23a', '#3f7428']));
      }
    }
  }
  const trunkGeo = T.mergeGeometries(wood);
  const trunks = new T.Mesh(trunkGeo, bark);
  const crowns = new T.InstancedMesh(leafShape(), kit().leaf, leaves.length);
  const colour = new T.Color();
  leaves.forEach(([m, c], i) => {
    crowns.setMatrixAt(i, m);
    crowns.setColorAt(i, colour.set(c));
  });
  for (const m of [trunks, crowns]) m.castShadow = m.receiveShadow = true;
  return [trunks, crowns];
}
