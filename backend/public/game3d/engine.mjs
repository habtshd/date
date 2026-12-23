// Small 3D engine shared by both games: renderer, light, camera rig, touch input, tweens, particles.
import { loadPeople } from './props.mjs';
import * as T from './vendor/three.min.mjs';

export { T };
export const ease = {
  linear: (k) => k,
  out: (k) => 1 - (1 - k) ** 3,
  inOut: (k) => (k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2),
  back: (k) => 1 + 2.7 * (k - 1) ** 3 + 1.7 * (k - 1) ** 2,
  bounce: (k) => {
    const n = 7.5625;
    const q = 2.75;
    if (k < 1 / q) return n * k * k;
    if (k < 2 / q) return n * (k -= 1.5 / q) * k + 0.75;
    if (k < 2.5 / q) return n * (k -= 2.25 / q) * k + 0.9375;
    return n * (k -= 2.625 / q) * k + 0.984375;
  },
};
export const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
export const lerp = (a, b, k) => a + (b - a) * k;
const angleNear = (from, to) => to + Math.round((from - to) / (Math.PI * 2)) * Math.PI * 2;

const SKIES = [
  { top: '#4f9fdc', low: '#dcefff', sun: '#fff1d6', sunI: 2.6, hemi: 1.0, ground: '#7c9a58', at: [9, 14, 7] }, // morning
  { top: '#3b8fd6', low: '#cfeaff', sun: '#ffffff', sunI: 2.9, hemi: 1.1, ground: '#86a35c', at: [6, 16, -5] }, // noon
  { top: '#4a5a9c', low: '#ffb98a', sun: '#ffc58a', sunI: 2.5, hemi: 0.85, ground: '#8a8a52', at: [-12, 8, 8] }, // sunset
  { top: '#12183a', low: '#46407a', sun: '#9fb4ff', sunI: 1.25, hemi: 0.6, ground: '#3f5644', at: [-7, 13, 9] }, // night
];

// Kenney's stock colours, swapped for a warmer palette. '*' applies to every model that has no own entry.
const LEAVES = { 'tree-default': '#5f9440', 'tree-oak': '#4d8238', 'tree-detailed': '#7ba346', 'tree-fat': '#3f7a45', 'tree-palm': '#6d9a3c', 'tree-small': '#88ab4a' };
const PALETTE = {
  '#d4a76c': { '*': '#b98350', bookcaseClosedWide: '#7d5233', desk: '#8a5a37', bookcaseClosedDoors: '#93623c', cabinetTelevision: '#6f4a31', bookcaseOpen: '#a06c3f', bear: '#a9713f', bedDouble: '#8f5f3b', kitchenCabinet: '#5d8a86', kitchenCabinetDrawer: '#5d8a86', kitchenSink: '#5d8a86' },
  '#ba925e': { '*': '#9c6a3e', kitchenCabinet: '#476e6b', kitchenSink: '#476e6b', pottedPlant: '#b5613c' },
  '#e87b4d': { '*': '#d0743f', loungeSofa: '#2f7f86', loungeChair: '#d08a35', loungeSofaLong: '#2f7f86', loungeSofaOttoman: '#c9563f', bedDouble: '#7c5aa6', bedSingle: '#3d86b8', chairDesk: '#38475a', tableCloth: '#b9423c', chairCushion: '#3f8d68', stoolBar: '#c25a3a' },
  '#2cd8b8': { '*': '#79ab4b', 'plant-bush': '#5c9142', 'plant-bushLarge': '#669a45', 'rock-largeA': '#8a9a62', 'rock-smallA': '#8a9a62' },
  '#29c9ab': { '*': '#5a9140', ...LEAVES },
  '#e28357': { '*': '#80583a', 'rock-largeA': '#a39a8e', 'rock-smallA': '#a39a8e', 'rock-smallFlatA': '#b0a79a' },
  '#5ce09c': { '*': '#4f9c4c' },
  '#ba623d': { '*': '#8f4630' },
  '#b8e2e8': { '*': '#cfc5b4' },
  '#9ab5ba': { '*': '#a89d8c' },
  '#a8d3d3': { '*': '#b9c4c9' },
  '#b2d3c4': { '*': '#a9c3cb' },
  '#d6e8de': { '*': '#e4e9ea' },
  '#5e7777': { '*': '#5b6670' },
  '#2a3535': { '*': '#262b31' },
  '#ff8e62': { '*': '#a9774b' },
  '#c46d4b': { '*': '#8a5f3c' },
};

