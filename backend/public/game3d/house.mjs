// The house itself: floors, walls with real openings, roof, garden, and the ways to look at it.
import { T, clamp, ease } from './engine.mjs';
import { ITEMS, ROOMS, footprint, makeRng, wallRuns } from './levels.mjs';
import { TEX, makeItem, mat } from './props.mjs';
import { blow, flowers, greenery, meadow } from './meadow.mjs';
import { lawn, paintwork, planks, plaster, plasterWall, projectUVs, roofIron, stone, tiles, wood } from './surfaces.mjs';

const WALL_H = 2.6;
const THICK = 0.14;
const LOW = 0.13; // height share of a wall that is cut away
const OUTSIDE = ['#f2e2c4', '#e9cfa6', '#d9e2dc', '#f0d3c0', '#cfdde6', '#f5efe2'];
const ROOF = ['#b5523b', '#3f7f6a', '#4d6f95', '#8d9499', '#a8433f'];
const INSIDE = { salon: '#f3e3c8', kitchen: '#dcebe6', bedroom: '#e6dcef', bath: '#d8e8f2', dining: '#f2dcd3', study: '#e2e9d6', kids: '#fbe9bd' };
const FLOOR = {
  salon: () => planks('#b07a48'), bedroom: () => planks('#9b6a42'), study: () => planks('#86583a'), dining: () => planks('#a8713f'),
  kids: () => planks('#c49360'), kitchen: () => tiles('#f1ece0', '#c9d6d2'), bath: () => tiles('#e7f0f4', '#b9d1de'),
};
const uvBox = (w, h, d, scale) => {
  const g = new T.BoxGeometry(w, h, d);
  projectUVs(g, scale);
  return g;
};

export class House {
  constructor(engine, plan) {
    this.e = engine;
    this.plan = plan;
    this.root = new T.Group();
    engine.root.add(this.root);
    this.ox = -plan.w / 2;
    this.oz = -plan.d / 2;
    this.furniture = plan.rooms.map(() => new Map());
    this.cut = 1; // 1 = walls in front of the camera drop, 0 = all walls stay up
    this.focus = new T.Vector3(); // what the camera is looking at
    this.size = Math.hypot(plan.w, plan.d) / 2;
    engine.focusShadow(0, 0, this.size + 3);
  }

  center(i) {
    const r = this.plan.rooms[i];
    return new T.Vector3(this.ox + r.x + r.w / 2, 0, this.oz + r.z + r.d / 2);
  }
  // Where an item stands, in world space.
  spot(i, p) {
    const r = this.plan.rooms[i];
    const [w, d] = footprint(p.id, p.rot);
    return { x: this.ox + r.x + p.x + w / 2, z: this.oz + r.z + p.z + d / 2, turn: (p.rot * Math.PI) / 2 };
  }
  roomAt(x, z) {
    const px = x - this.ox;
    const pz = z - this.oz;
    return this.plan.rooms.findIndex((r) => px >= r.x && px < r.x + r.w && pz >= r.z && pz < r.z + r.d);
  }