// ── Camera rig: orbit around a point, or stand inside and look around ───────
class Rig {
  constructor(camera) {
    this.camera = camera;
    this.look = new T.Vector3();
    this.set({ mode: 'orbit', target: [0, 0, 0], yaw: 0.6, pitch: 0.8, radius: 8 });
    this.snap();
  }
  // radius = size of what must fit on screen; the distance follows from the screen shape.
  set({ mode = 'orbit', target, yaw, pitch, radius, minPitch = 0.12, maxPitch = 1.5, zoom = [0.35, 2], bounds = null, spin = 0 }) {
    this.mode = mode;
    if (target) this.target = new T.Vector3(...target);
    if (yaw !== undefined) this.yaw = this.yaw === undefined ? yaw : angleNear(this.yaw, yaw);
    if (pitch !== undefined) this.pitch = pitch;
    if (radius) this.radius = radius;
    this.zoom = 1;
    this.zoomRange = zoom;
    this.minPitch = minPitch;
    this.maxPitch = maxPitch;
    this.bounds = bounds; // walk mode: (x, z) => [x, z] kept inside the house
    this.spin = spin;
    this.home = this.target.clone();
  }
  distance() {
    const v = (this.camera.fov * Math.PI) / 360;
    const usable = this.usable || 1;
    const h = Math.atan(Math.tan(v) * this.camera.aspect);
    return (this.radius / Math.sin(Math.min(h, Math.atan(Math.tan(v) * usable)))) * this.zoom;
  }
  goal() {
    const cp = Math.cos(this.pitch);
    const dir = new T.Vector3(Math.sin(this.yaw) * cp, Math.sin(this.pitch), Math.cos(this.yaw) * cp);
    if (this.mode === 'walk') return { pos: this.target.clone(), look: this.target.clone().sub(dir) };
    return { pos: this.target.clone().addScaledVector(dir, this.distance()), look: this.target.clone() };
  }
  snap() {
    const g = this.goal();
    this.camera.position.copy(g.pos);
    this.look.copy(g.look);
    this.camera.lookAt(this.look);
  }
  rotate(dx, dy) {
    const s = this.mode === 'walk' ? -0.0042 : 0.0062;
    this.yaw -= dx * s;
    this.pitch = this.mode === 'walk' ? clamp(this.pitch - dy * 0.0036, -0.9, 0.9) : clamp(this.pitch + dy * 0.005, this.minPitch, this.maxPitch);
    this.spin = 0;
  }
  pinch(scale) {
    if (this.mode === 'walk') this.camera.fov = clamp(this.camera.fov * scale, 35, 78);
    else this.zoom = clamp(this.zoom * scale, this.zoomRange[0], this.zoomRange[1]);
    this.camera.updateProjectionMatrix();
  }
  pan(dx, dy) {
    const k = this.mode === 'walk' ? 0.008 : this.distance() * 0.0016;
    const s = Math.sin(this.yaw);
    const c = Math.cos(this.yaw);
    this.target.x += (-dx * c - dy * s) * k;
    this.target.z += (dx * s - dy * c) * k;
    this.limit();
  }
  limit() {
    if (this.mode === 'walk' && this.bounds) [this.target.x, this.target.z] = this.bounds(this.target.x, this.target.z);
    if (this.mode === 'orbit') {
      this.target.x = clamp(this.target.x, this.home.x - this.radius, this.home.x + this.radius);
      this.target.z = clamp(this.target.z, this.home.z - this.radius, this.home.z + this.radius);
    }
  }
  walkTo(x, z) {
    this.target.x = x;
    this.target.z = z;
    this.limit();
  }
  update(dt) {
    if (this.spin) this.yaw += this.spin * dt;
    const g = this.goal();
    const k = 1 - Math.exp(-dt * 7);
    this.camera.position.lerp(g.pos, k);
    // Inside, the look point must follow quickly or turning the head feels heavy.
    this.look.lerp(g.look, this.mode === 'walk' ? 1 - Math.exp(-dt * 12) : k);
    this.camera.lookAt(this.look);
  }
}