  // ── Parts ─────────────────────────────────────────────────────────────────
  garden() {
    const { e, plan } = this;
    const rng = makeRng(plan.house * 53 + 1);
    const ground = new T.Mesh(new T.CircleGeometry(95, 48).rotateX(-Math.PI / 2), lawn());
    ground.position.y = -0.31;
    ground.receiveShadow = true;
    this.root.add(ground);
    const hill = new T.MeshStandardMaterial({ color: new T.Color(e.groundColor).lerp(e.scene.fog.color, 0.35), roughness: 1 });
    for (let i = 0; i < 9; i += 1) {
      const a = (i / 9) * 6.28 + rng.next() * 0.4;
      const h = new T.Mesh(new T.SphereGeometry(1, 18, 10), hill);
      h.scale.set(16 + rng.next() * 14, 6 + rng.next() * 10, 14);
      h.position.set(Math.cos(a) * 74, -2, Math.sin(a) * 74);
      h.rotation.y = -a;
      this.root.add(h);
    }
    const lotX = plan.w / 2 + 3.2;
    const lotZ = plan.d / 2 + 3.2;
    const [fx, fz, nx, nz] = this.frontDoor();
    const near = (x, z) => Math.abs((x - fx) * nz + (z - fz) * nx) < 1.7 && (x - fx) * nx + (z - fz) * nz > -0.5;
    const Y = -0.31;
    const timber = wood('#8a6038', '#4a2e18');
    const dummy = new T.Object3D();
    const instanced = (geo, material, spots) => {
      const m = new T.InstancedMesh(geo, material, spots.length);
      spots.forEach(([x, y, z, turn = 0, sx = 1, sy = 1], i) => {
        dummy.position.set(x, y, z);
        dummy.rotation.set(0, turn, 0);
        dummy.scale.set(sx, sy, sx);
        dummy.updateMatrix();
        m.setMatrixAt(i, dummy.matrix);
      });
      m.castShadow = m.receiveShadow = true;
      this.root.add(m);
    };
    // Eucalyptus-pole fence, open in front of the door.
    const posts = [];
    const rails = [];
    const poles = [];
    const run = (x0, z0, x1, z1) => {
      const len = Math.hypot(x1 - x0, z1 - z0);
      const turn = Math.atan2(-(z1 - z0), x1 - x0);
      const bays = Math.round(len / 1.5);
      for (let i = 0; i < bays; i += 1) {
        const at = (t) => [x0 + (x1 - x0) * t, z0 + (z1 - z0) * t];
        const [mx, mz] = at((i + 0.5) / bays);
        if (near(mx, mz)) continue;
        for (const y of [0.22, 0.62]) rails.push([mx, Y + y, mz, turn, 1, 1]);
        for (const end of [i, i + 1]) {
          const [px, pz] = at(end / bays);
          posts.push([px, Y + 0.45, pz, turn]);
        }
        for (let k = 1; k < 9; k += 1) {
          const [px, pz] = at((i + k / 9) / bays);
          const h = 0.85 + rng.next() * 0.2;
          poles.push([px, Y + h * 0.4, pz, rng.next() * 3, 1, h]);
        }
      }
    };
    run(-lotX, -lotZ, lotX, -lotZ);
    run(lotX, -lotZ, lotX, lotZ);
    run(lotX, lotZ, -lotX, lotZ);
    run(-lotX, lotZ, -lotX, -lotZ);
    instanced(new T.CylinderGeometry(0.06, 0.075, 0.95, 9), timber, posts);
    instanced(uvBox(1.52, 0.07, 0.05, 1), timber, rails);
    instanced(new T.CylinderGeometry(0.02, 0.028, 0.8, 7), timber, poles);
    // Flagstones up to the door.
    const slabs = [];
    const flag = new T.CylinderGeometry(0.36, 0.38, 0.05, 9);
    projectUVs(flag, 1.1);
    for (let k = 0.75; k < 9; k += 0.72) {
      const side = (rng.next() - 0.5) * 0.3;
      slabs.push([fx + nx * k + nz * side, Y + 0.015, fz + nz * k + nx * side, rng.next() * 6, 0.8 + rng.next() * 0.3]);
    }
    instanced(flag, stone(), slabs);
    const plants = [];
    for (let i = 0; i < 24; i += 1) {
      const a = (i / 24) * 6.28 + rng.next() * 0.3;
      const r = this.size + 7 + rng.next() * 17;
      const x = Math.cos(a) * r;
      const z = Math.sin(a) * r;
      if (!near(x, z)) plants.push({ x, y: Y, z, size: 0.85 + rng.next() * 0.6, kind: 'tree' });
    }
    // Enset at the back corners, bushes along the fence.
    for (const sx of [-1, 1]) plants.push({ x: sx * (lotX - 0.8), y: Y, z: -lotZ + 0.9, size: 0.9, kind: 'enset' });
    for (let i = 0; i < 18; i += 1) {
      const t = rng.next() * 2 - 1;
      const side = rng.int(0, 3);
      const x = side < 2 ? t * lotX : (side === 2 ? -1 : 1) * (lotX + 0.55);
      const z = side < 2 ? (side ? 1 : -1) * (lotZ + 0.55) : t * lotZ;
      if (!near(x, z)) plants.push({ x, y: Y, z, size: 0.6 + rng.next() * 0.5, kind: 'bush' });
    }
    this.root.add(...greenery(plants, timber));
    const indoors = (x, z) => (Math.abs(x) < plan.w / 2 + 0.35 && Math.abs(z) < plan.d / 2 + 0.35) || (near(x, z) && Math.hypot(x - fx, z - fz) < 9);
    this.root.add(meadow(Y, 0, 0, this.size + 12, indoors, 2, 14000));
    // Adey abeba in beds along the walls.
    const blooms = [];
    for (let i = 0; i < 46; i += 1) {
      const side = rng.int(0, 3);
      const t = rng.next() * 2 - 1;
      const bx = side < 2 ? (t * plan.w) / 2 : (side === 2 ? -1 : 1) * (plan.w / 2 + 0.65);
      const bz = side < 2 ? (side ? 1 : -1) * (plan.d / 2 + 0.65) : (t * plan.d) / 2;
      if (near(bx, bz)) continue;
      for (let k = 0; k < 5; k += 1) blooms.push([bx + (rng.next() - 0.5) * 0.4, Y + 0.14 + rng.next() * 0.1, bz + (rng.next() - 0.5) * 0.4]);
    }
    const heads = flowers(blooms);
    heads.forEach((m) => {
      // Bigger in the garden than the sprigs strewn at a ceremony.
      const at = new T.Matrix4();
      for (let i = 0; i < m.count; i += 1) {
        m.getMatrixAt(i, at);
        m.setMatrixAt(i, at.scale(new T.Vector3(2.6, 2.6, 2.6)));
      }
    });
    this.root.add(...heads);
    return this;
  }
  frontDoor() {
    const { front, w, d } = this.plan;
    if (front.axis === 'x') return [this.ox + front.x, this.oz + front.z + 0.5, front.x === w ? 1 : -1, 0];
    return [this.ox + front.x + 0.5, this.oz + front.z, 0, front.z === d ? 1 : -1];
  }

  base() {
    const { plan } = this;
    const slab = new T.Mesh(uvBox(plan.w + 0.5, 0.28, plan.d + 0.5, 1), stone());
    slab.position.y = -0.17;
    slab.castShadow = slab.receiveShadow = true;
    this.root.add(slab);
    this.slab = slab;
    return this;
  }
  floor(i) {
    const r = this.plan.rooms[i];
    const geo = uvBox(r.w, 0.05, r.d, r.id === 'kitchen' || r.id === 'bath' ? 0.625 : 0.5);
    const f = new T.Mesh(geo, FLOOR[r.id]());
    f.position.copy(this.center(i)).setY(-0.02);
    f.receiveShadow = true;
    this.root.add(f);
    (this.floors ||= [])[i] = f;
    return f;
  }
  allFloors() {
    this.plan.rooms.forEach((_, i) => this.floor(i));
    return this;
  }

  walls() {
    const { plan } = this;
    const glass = new T.MeshStandardMaterial({ color: '#bfe3f2', transparent: true, opacity: 0.3, roughness: 0.05, metalness: 0.1, depthWrite: false, emissive: '#ffcf7a', emissiveIntensity: 0 });
    this.glass = glass;
    const frame = paintwork('#f7f3ea', 0.45);
    const doorMat = wood('#8a5836', '#3d2110');
    const outside = OUTSIDE[plan.palette];
    this.runs = wallRuns(plan).map((run) => {
      const g = new T.Group();
      const len = run.to - run.from;
      const cols = [run.lo, run.hi].map((k) => new T.Color(k < 0 ? outside : INSIDE[plan.rooms[k].id]));
      const parts = [];
      // Local space: x along the wall, z = thickness, -z side belongs to run.lo.
      const piece = (x0, x1, y0, y1) => {
        const geo = new T.BoxGeometry(x1 - x0, y1 - y0, THICK).translate((x0 + x1) / 2, (y0 + y1) / 2, 0);
        const c = new Float32Array(72);
        const edge = new T.Color('#cbbfae');
        for (let f = 0; f < 6; f += 1) for (let v = 0; v < 4; v += 1) (f === 4 ? cols[1] : f === 5 ? cols[0] : edge).toArray(c, (f * 4 + v) * 3);
        geo.setAttribute('color', new T.BufferAttribute(c, 3));
        projectUVs(geo, 0.8);
        parts.push(geo);
      };
      const bar = (w, h, d, x, y, z, m = frame) => {
        const b = new T.Mesh(new T.BoxGeometry(w, h, d), m);
        b.position.set(x, y, z);
        b.castShadow = true;
        g.add(b);
        return b;
      };
      let solid = -THICK / 2;
      run.cells.forEach((kind, i) => {
        if (kind === 'wall') return;
        const [a, b, y0, y1] = kind === 'door' ? [i + 0.08, i + 0.92, 0, 2.1] : [i + 0.08, i + 0.92, 0.95, 2.1];
        if (a > solid) piece(solid, a, 0, WALL_H);
        if (y0 > 0) piece(a, b, 0, y0);
        piece(a, b, y1, WALL_H);
        solid = b;
        const m = (a + b) / 2;
        for (const x of [a, b]) bar(0.06, y1 - y0, THICK + 0.05, x, (y0 + y1) / 2, 0);
        bar(b - a + 0.06, 0.06, THICK + 0.05, m, y1, 0);
        if (kind === 'window') {
          bar(b - a + 0.12, 0.05, THICK + 0.12, m, y0, 0);
          bar(0.035, y1 - y0, 0.04, m, (y0 + y1) / 2, 0);
          const pane = new T.Mesh(new T.BoxGeometry(b - a, y1 - y0, 0.02), glass);
          pane.position.set(m, (y0 + y1) / 2, 0);
          g.add(pane);
        } else {
          const leaf = new T.Group();
          leaf.position.set(a, 0, 0);
          const panel = new T.Mesh(uvBox(b - a - 0.04, 2.04, 0.045, 1).translate((b - a) / 2, 1.03, 0), doorMat);
          panel.castShadow = true;
          const knob = new T.Mesh(new T.SphereGeometry(0.035, 10, 8), paintwork('#d8a02c', 0.25, 0.9));
          knob.position.set(b - a - 0.12, 1, 0.05);
          leaf.add(panel, knob);
          // Raised panels on both faces.
          for (const z of [-0.028, 0.028]) {
            for (const [y, h] of [[0.55, 0.7], [1.5, 0.82]]) {
              const raised = new T.Mesh(uvBox(b - a - 0.28, h, 0.016, 1), doorMat);
              raised.position.set((b - a) / 2 - 0.02, y, z);
              leaf.add(raised);
            }
          }
          leaf.rotation.y = run.lo < 0 || run.hi < 0 ? 0 : 1.35;
          g.add(leaf);
          if (run.lo < 0 || run.hi < 0) this.door = leaf;
        }
      });
      if (solid < len) piece(solid, len + THICK / 2, 0, WALL_H);
      const body = new T.Mesh(T.mergeGeometries(parts), plasterWall());
      parts.forEach((p) => p.dispose());
      body.castShadow = body.receiveShadow = true;
      g.add(body);
      if (run.axis === 'x') {
        g.rotation.y = -Math.PI / 2;
        g.position.set(this.ox + run.at, 0, this.oz + run.from);
        // After the turn, local -z points to +x, so swap sides to keep lo/hi right.
        g.scale.z = -1;
      } else g.position.set(this.ox + run.from, 0, this.oz + run.at);
      const mid = run.from + len / 2;
      const info = {
        run, group: g, body, up: 1, goal: 1,
        x: run.axis === 'x' ? this.ox + run.at : this.ox + mid,
        z: run.axis === 'x' ? this.oz + mid : this.oz + run.at,
        len,
      };
      this.root.add(g);
      return info;
    });
    return this;
  }
  // The roof slides up and fades when we look inside.
  setRoof(open) {
    this.roofOpen = open;
  }