// ── Particles: one draw call per blend mode ─────────────────────────────────
class Particles {
  constructor(scene, additive, max = 500) {
    this.max = max;
    this.list = [];
    this.pos = new Float32Array(max * 3);
    this.look = new Float32Array(max * 4);
    this.size = new Float32Array(max);
    const geo = new T.BufferGeometry();
    geo.setAttribute('position', new T.BufferAttribute(this.pos, 3).setUsage(T.DynamicDrawUsage));
    geo.setAttribute('look', new T.BufferAttribute(this.look, 4).setUsage(T.DynamicDrawUsage));
    geo.setAttribute('size', new T.BufferAttribute(this.size, 1).setUsage(T.DynamicDrawUsage));
    this.mat = new T.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      ...(additive && { blending: T.AdditiveBlending }),
      uniforms: { scale: { value: 500 } },
      vertexShader: `attribute vec4 look; attribute float size; uniform float scale; varying vec4 vLook;
        void main(){ vLook = look; vec4 mv = modelViewMatrix * vec4(position,1.); gl_PointSize = size*scale/-mv.z; gl_Position = projectionMatrix*mv; }`,
      fragmentShader: `varying vec4 vLook;
        void main(){ float r = length(gl_PointCoord-.5)*2.; float a = smoothstep(1.,${additive ? '.0' : '.1'},r)*vLook.a; if(a<.01) discard;
        gl_FragColor = vec4(vLook.rgb,a);
        #include <colorspace_fragment>
        }`,
    });
    this.points = new T.Points(geo, this.mat);
    this.points.frustumCulled = false;
    this.points.renderOrder = 5;
    scene.add(this.points);
  }
  add(p) {
    if (this.list.length >= this.max) this.list.shift();
    const c = new T.Color(p.color || '#fff');
    this.list.push({ vx: 0, vy: 0, vz: 0, g: 0, drag: 0, grow: 0, a: 1, size: 0.1, life: 1, ...p, r: c.r, gr: c.g, b: c.b, t: 0 });
  }
  update(dt) {
    let n = 0;
    this.list = this.list.filter((p) => (p.t += dt) < p.life);
    for (const p of this.list) {
      const slow = Math.exp(-p.drag * dt);
      p.vx *= slow;
      p.vz *= slow;
      p.vy = p.vy * slow - p.g * dt;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      p.z += p.vz * dt;
      if (p.floor !== undefined && p.y < p.floor) {
        p.y = p.floor;
        p.vy *= -0.35;
        p.vx *= 0.6;
        p.vz *= 0.6;
      }
      const k = p.t / p.life;
      this.pos.set([p.x, p.y, p.z], n * 3);
      this.look.set([p.r, p.gr, p.b, p.a * Math.min(1, k * 8) * (1 - k * k)], n * 4);
      this.size[n] = p.size * (1 + p.grow * k);
      n += 1;
    }
    const geo = this.points.geometry;
    geo.setDrawRange(0, n);
    for (const key of ['position', 'look', 'size']) geo.attributes[key].needsUpdate = true;
  }
}