  // Doll-house view: a wall standing between the camera and what we look at sinks into the floor.
  update(dt) {
    blow((this.time = (this.time || 0) + dt));
    if (this.roofGroup) {
      const goal = this.roofOpen ? 1 : 0;
      if (Math.abs(this.roofUp - goal) > 0.002) {
        this.roofUp += (goal - this.roofUp) * (1 - Math.exp(-dt * 7));
        this.roofGroup.position.y = WALL_H + 0.02 + this.roofUp * (this.size + 3);
        this.roofGroup.visible = this.roofUp < 0.97;
      }
    }
    if (!this.runs || this.manual) return;
    const cam = this.e.camera.position;
    for (const w of this.runs) {
      const along = w.run.axis === 'x' ? 'x' : 'z';
      const camSide = cam[along] - w[along];
      const focusSide = this.focus[along] - w[along];
      w.goal = this.cut && camSide * focusSide < 0 && Math.abs(camSide) > 0.2 ? LOW : 1;
      if (Math.abs(w.up - w.goal) > 0.002) {
        w.up += (w.goal - w.up) * (1 - Math.exp(-dt * 11));
        w.group.scale.y = w.up;
      }
    }
  }

  roof() {
    const { plan } = this;
    const g = new T.Group();
    const w = plan.w + 1;
    const d = plan.d + 1;
    const face = (pts, rx, ry) => {
      const geo = new T.BufferGeometry();
      const quad = pts.length === 4;
      geo.setAttribute('position', new T.Float32BufferAttribute(pts.flat(), 3));
      geo.setAttribute('uv', new T.Float32BufferAttribute(quad ? [0, 0, 1, 0, 1, 1, 0, 1] : [0, 0, 1, 0, 0.5, 1], 2));
      geo.setIndex(quad ? [0, 1, 2, 0, 2, 3] : [0, 1, 2]);
      geo.computeVertexNormals();
      const m = new T.Mesh(geo, roofIron(ROOF[plan.roofColor]));
      geo.setAttribute('uv', new T.Float32BufferAttribute(Array.from(geo.attributes.uv.array, (v, i) => v * (i % 2 ? ry : rx)), 2));
      m.castShadow = m.receiveShadow = true;
      g.add(m);
    };
    const long = w >= d;
    const L = (long ? w : d) / 2;
    const S = (long ? d : w) / 2;
    const h = S * 0.62;
    const at = (a, y, b) => (long ? [a, y, b] : [b, y, -a]);
    if (plan.roof === 'flat') {
      const top = new T.Mesh(uvBox(plan.w + 0.3, 0.2, plan.d + 0.3, 1), plaster('#cfc8bb'));
      top.position.y = 0.1;
      g.add(top);
      for (const [x, z, a, b] of [[0, plan.d / 2 + 0.1, plan.w + 0.35, 0.16], [0, -plan.d / 2 - 0.1, plan.w + 0.35, 0.16], [plan.w / 2 + 0.1, 0, 0.16, plan.d + 0.35], [-plan.w / 2 - 0.1, 0, 0.16, plan.d + 0.35]]) {
        const p = new T.Mesh(uvBox(a, 0.55, b, 0.8), plaster(OUTSIDE[plan.palette]));
        p.position.set(x, 0.3, z);
        g.add(p);
      }
    } else {
      const r = plan.roof === 'hip' ? Math.max(0.01, L - S) : L;
      face([at(-L, 0, S), at(L, 0, S), at(r, h, 0), at(-r, h, 0)], L * 2, 3);
      face([at(L, 0, -S), at(-L, 0, -S), at(-r, h, 0), at(r, h, 0)], L * 2, 3);
      if (plan.roof === 'hip') {
        face([at(L, 0, S), at(L, 0, -S), at(r, h, 0)], S * 2, 3);
        face([at(-L, 0, -S), at(-L, 0, S), at(-r, h, 0)], S * 2, 3);
      } else {
        const tri = new T.Shape();
        const hs = S - 0.5;
        tri.moveTo(-hs, 0);
        tri.lineTo(hs, 0);
        tri.lineTo(0, h - 0.32);
        for (const s of [-1, 1]) {
          const m = new T.Mesh(new T.ExtrudeGeometry(tri, { depth: THICK, bevelEnabled: false }), plaster(OUTSIDE[plan.palette]));
          m.rotation.y = long ? Math.PI / 2 : 0;
          const a = s * (L - 0.5) - (s > 0 ? THICK : 0);
          m.position.set(long ? a : 0, 0, long ? 0 : a);
          m.castShadow = true;
          g.add(m);
        }
      }
      const ridge = new T.Mesh(new T.CylinderGeometry(0.09, 0.09, r * 2 + 0.1, 10).rotateZ(Math.PI / 2), mat('#8b8f92', 0.4, { metalness: 0.5 }));
      ridge.position.y = h;
      if (!long) ridge.rotation.y = Math.PI / 2;
      g.add(ridge);
    }
    // The black water tank every Addis house has.
    const tank = new T.Group();
    const black = mat('#23272b', 0.5);
    const body = new T.Mesh(new T.CylinderGeometry(0.55, 0.55, 1.1, 24), black);
    body.position.y = 1.75;
    const lid = new T.Mesh(new T.CylinderGeometry(0.2, 0.5, 0.18, 24), black);
    lid.position.y = 2.38;
    tank.add(body, lid);
    for (const y of [1.45, 1.75, 2.05]) {
      const rib = new T.Mesh(new T.TorusGeometry(0.555, 0.022, 8, 40).rotateX(Math.PI / 2), black);
      rib.position.y = y;
      tank.add(rib);
    }
    for (const [x, z] of [[-0.4, -0.4], [0.4, -0.4], [-0.4, 0.4], [0.4, 0.4]]) {
      const leg = new T.Mesh(new T.CylinderGeometry(0.04, 0.04, 1.5, 8), mat('#6d6a64', 0.6, { metalness: 0.5 }));
      leg.position.set(x, 0.45, z);
      tank.add(leg);
    }
    tank.position.set(-plan.w / 2 - 1.2, 0, -plan.d / 2 + 0.6);
    tank.traverse((o) => { o.castShadow = true; });
    this.root.add(tank);
    g.position.y = WALL_H + 0.02;
    this.root.add(g);
    this.roofGroup = g;
    this.roofUp = 0;
    return this;
  }