export class Engine {
  constructor(canvas) {
    this.canvas = canvas;
    this.renderer = new T.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'high-performance' });
    this.renderer.toneMapping = T.ACESFilmicToneMapping;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = T.PCFShadowMap;
    this.scene = new T.Scene();
    this.camera = new T.PerspectiveCamera(42, 1, 0.05, 220);
    this.rig = new Rig(this.camera);
    this.maxRatio = Math.min(2, window.devicePixelRatio || 1);
    this.ratio = this.maxRatio;
    this.insets = { top: 0, bottom: 0 };
    this.time = 0;
    this.jobs = [];
    this.models = {};
    this.itemCache = new Map();
    this.raycaster = new T.Raycaster();
    this.reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

    const pmrem = new T.PMREMGenerator(this.renderer);
    this.scene.environment = pmrem.fromScene(new T.RoomEnvironment(), 0.04).texture;
    pmrem.dispose();
    this.scene.environmentIntensity = 0.38;
    this.hemi = new T.HemisphereLight('#fff', '#888', 1);
    this.sun = new T.DirectionalLight('#fff', 2.5);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    this.sun.shadow.bias = -0.0004;
    this.sun.shadow.normalBias = 0.03;
    this.scene.add(this.hemi, this.sun, this.sun.target);
    this.skyMat = new T.ShaderMaterial({
      side: T.BackSide,
      depthWrite: false,
      fog: false,
      uniforms: { top: { value: new T.Color() }, low: { value: new T.Color() } },
      vertexShader: 'varying vec3 v; void main(){ v = normalize(position); gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }',
      fragmentShader: `uniform vec3 top; uniform vec3 low; varying vec3 v;
        void main(){ gl_FragColor = vec4(mix(low, top, smoothstep(-.05,.6,v.y)),1.);
        #include <colorspace_fragment>
        }`,
    });
    this.sky = new T.Mesh(new T.SphereGeometry(150, 24, 12), this.skyMat);
    this.scene.add(this.sky);
    this.scene.fog = new T.Fog('#fff', 40, 120);
    this.soft = new Particles(this.scene, false);
    this.glow = new Particles(this.scene, true);

    this.matModel = new T.MeshStandardMaterial({ vertexColors: true, roughness: 0.72, metalness: 0.02 });
    this.matGhost = new T.MeshStandardMaterial({ color: '#5fd4ff', emissive: '#1a7fb0', transparent: true, opacity: 0.62, roughness: 0.4, depthWrite: false });
    this.matBad = new T.MeshStandardMaterial({ color: '#ff6a55', emissive: '#a01c10', transparent: true, opacity: 0.75, roughness: 0.4 });
    this.matGood = new T.MeshStandardMaterial({ vertexColors: true, emissive: '#3dce75', emissiveIntensity: 0.55, roughness: 0.6 });
    for (const m of [this.matModel, this.matGhost, this.matBad, this.matGood]) m.userData.keep = true;

    this.root = new T.Group();
    this.scene.add(this.root);
    this.setSky(0);
    this.bindInput();
    this.onResize = () => this.resize();
    window.addEventListener('resize', this.onResize);
    this.resize();
  }

  // ── Loading ───────────────────────────────────────────────────────────────
  // The people are by far the biggest file and only the coffee ceremony needs them.
  async load(url, people = false) {
    await Promise.all([
      this.pack || this.loadModels(url),
      people && loadPeople(new URL('people.bin', new URL(url, document.baseURI))),
    ]);
  }
  async loadModels(url) {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`models ${res.status}`);
    const buf = await res.arrayBuffer();
    const head = new DataView(buf).getUint32(0, true);
    this.pack = { buf, base: 4 + head, index: JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, head))) };
  }
  geometry(name) {
    if (this.models[name]) return this.models[name];
    const m = this.pack.index[name];
    if (!m) throw new Error(`no model ${name}`);
    const { buf, base } = this.pack;
    const q = new Uint16Array(buf, base + m.p, m.n * 3);
    const pos = new Float32Array(m.n * 3);
    for (let i = 0; i < pos.length; i += 1) pos[i] = m.min[i % 3] + (q[i] / 65535) * (m.max[i % 3] - m.min[i % 3]);
    const nor = Float32Array.from(new Int8Array(buf, base + m.q, m.n * 3), (v) => v / 127);
    const raw = new Uint8Array(buf, base + m.c, m.n * 3);
    const col = new Float32Array(m.n * 3);
    const known = new Map();
    for (let i = 0; i < raw.length; i += 3) {
      const key = (raw[i] << 16) | (raw[i + 1] << 8) | raw[i + 2];
      if (!known.has(key)) {
        const hex = `#${key.toString(16).padStart(6, '0')}`;
        const swap = PALETTE[hex];
        known.set(key, new T.Color(swap ? swap[name] || swap['*'] : hex));
      }
      known.get(key).toArray(col, i);
    }
    const geo = new T.BufferGeometry();
    geo.setAttribute('position', new T.BufferAttribute(pos, 3));
    geo.setAttribute('normal', new T.BufferAttribute(nor, 3));
    geo.setAttribute('color', new T.BufferAttribute(col, 3));
    geo.setIndex(new T.BufferAttribute(new Uint16Array(buf, base + m.x, m.i), 1));
    geo.userData.keep = true;
    this.models[name] = geo;
    return geo;
  }
  model(name, scale = 1) {
    const mesh = new T.Mesh(this.geometry(name), this.matModel);
    mesh.scale.setScalar(scale);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    return mesh;
  }
  // Several copies of one model in a single draw call. spots: [x, y, z, turn, scale]
  scatter(name, spots, shadow = true) {
    const mesh = new T.InstancedMesh(this.geometry(name), this.matModel, spots.length);
    const o = new T.Object3D();
    spots.forEach(([x, y, z, turn = 0, scale = 1], i) => {
      o.position.set(x, y, z);
      o.rotation.y = turn;
      o.scale.setScalar(scale);
      o.updateMatrix();
      mesh.setMatrixAt(i, o.matrix);
    });
    mesh.castShadow = shadow;
    mesh.receiveShadow = true;
    return mesh;
  }

  // ── Scene ─────────────────────────────────────────────────────────────────
  setSky(i) {
    const s = SKIES[i % SKIES.length];
    this.skyMat.uniforms.top.value.set(s.top);
    this.skyMat.uniforms.low.value.set(s.low);
    this.scene.fog.color.set(s.low);
    this.hemi.color.set(s.low);
    this.hemi.groundColor.set(s.ground);
    this.hemi.intensity = s.hemi;
    this.sun.color.set(s.sun);
    this.sun.intensity = s.sunI;
    this.sunDir = new T.Vector3(...s.at).normalize();
    this.night = i % SKIES.length === 3;
    this.groundColor = s.ground;
  }
  // Keep the shadow map tight around what matters, or shadows turn blurry.
  focusShadow(x, z, size) {
    const cam = this.sun.shadow.camera;
    cam.left = cam.bottom = -size;
    cam.right = cam.top = size;
    cam.near = 1;
    cam.far = 60;
    cam.updateProjectionMatrix();
    this.sun.target.position.set(x, 0, z);
    this.sun.position.set(x, 0, z).addScaledVector(this.sunDir, 28);
  }
  reset() {
    this.jobs = [];
    this.soft.list = [];
    this.glow.list = [];
    this.onFrame = null;
    this.onTap = null;
    this.onHold = null;
    this.root.traverse((o) => {
      if (o.isInstancedMesh) o.dispose();
      if (o.geometry && !o.geometry.userData.keep) o.geometry.dispose();
      for (const m of [].concat(o.material || [])) {
        if (m.userData.keep) continue;
        for (const v of Object.values(m)) if (v && v.isTexture && !v.userData.keep) v.dispose();
        m.dispose();
      }
    });
    this.scene.remove(this.root);
    this.root = new T.Group();
    this.scene.add(this.root);
    this.camera.fov = 42;
    this.camera.updateProjectionMatrix();
  }

  // ── Time ──────────────────────────────────────────────────────────────────
  // After reset() pending tweens never resolve, so an abandoned level simply stops.
  tween(seconds, step, curve = ease.out) {
    return new Promise((done) => this.jobs.push({ t: 0, seconds: Math.max(0.001, seconds), step, curve, done }));
  }
  wait(ms) {
    return this.tween(ms / 1000, () => {});
  }
  frame(dt) {
    this.time += dt;
    for (const j of this.jobs.slice()) {
      j.t += dt;
      const k = Math.min(1, j.t / j.seconds);
      j.step(j.curve(k), k);
      if (k >= 1) {
        const at = this.jobs.indexOf(j);
        if (at >= 0) this.jobs.splice(at, 1);
        j.done();
      }
    }
    this.onFrame?.(dt, this.time);
    this.frameView(1 - Math.exp(-dt * 6));
    this.rig.update(dt);
    this.sky.position.copy(this.camera.position);
    this.soft.update(dt);
    this.glow.update(dt);
    this.renderer.render(this.scene, this.camera);
  }
  start() {
    if (this.raf) return;
    let last = performance.now();
    let slow = 0;
    const loop = (now) => {
      this.raf = requestAnimationFrame(loop);
      const gap = now - last;
      last = now;
      if (document.hidden) return;
      // Phones that can't keep up get fewer pixels first, then lose shadows.
      slow = gap > 34 && gap < 250 ? slow + 1 : Math.max(0, slow - 0.5);
      if (slow > 40) {
        slow = 0;
        if (this.ratio > 1) {
          this.ratio = Math.max(1, this.ratio - 0.5);
          this.resize();
        } else if (this.sun.castShadow) this.sun.castShadow = false;
      }
      this.frame(this.paused ? 0 : Math.min(0.05, gap / 1000));
    };
    this.raf = requestAnimationFrame(loop);
  }
  stop() {
    cancelAnimationFrame(this.raf);
    this.raf = 0;
    this.reset();
  }

  setInsets(top, bottom) {
    this.insets = { top, bottom };
  }
  // Shifts the picture so its centre sits between the top bar and the bottom panel.
  frameView(k = 1) {
    const w = this.canvas.clientWidth;
    const h = this.canvas.clientHeight;
    if (!w || !h) return;
    const now = (this.shown ||= { top: 0, bottom: 0 });
    now.top = lerp(now.top, this.insets.top, k);
    now.bottom = lerp(now.bottom, this.insets.bottom, k);
    this.camera.setViewOffset(w, h, 0, (now.bottom - now.top) / 2, w, h);
    this.rig.usable = clamp((h - now.top - now.bottom) / h, 0.35, 1);
  }
  resize() {
    const w = this.canvas.clientWidth;
    const h = this.canvas.clientHeight;
    if (!w || !h) return;
    this.renderer.setPixelRatio(this.ratio);
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.frameView();
    const px = (h * this.ratio) / (2 * Math.tan((this.camera.fov * Math.PI) / 360));
    this.soft.mat.uniforms.scale.value = px;
    this.glow.mat.uniforms.scale.value = px;
  }

  // ── Input ─────────────────────────────────────────────────────────────────
  bindInput() {
    const el = this.canvas;
    const points = new Map();
    let moved = 0;
    let downAt = 0;
    let held = null;
    let gap = 0;
    let mid = null;
    const spread = () => {
      const [a, b] = [...points.values()];
      return { gap: Math.hypot(a.x - b.x, a.y - b.y), mid: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 } };
    };
    el.addEventListener('pointerdown', (e) => {
      el.setPointerCapture?.(e.pointerId);
      points.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (points.size === 1) {
        moved = 0;
        downAt = performance.now();
        // A game can take the finger for itself (drag furniture, shake the pan, pour).
        held = this.onHold?.(e.clientX, e.clientY) || null;
      } else if (points.size === 2) {
        held?.end?.();
        held = null;
        ({ gap, mid } = spread());
        moved = 99;
      }
    });
    el.addEventListener('pointermove', (e) => {
      const p = points.get(e.pointerId);
      if (!p) return;
      const dx = e.clientX - p.x;
      const dy = e.clientY - p.y;
      p.x = e.clientX;
      p.y = e.clientY;
      moved += Math.abs(dx) + Math.abs(dy);
      if (points.size === 2) {
        const s = spread();
        if (gap > 0 && s.gap > 0) this.rig.pinch(gap / s.gap);
        this.rig.pan(s.mid.x - mid.x, s.mid.y - mid.y);
        ({ gap, mid } = s);
      } else if (held) held.move?.(e.clientX, e.clientY, dx, dy);
      else if (moved > 6) this.rig.rotate(dx, dy);
    });
    const up = (e) => {
      if (!points.delete(e.pointerId)) return;
      if (held) {
        held.end?.(moved);
        held = null;
      }
      if (e.type === 'pointerup' && moved < 10 && performance.now() - downAt < 500) this.onTap?.(e.clientX, e.clientY);
    };
    el.addEventListener('pointerup', up);
    el.addEventListener('pointercancel', up);
    el.addEventListener('wheel', (e) => {
      e.preventDefault();
      this.rig.pinch(Math.exp(e.deltaY * 0.001));
    }, { passive: false });
  }
  aim(x, y) {
    const r = this.canvas.getBoundingClientRect();
    this.camera.updateMatrixWorld();
    this.raycaster.setFromCamera(new T.Vector2(((x - r.left) / r.width) * 2 - 1, 1 - ((y - r.top) / r.height) * 2), this.camera);
    return this.raycaster;
  }
  // First object under the finger from `list`; children count as their listed parent.
  pick(x, y, list) {
    const hit = this.aim(x, y).intersectObjects(list.filter((o) => o.visible), true)[0];
    if (!hit) return null;
    let o = hit.object;
    while (o && !list.includes(o)) o = o.parent;
    return o ? { object: o, point: hit.point, instance: hit.instanceId } : null;
  }
  onPlane(x, y, height = 0) {
    return this.aim(x, y).ray.intersectPlane(new T.Plane(new T.Vector3(0, 1, 0), -height), new T.Vector3());
  }
  // World position -> CSS pixels on the canvas (for speech bubbles).
  toScreen(v) {
    const p = v.clone().project(this.camera);
    return { x: ((p.x + 1) / 2) * this.canvas.clientWidth, y: ((1 - p.y) / 2) * this.canvas.clientHeight, behind: p.z > 1 };
  }

  // ── Effects ───────────────────────────────────────────────────────────────
  dust(x, y, z, n = 14, color = '#c9a47a', spread = 0.5) {
    for (let i = 0; i < n; i += 1) {
      const a = Math.random() * 6.28;
      const s = Math.random() * spread * 2;
      this.soft.add({ x, y: y + 0.05, z, vx: Math.cos(a) * s, vz: Math.sin(a) * s, vy: 0.3 + Math.random() * 0.8, g: 0.6, drag: 2.5, size: 0.16 + Math.random() * 0.2, grow: 1.6, a: 0.5, life: 0.6 + Math.random() * 0.5, color });
    }
  }
  sparkle(x, y, z, n = 18, color = '#ffd468') {
    for (let i = 0; i < n; i += 1) {
      const a = Math.random() * 6.28;
      const s = 0.4 + Math.random() * 1.1;
      this.glow.add({ x, y, z, vx: Math.cos(a) * s, vz: Math.sin(a) * s, vy: 0.8 + Math.random() * 1.8, g: 3.2, drag: 1, size: 0.05 + Math.random() * 0.07, life: 0.6 + Math.random() * 0.6, color });
    }
  }
  steam(x, y, z, power = 1, color = '#ffffff') {
    this.soft.add({ x: x + (Math.random() - 0.5) * 0.05, y, z: z + (Math.random() - 0.5) * 0.05, vx: (Math.random() - 0.5) * 0.12, vz: (Math.random() - 0.5) * 0.12, vy: 0.32 + Math.random() * 0.25 * power, drag: 0.5, size: 0.07 * (0.7 + power * 0.5), grow: 3.4, a: 0.2 * Math.min(1.4, power), life: 1.3 + Math.random() * 0.9, color });
  }
  flame(x, y, z, power = 1, radius = 0.12) {
    const a = Math.random() * 6.28;
    const r = Math.random() * radius;
    this.glow.add({ x: x + Math.cos(a) * r, y, z: z + Math.sin(a) * r, vy: 0.25 + Math.random() * 0.35 * power, drag: 1, size: 0.09 * (0.6 + power * 0.6), grow: -0.7, a: 0.55, life: 0.3 + Math.random() * 0.3, color: Math.random() < 0.5 ? '#ff7a1f' : '#ffb13d' });
  }
  confetti(x, y, z, n = 90) {
    const cols = ['#3dce75', '#ffd23f', '#ef4b4b', '#5fd4ff', '#ffffff'];
    for (let i = 0; i < n; i += 1) {
      const a = Math.random() * 6.28;
      const s = Math.random() * 3;
      this.soft.add({ x, y, z, vx: Math.cos(a) * s, vz: Math.sin(a) * s, vy: 3 + Math.random() * 3.5, g: 5, drag: 0.9, size: 0.1 + Math.random() * 0.09, a: 1, life: 1.8 + Math.random() * 1.2, floor: 0.05, color: cols[i % cols.length] });
    }
  }

  // Renders an object to a small transparent picture for the tray buttons.
  // Must stay synchronous: the canvas is only readable in the same task as the render.
  thumbnail(object, size = 132) {
    const box = new T.Box3().setFromObject(object);
    const mid = box.getCenter(new T.Vector3());
    const radius = box.getSize(new T.Vector3()).length() / 2;
    const cam = new T.PerspectiveCamera(24, 1, 0.01, 60);
    cam.position.copy(mid).add(new T.Vector3(0.62, 0.5, 1).normalize().multiplyScalar((radius / Math.sin((12 * Math.PI) / 180)) * 0.88));
    cam.lookAt(mid);
    const scene = new T.Scene();
    scene.environment = this.scene.environment;
    scene.environmentIntensity = 0.75;
    const sun = new T.DirectionalLight('#fff', 2.4);
    sun.position.set(2, 4, 3);
    scene.add(object, sun);
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(size, size, false);
    this.renderer.setClearColor(0, 0);
    this.renderer.render(scene, cam);
    const out = document.createElement('canvas');
    out.width = out.height = size;
    out.getContext('2d').drawImage(this.canvas, 0, 0);
    scene.remove(object);
    this.resize();
    return out.toDataURL();
  }
}