  // ── Furniture ─────────────────────────────────────────────────────────────
  put(i, p) {
    const o = makeItem(this.e, p.id);
    const s = this.spot(i, p);
    o.position.set(s.x, 0.005, s.z);
    o.rotation.y = s.turn;
    this.root.add(o);
    this.furniture[i].set(p, o);
    return o;
  }
  fill(rooms) {
    for (const [i, items] of Object.entries(rooms)) items.forEach((p) => this.put(Number(i), p));
    return this;
  }
  empty(i) {
    for (const o of this.furniture[i].values()) this.root.remove(o);
    this.furniture[i].clear();
  }
  // Dotted 1 m cells on the floor of one room.
  grid(i) {
    const r = this.plan.rooms[i];
    const map = TEX.grid().clone();
    map.repeat.set(r.w, r.d);
    const m = new T.Mesh(new T.PlaneGeometry(r.w, r.d).rotateX(-Math.PI / 2), new T.MeshBasicMaterial({ map, transparent: true, opacity: 0.9, depthWrite: false, depthTest: false }));
    m.position.copy(this.center(i)).setY(0.012);
    m.renderOrder = 2;
    this.root.add(m);
    return m;
  }
  lights(on = true) {
    if (this.lamps) this.lamps.forEach((l) => this.root.remove(l));
    this.lamps = [];
    if (this.glass) this.glass.emissiveIntensity = on ? 0.9 : 0;
    if (!on) return this;
    // Four lamps at most: each one is paid for by every pixel on screen.
    this.plan.rooms.slice(0, 4).forEach((_, i) => {
      const l = new T.PointLight('#ffc987', 9, 7, 1.7);
      l.position.copy(this.center(i)).setY(2.2);
      this.root.add(l);
      this.lamps.push(l);
    });
    return this;
  }

  // ── Cameras ───────────────────────────────────────────────────────────────
  viewAll({ pitch = 0.78, yaw, spin = 0 } = {}) {
    this.setRoof(true);
    this.cut = 1;
    this.focus.set(0, 0, 0);
    this.e.rig.set({ target: [0, 0.4, 0], radius: this.size + 0.7, pitch, yaw: yaw ?? this.frontYaw() + 0.5, spin });
  }
  viewOutside({ spin = 0 } = {}) {
    this.setRoof(false);
    this.cut = 0;
    this.e.rig.set({ target: [0, 1.5, 0], radius: this.size + 1.6, pitch: 0.42, yaw: this.frontYaw() + 0.6, spin });
  }
  viewRoom(i, { pitch = 0.92, yaw } = {}) {
    this.setRoof(true);
    this.cut = 1;
    const c = this.center(i);
    const r = this.plan.rooms[i];
    this.focus.copy(c);
    this.e.rig.set({ target: [c.x, 0.35, c.z], radius: Math.hypot(r.w, r.d) / 2 + 0.35, pitch, yaw: yaw ?? this.e.rig.yaw });
  }
  viewTop(i = null) {
    this.setRoof(true);
    this.cut = 1;
    const c = i === null ? new T.Vector3() : this.center(i);
    const r = i === null ? null : this.plan.rooms[i];
    this.focus.copy(c);
    this.e.rig.set({ target: [c.x, 0, c.z], radius: r ? Math.hypot(r.w, r.d) / 2 + 0.2 : this.size + 0.4, pitch: 1.5, yaw: Math.round(this.e.rig.yaw / (Math.PI / 2)) * (Math.PI / 2) });
  }
  // Stand inside at eye height. Tap the floor to walk; paths go through the doors.
  viewInside(i) {
    this.setRoof(false); // the roof stays on and becomes the ceiling
    this.cut = 0;
    const c = this.center(i);
    const r = this.plan.rooms[i];
    this.e.camera.fov = 62;
    this.e.camera.updateProjectionMatrix();
    const back = Math.min(r.w, r.d) / 2 - 0.7;
    const yaw = this.e.rig.yaw;
    this.e.rig.set({ mode: 'walk', target: [c.x + Math.sin(yaw) * back, 1.5, c.z + Math.cos(yaw) * back], pitch: 0.16, bounds: (x, z) => this.keepInside(x, z) });
  }
  leaveInside() {
    this.e.camera.fov = 42;
    this.e.camera.updateProjectionMatrix();
  }
  keepInside(x, z) {
    const t = this.e.rig.target;
    const i = Math.max(0, this.roomAt(t.x, t.z));
    const r = this.plan.rooms[i];
    return [clamp(x, this.ox + r.x + 0.4, this.ox + r.x + r.w - 0.4), clamp(z, this.oz + r.z + 0.4, this.oz + r.z + r.d - 0.4)];
  }
  async walk(x, z) {
    const { plan } = this;
    const to = this.roomAt(x, z);
    const from = this.roomAt(this.e.rig.target.x, this.e.rig.target.z);
    if (to < 0 || from < 0) return;
    const prev = new Map([[from, null]]);
    const queue = [from];
    while (queue.length && !prev.has(to)) {
      const at = queue.shift();
      for (const door of plan.doors) {
        const mid = door.axis === 'x' ? [door.x, door.z + 0.5] : [door.x + 0.5, door.z];
        const sides = door.axis === 'x' ? [[-0.6, 0], [0.6, 0]] : [[0, -0.6], [0, 0.6]];
        const ids = sides.map(([a, b]) => this.roomAt(this.ox + mid[0] + a, this.oz + mid[1] + b));
        const k = ids.indexOf(at);
        if (k < 0 || prev.has(ids[1 - k])) continue;
        prev.set(ids[1 - k], { at, points: [sides[k], sides[1 - k]].map(([a, b]) => [this.ox + mid[0] + a, this.oz + mid[1] + b]) });
        queue.push(ids[1 - k]);
      }
    }
    const path = [];
    for (let at = to; prev.get(at); at = prev.get(at).at) path.unshift(...prev.get(at).points);
    path.push([clamp(x, this.ox + plan.rooms[to].x + 0.4, this.ox + plan.rooms[to].x + plan.rooms[to].w - 0.4), clamp(z, this.oz + plan.rooms[to].z + 0.4, this.oz + plan.rooms[to].z + plan.rooms[to].d - 0.4)]);
    const trip = (this.trip = {});
    for (const [px, pz] of path) {
      const t = this.e.rig.target;
      const a = t.clone();
      await this.e.tween(Math.hypot(px - a.x, pz - a.z) / 3.4, (k) => {
        if (this.trip !== trip) return;
        t.x = a.x + (px - a.x) * k;
        t.z = a.z + (pz - a.z) * k;
      }, ease.linear);
      if (this.trip !== trip) return;
    }
  }
  frontYaw() {
    const [, , nx, nz] = this.frontDoor();
    return Math.atan2(nx, nz);
  }
}
export { WALL_H, INSIDE, ITEMS, ROOMS };
