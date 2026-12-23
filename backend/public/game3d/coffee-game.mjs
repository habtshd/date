// The 3D coffee ceremony: ten kinds of level, one Ethiopian buna ceremony per ten.
import { GUIDES } from './guides.mjs';
import { T, clamp, ease, lerp } from './engine.mjs';
import { ITEMS, MAT, finalOrders, fits, footprint, cellsOf, samePlace } from './levels.mjs';
import { blow, flowers, ketema, meadow } from './meadow.mjs';
import { soil } from './surfaces.mjs';
import { beanGeometry } from './wares.mjs';
import { CLOTH, PROPS, TEX, itemPicture, label, makeItem, mat, person, paint, texture } from './props.mjs';

// Hand-spun cotton: a plain weave, so the ceremony cloth has a surface without a pattern on it.
const cotton = () => texture('cotton', 128, (g, s) => {
  g.fillStyle = '#fff';
  g.fillRect(0, 0, s, s);
  for (let i = 0; i < s; i += 4) {
    g.fillStyle = 'rgba(0,0,0,.05)';
    g.fillRect(i, 0, 2, s);
    g.fillRect(0, i, s, 2);
    g.fillStyle = 'rgba(255,255,255,.5)';
    g.fillRect(i + 2, 0, 1, s);
  }
  for (let i = 0; i < 700; i += 1) {
    g.fillStyle = `rgba(90,70,45,${0.02 + Math.random() * 0.05})`;
    g.fillRect(Math.random() * s, Math.random() * s, 2, 1);
  }
}, [14, 14]);

const CELL = 0.62; // the mat is 5x5 of these
const say = (n) => ITEMS[n].am;
// Ceremony cloths are woven cotton, not paint: muted and warm, or the mat reads as a pond.
const CLOTHS = [
  ['#c9bda2', '#8d2f3c', '#2f7a4b'],
  ['#d6c7a8', '#7a4a1e', '#b8872f'],
  ['#c3b49b', '#2f6a52', '#9c6b2f'],
  ['#d2bfa4', '#5b3b4a', '#8d7a34'],
  ['#cab9a0', '#9c3b24', '#30634a'],
];
const SUGAR = ['ያለ ስኳር', '1 ስኳር', '2 ስኳር', '3 ስኳር'];
const EXTRA = { none: '', tenaAdam: '🌿 ጤና አዳም', salt: '🧂 ጨው', butter: '🧈 ቅቤ' };

// The scene every coffee level is played in: a grass mat under a tree, guests on stools.
class Ceremony {
  constructor(engine, level) {
    this.e = engine;
    this.level = level;
    this.root = new T.Group();
    engine.root.add(this.root);
    this.items = new Map();
    this.actors = []; // everyone who breathes: guests and the host
    engine.setSky(level.sky);
    engine.focusShadow(0, 0, 6);
  }
  ground() {
    const e = this.e;
    const floor = new T.Mesh(new T.CircleGeometry(60, 40).rotateX(-Math.PI / 2), soil());
    floor.receiveShadow = true;
    // Outdoors the yard lies a step below the veranda.
    const yard = this.level.indoors ? -0.01 : -0.24;
    floor.position.y = yard;
    this.root.add(floor);
    // The ketema: fresh grass strewn around the cloth the tools stand on.
    const outer = MAT.w * CELL * 0.84;
    const inner = MAT.w * CELL * 0.6;
    const rug = new T.Mesh(new T.CircleGeometry(outer, 48).rotateX(-Math.PI / 2), new T.MeshStandardMaterial({ color: '#6f8f3e', map: TEX.grass(), roughness: 1 }));
    rug.position.y = 0.004;
    rug.receiveShadow = true;
    // Plain woven cotton with the colour kept to a border band — a patterned disc reads as a picnic rug.
    const [base, warp, weft] = CLOTHS[this.level.cloth % CLOTHS.length];
    const cloth = new T.Mesh(new T.CircleGeometry(inner, 160).rotateX(-Math.PI / 2), new T.MeshStandardMaterial({ color: base, map: cotton(), roughness: 1 }));
    cloth.position.y = 0.009;
    cloth.receiveShadow = true;
    const band = new T.Mesh(new T.RingGeometry(inner * 0.86, inner, 160, 1).rotateX(-Math.PI / 2), new T.MeshStandardMaterial({ color: warp, map: cotton(), roughness: 1 }));
    band.position.y = 0.0105;
    const thread = new T.Mesh(new T.RingGeometry(inner * 0.9, inner * 0.925, 160, 1).rotateX(-Math.PI / 2), new T.MeshStandardMaterial({ color: weft, roughness: 1 }));
    thread.position.y = 0.011;
    // A braided rim so the cloth has an edge instead of ending in a hard circle.
    const rim = new T.Mesh(new T.TorusGeometry(inner, 0.015, 8, 180).rotateX(Math.PI / 2), new T.MeshStandardMaterial({ color: weft, roughness: 0.95 }));
    rim.position.y = 0.012;
    this.root.add(rug, cloth, band, thread, rim);
    this.corner();
    // Cut ketema lying round the cloth, flowers in it, and a swaying yard beyond.
    const blooms = [];
    for (let i = 0; i < 46; i += 1) {
      const a = Math.random() * 6.28;
      const r = inner + 0.05 + Math.random() * (outer - inner - 0.1);
      blooms.push([Math.cos(a) * r, 0.022, Math.sin(a) * r]);
    }
    this.root.add(ketema(inner + 0.02, outer + 0.05), meadow(yard), ...flowers(blooms));
    const trees = [];
    const bushes = [];
    for (let i = 0; i < 22; i += 1) {
      const a = (i / 22) * 6.28 + Math.random() * 0.3;
      const r = 6 + Math.random() * 18;
      (i % 3 ? trees : bushes).push([Math.cos(a) * r, this.level.indoors ? 0 : -0.24, Math.sin(a) * r, Math.random() * 6, 0.8 + Math.random() * 0.5]);
    }
    this.root.add(e.scatter('tree-oak', trees), e.scatter('plant-bushLarge', bushes));
    return this;
  }
  // The coffee corner of the player's own house. With a connection it is inside: wooden floor and the
  // salon furniture. Without one it is outside, on the veranda (በረንዳ) in front of the house.
  // Walls are one-sided, so turning the camera behind them never blocks the ceremony.
  corner() {
    const { e } = this;
    const inside = this.level.indoors;
    const edge = -3.5; // the two walls stand here
    const far = 3.6; // open sides end here
    const size = far - edge;
    const mid = (far + edge) / 2;
    const wood = TEX.wood('#b07a48').clone();
    wood.repeat.set(size / 2, size / 2);
    wood.needsUpdate = true;
    const floor = new T.Mesh(new T.PlaneGeometry(size, size).rotateX(-Math.PI / 2), new T.MeshStandardMaterial({ map: wood, roughness: 0.65 }));
    floor.position.set(mid, -0.002, mid);
    floor.receiveShadow = true;
    if (inside) this.root.add(floor);
    const panel = (w, h, color, x, y, z, turn) => {
      const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshStandardMaterial({ color, roughness: 0.9 }));
      m.position.set(x, y, z);
      m.rotation.y = turn;
      m.receiveShadow = true;
      this.root.add(m);
    };
    const sides = [[0, (o, d) => [o, edge + d]]];
    if (inside) sides.push([Math.PI / 2, (o, d) => [edge + d, o]]);
    for (const [turn, at] of sides) {
      const put = (w, h, color, along, y, depth) => {
        const [x, z] = at(along, depth);
        panel(w, h, color, x, y, z, turn);
      };
      put(size, 2.5, inside ? '#f3e3c8' : '#e9cfa6', mid, 1.25, 0);
      put(size, 0.16, inside ? '#8a5836' : '#a79c8d', mid, 0.08, 0.01); // skirting outside, stone footing
      put(1.3, 1.0, '#fdfaf3', 0.9, 1.55, 0.01); // window frame
      put(1.14, 0.84, '#a9d8ee', 0.9, 1.55, 0.02);
      put(0.07, 0.84, '#fdfaf3', 0.9, 1.55, 0.03);
    }
    const spots = [[-2.2, edge + 0.55, 0], [2.3, edge + 0.55, 0], [edge + 0.55, -1.6, Math.PI / 2], [edge + 0.55, 0.4, Math.PI / 2], [0.1, edge + 0.55, 0]];
    const home = this.level.home?.length ? this.level.home : ['sofa', 'plant', 'lamp'];
    if (!inside) {
      this.veranda(edge, far);
      return;
    }
    home.slice(0, spots.length).forEach((id, i) => {
      const o = makeItem(e, id);
      const [x, z, turn] = spots[i];
      o.position.set(x, 0.005, z);
      o.rotation.y = turn;
      this.root.add(o);
    });
  }
  // A raised cement floor, the front door, an iron awning on wooden posts and low side railings.
  veranda(edge, far) {
    const size = far - edge;
    const mid = (far + edge) / 2;
    const add = (w, h, d, material, x, y, z, tilt = 0) => {
      const m = new T.Mesh(new T.BoxGeometry(w, h, d), material);
      m.position.set(x, y, z);
      m.rotation.x = tilt;
      m.castShadow = m.receiveShadow = true;
      this.root.add(m);
    };
    const plain = (color, roughness = 0.9) => new T.MeshStandardMaterial({ color, roughness });
    add(size, 0.24, size, plain('#b9a894'), mid, -0.123, mid); // slab
    add(size, 0.07, 0.35, plain('#a79c8d'), mid, -0.2, far + 0.17); // step down to the yard
    const wood = mat('#8a5836', 0.7);
    add(1.05, 2.0, 0.08, wood, -1.1, 1.0, edge + 0.05); // front door
    add(0.08, 0.08, 0.08, mat('#d9b25a', 0.3), -0.72, 1.0, edge + 0.12);
    const iron = new T.MeshStandardMaterial({ color: '#9aa3a8', map: TEX.iron(), roughness: 0.55, metalness: 0.35 });
    add(size + 0.3, 0.06, 1.15, iron, mid, 2.5, edge + 0.55, 0.22); // awning
    for (const x of [edge + 0.1, far - 0.1]) {
      add(0.13, 2.4, 0.13, wood, x, 1.2, edge + 1.0);
      add(0.09, 0.08, size - 1.0, wood, x, 0.62, mid + 0.5); // side rail
      for (let z = edge + 1.6; z <= far; z += 0.6) add(0.07, 0.6, 0.07, wood, x, 0.3, z);
    }
  }
  // Grid cell -> world position on the mat.
  at(x, z, w = 1, d = 1) {
    return new T.Vector3((x + w / 2 - MAT.w / 2) * CELL, 0, (z + d / 2 - MAT.d / 2) * CELL);
  }
  put(p) {
    const o = makeItem(this.e, p.id, CELL);
    const [w, d] = footprint(p.id, p.rot);
    o.position.copy(this.at(p.x, p.z, w, d)).setY(0.01);
    o.rotation.y = (p.rot * Math.PI) / 2;
    this.root.add(o);
    this.items.set(p, o);
    return o;
  }
  clear() {
    for (const o of this.items.values()) this.root.remove(o);
    this.items.clear();
  }
  // Guests sit in a half circle facing the host.
  guests(n) {
    this.people = [];
    const radius = MAT.w * CELL * 0.62;
    for (let i = 0; i < n; i += 1) {
      const a = -1.15 + ((i + 0.5) / n) * 2.3;
      const g = person(this.level.guestSeed * 7 + i * 13 + 1);
      g.position.set(Math.sin(a) * radius, 0, -Math.cos(a) * radius - 0.25);
      g.rotation.y = -a; // face the host in the middle
      g.traverse((o) => { o.castShadow = !o.userData.noShadow; });
      this.root.add(g);
      this.people.push(g);
      this.actors.push(g);
    }
    return this.people;
  }
  // The host's own station: brazier, pan, mortar, jebena, rekebot, and the woman keeping it.
  station({ tools = true, host = true } = {}) {
    const place = (id, x, z, turn = 0) => {
      const o = PROPS[id]();
      o.position.set(x, 0.01, z);
      o.rotation.y = turn;
      o.traverse((c) => { c.castShadow = true; });
      this.root.add(o);
      return o;
    };
    this.incense = place('incense', -1.3, 0.2);
    if (tools) {
      this.brazier = place('brazier', -0.52, 0.62);
      this.pan = place('pan', -0.52, 0.62);
      this.pan.position.y = 0.21; // nested in the brazier's flare, not floating above it
      this.pan.rotation.y = -0.5; // handle out of the camera's way
      this.mortarItem = place('mortar', 0.66, 0.74, -0.4);
      place('matot', 0.02, 0.3);
      this.jebena = place('jebena', 0.02, 0.3, -0.5);
      this.rekebot = place('rekebot', 0.05, -0.42);
      this.cups = this.rekebot.children.filter((c) => c.userData.setFill);
    }
    if (host) {
      // The woman running the ceremony, off to one side so she never hides her own tools.
      const h = person(this.level.guestSeed * 2 + 4); // even seed: female
      // Far enough back that a close view of a tool never fills up with her shoulder.
      h.position.set(-1.4, 0, 1.72);
      h.rotation.y = Math.atan2(1.4, -1.5); // turned in towards the brazier
      h.traverse((o) => { o.castShadow = !o.userData.noShadow; });
      this.root.add(h);
      this.host = h;
      this.actors.push(h);
    }
    return this;
  }
  // One animation tick for the whole ceremony, so no mini-game has to remember the people.
  tick(dt, t) {
    this.smoke(dt);
    blow(t);
    for (const p of this.actors) p.userData.idle(t, dt);
  }
  smoke(dt) {
    if (this.incense && Math.random() < dt * 14) this.e.steam(this.incense.position.x, 0.33, this.incense.position.z, 0.5, '#d9d2c4');
  }
  fire(power, dt) {
    if (!this.brazier) return;
    const n = Math.min(4, Math.ceil(power * dt * 70));
    for (let i = 0; i < n; i += 1) this.e.flame(this.brazier.position.x, 0.21, this.brazier.position.z, power, 0.1);
    if (Math.random() < dt * 5 * power) this.e.steam(this.brazier.position.x, 0.3, this.brazier.position.z, power * 0.6, '#b8b0a4');
  }
  // Every view says what to look AT, so the tool in use is always the thing on screen.
  look(target, { radius = 1, pitch = 0.62, yaw = 0, spin = 0 } = {}) {
    this.e.rig.set({ target: [target.x ?? target[0], target.y ?? target[1], target.z ?? target[2]], radius, pitch, yaw, spin });
  }
  // Where a prop wants the camera: its own spot, lifted to the height of its working face.
  spot(o, y) {
    return o ? [o.position.x, y, o.position.z] : [0, y, 0];
  }
  viewHost({ pitch = 0.68, radius = 1.15, yaw = 0, spin = 0 } = {}) {
    this.look([0, 0.4, 0.25], { radius, pitch, yaw, spin });
  }
  viewAll({ spin = 0 } = {}) {
    // Wide enough for the mat AND the ring of guests sitting outside it.
    this.look([0, 0.55, -0.1], { radius: MAT.w * CELL * 0.72, pitch: 0.58, yaw: 0, spin });
  }
  viewGuests() {
    // From the host's own place, so the player sees the guests' faces, not their shawls.
    // Six guests sit in a wider arc than three, so the frame has to grow with them.
    this.look([0, 0.78, -1.45], { radius: 1.35 + (this.people?.length || 4) * 0.12, pitch: 0.22, yaw: 0 });
  }
  viewTop() {
    // The mat's half-diagonal, or the corner items fall off the screen.
    this.look([0, 0, 0], { radius: MAT.w * CELL * 0.53, pitch: 1.45, yaw: 0 });
  }
  // Close on one tool. Radius is that tool's reach, not the whole mat's.
  viewPan() {
    this.look(this.spot(this.brazier, 0.3), { radius: 0.42, pitch: 0.52, yaw: -0.25 });
  }
  viewMortar() {
    this.look(this.spot(this.mortarItem, 0.26), { radius: 0.42, pitch: 0.5, yaw: -0.15 });
  }
  viewJebena() {
    this.look(this.spot(this.jebena, 0.24), { radius: 0.46, pitch: 0.42, yaw: -0.1 });
  }
  viewSefed(o) {
    this.look(this.spot(o, 0.1), { radius: 0.27, pitch: 0.95, yaw: 0 });
  }
  viewTray() {
    // Steep enough to see into the cups, angled enough to read the jebena's tilt.
    this.look([(this.rekebot?.position.x ?? 0), 0.3, (this.rekebot?.position.z ?? 0) + 0.06], { radius: 0.56, pitch: 0.7, yaw: -0.18 });
  }
  // Over the host's shoulder onto the guest being served.
  viewGuest(p) {
    // A guest's rotation.y already points at the host, so it is the yaw that looks back at them.
    this.look([p.position.x, 0.8, p.position.z], { radius: 0.66, pitch: 0.24, yaw: p.rotation.y });
  }
}

// A still ceremony to look at behind the level menu.
export function previewCoffee(engine, level) {
  const scene = new Ceremony(engine, level);
  scene.ground().station();
  scene.guests(level.guests || 4);
  scene.viewAll({ spin: 0.1 });
  engine.rig.snap();
  engine.onFrame = (dt, t) => {
    scene.tick(dt, t);
    scene.fire(0.35, dt);
  };
  return scene;
}

export function playCoffee(ctx) {
  const { engine: e, hud, level, sfx, haptic, finish } = ctx;
  const scene = new Ceremony(e, level);
  let hearts = level.hearts;
  let hints = 0;
  let done = false;
  const beat = () => hud.hearts(hearts, level.hearts);
  const wrong = (text) => {
    hearts -= 1;
    beat();
    sfx.bad();
    haptic('heavy');
    hud.say(text || 'ተሳስተዋል', 'bad');
    if (hearts <= 0 && !done) {
      done = true;
      setTimeout(() => finish({ ok: false }), 700);
    }
    return hearts > 0;
  };
  const win = async (text) => {
    if (done) return;
    done = true;
    sfx.win();
    haptic('medium');
    hud.say(text || 'በረከት!', 'good', 2300);
    hud.clear();
    e.confetti(0, 1.4, 0, 110);
    scene.people?.forEach((p) => { p.userData.happy = 2.2; });
    await e.wait(1000);
    finish({ ok: true, mistakes: level.hearts - hearts, hints });
  };
  const views = (extra = []) => hud.views([
    { key: 'all', icon: '🪑', name: 'ሁሉም', on: () => scene.viewAll({}) },
    { key: 'host', icon: '🫖', name: 'ጀበና', on: () => scene.viewHost({}) },
    { key: 'top', icon: '🗺️', name: 'ከላይ', on: () => scene.viewTop() },
    ...extra,
  ], 'all');

  scene.ground();
  beat();
  // One frame handler for the scene; a mini-game adds its own work on top and puts this back after.
  const idle = (dt, t) => scene.tick(dt, t);
  e.onFrame = idle;

  // Every step opens with its how-to pop-up.
  const intro = (card, kind = level.kind) => hud.card({ ...card, how: GUIDES[`coffee.${kind}`] });

  const kinds = {
    // 1. Lay out the ceremony: remember where every tool stood on the mat.
    async arrange() {
      scene.guests(level.guests);
      scene.viewTop();
      e.rig.snap();
      hud.title('🌿', 'ዝግጅት', `${level.items.length} ዕቃዎች`);
      await intro({ icon: '🌿', title: 'ሥነ ሥርዓቱን ያዘጋጁ', text: 'ሣሩ ተነጥፏል። እያንዳንዱ ዕቃ የት እንደተቀመጠ ያስታውሱ።', button: '👀 አሳየኝ' });
      const shown = level.items.map((p) => scene.put(p));
      shown.forEach((o) => e.sparkle(o.position.x, 0.3, o.position.z, 5));
      await e.tween(level.viewMs / 1000, (_, k) => hud.time(1 - k), ease.linear);
      hud.time(null);
      scene.clear();
      await placeGame();
    },
    // 2. Sort the good beans from the bad ones before they are washed.
    async pick() {
      // Beans are picked over before anything is lit, so only the host and her censer are out.
      scene.station({ tools: false });
      hud.title('🫘', 'ቡና መልቀም');
      await intro({ icon: '🫘', title: 'ቡናውን ይልቀሙ', text: `በሰፌዱ ውስጥ ${level.bad} የማይጠቅሙ ፍሬዎች አሉ። ሁሉንም ነቅሰው ያውጡ።`, button: '▶ ጀምር' });
      await pickGame();
    },
    // 3. Shake the pan and hold the fire so the beans reach the right roast.
    async roast() {
      scene.station();
      scene.guests(level.guests);
      scene.viewPan();
      e.rig.snap();
      hud.title('🔥', 'ቡና መቁላት');
      await intro({ icon: '🔥', title: 'ቡናውን ይቁሉ', text: 'እሳቱን ተጭነው ይያዙ። ቡናው ምልክት ላይ ሲደርስ ይልቀቁ። ከበዛ ይቃጠላል።', button: '▶ ጀምር' });
      await roastGame(level);
    },
    // 4. Carry the roasted beans to each guest to bless the smoke, in order.
    async aroma() {
      scene.station();
      const people = scene.guests(level.guests);
      scene.viewGuests();
      e.rig.snap();
      hud.title('💨', 'ጭሱን ማሽተት');
      await intro({ icon: '💨', title: 'መዓዛውን ያዳርሱ', text: 'ድስቱን ወደ እንግዶች ያቀርባሉ። የሚጠሩበትን ቅደም ተከተል አስታውሰው ይድገሙት።', button: '▶ ጀምር' });
      // The host carries the roasting pan round the guests, so the station's own pan comes off.
      if (scene.pan) scene.pan.visible = false;
      const pan = PROPS.pan(0.13);
      pan.position.set(0, -5, 0); // parked out of sight until it is carried to the first guest
      scene.root.add(pan);
      await memoryGame({
        rounds: level.rounds,
        reverse: level.reverse,
        beatMs: level.beatMs,
        glow: (i, on) => {
          const p = people[i];
          if (!on) return;
          p.userData.happy = 0.7;
          const head = new T.Vector3();
          p.userData.head.getWorldPosition(head);
          pan.position.copy(head).setY(head.y - 0.25);
          for (let k = 0; k < 6; k += 1) e.steam(pan.position.x, pan.position.y + 0.1, pan.position.z, 1.1, '#efe6d6');
          e.sparkle(pan.position.x, pan.position.y + 0.2, pan.position.z, 6, '#d8b06a');
        },
        pick: (x, y) => {
          const hit = e.pick(x, y, people);
          return hit ? people.indexOf(hit.object) : -1;
        },
        step: () => sfx.roast(),
      });
    },
    // 5. Pound the beans in the mukecha: follow the rhythm.
    async grind() {
      scene.station();
      scene.viewMortar();
      e.rig.snap();
      hud.title('⚱️', 'መውቀጥ');
      await intro({ icon: '⚱️', title: 'በሙቀጫ ይወቅጡ', text: 'ምቱን ያዳምጡ፣ ከዚያ በአንዱ ቁልፍ ይድገሙት። አጭርና ረጅም ዕረፍቱን ያስታውሱ።', button: '▶ ጀምር' });
      await grindGame();
    },
    // 6. Watch the jebena: lift it off the fire the moment it boils over.
    async boil() {
      scene.station();
      scene.guests(level.guests);
      scene.viewJebena();
      e.rig.snap();
      hud.title('🫖', 'በጀበና ማፍላት');
      await intro({ icon: '🫖', title: 'ጀበናውን ይጠብቁ', text: 'ቡናው ሲያገረሽ ወዲያው ጀበናውን ያንሱ። ቀድመው ካነሱ አይደርስም፣ ዘግይተው ከፈሰሰ ይጠፋል።', button: '▶ ጀምር' });
      await boilGame();
    },
    // 7-9. Pour abol, tona and bereka: each guest's order, poured by hand.
    async serve() {
      scene.station();
      scene.guests(level.guests);
      scene.viewGuests();
      e.rig.snap();
      const name = ['አቦል', 'ቶና', 'በረካ'][level.round];
      hud.title('☕', name, `${level.guests} እንግዶች`);
      await intro({ icon: '☕', title: `${name} ይቅዱ`, text: level.round === 0 ? 'እያንዳንዱ እንግዳ የሚፈልገውን ይነግርዎታል። አስታውሰው በትክክል ያቅርቡ።' : 'ትዕዛዛቸው እንደ መጀመሪያው ነው — ግን ቦታ ተቀያይረዋል። በደንብ ይከታተሉ።', button: '▶ ጀምር' });
      await serveGame(level);
    },
    // 10. The whole ceremony end to end, with no instructions in between.
    async grand() {
      scene.station();
      scene.guests(level.guests);
      scene.viewAll({ spin: 0.1 });
      e.rig.snap();
      hud.title('👑', 'ሙሉ ሥነ ሥርዓት', `ደረጃ ${level.level}`);
      await intro({ icon: '👑', title: 'ሙሉ ሥነ ሥርዓት', text: 'ከመቁላት እስከ በረካ — ሦስቱንም ደረጃ በተከታታይ ይጨርሱ።', button: '▶ ጀምር' });
      hud.title('🔥', 'ቁሉ', '1/3');
      scene.viewPan();
      await intro({ icon: '🔥', title: 'ምዕራፍ 1 · ቡና መቁላት' }, 'roast');
      await roastGame(level.roast, true);
      if (done) return;
      hud.title('⚱️', 'ወቅጡ', '2/3');
      scene.viewMortar();
      await intro({ icon: '⚱️', title: 'ምዕራፍ 2 · መውቀጥ' }, 'grind');
      await grindGame(level.grind, true);
      if (done) return;
      hud.title('☕', 'በረካ', '3/3');
      scene.viewGuests();
      await intro({ icon: '☕', title: 'ምዕራፍ 3 · በረካ' }, 'serve');
      await serveGame(level.serve);
    },
  };

  // ── Mini games ────────────────────────────────────────────────────────────
  async function placeGame() {
    const grid = new T.Mesh(new T.PlaneGeometry(MAT.w * CELL, MAT.d * CELL).rotateX(-Math.PI / 2), new T.MeshBasicMaterial({ map: (() => {
      const t = TEX.grid().clone();
      t.repeat.set(MAT.w, MAT.d);
      return t;
    })(), transparent: true, opacity: 0.8, depthWrite: false, depthTest: false }));
    grid.position.y = 0.012;
    grid.renderOrder = 2;
    scene.root.add(grid);
    const goal = new Map(level.items.map((p) => [p.id, p]));
    const placed = new Set();
    const taken = new Set();
    let held = null;
    let heldId = null;
    views();

    const refresh = () => {
      hud.tray(level.tray.filter((id) => !placed.has(id)).map((id) => ({ key: id, img: itemPicture(e, id), name: say(id) })), { onPick: take, onDrag: (id, x, y) => { take(id); moveTo(x, y); } });
      hud.badge(`${placed.size}/${level.items.length}`);
      hud.actions([
        { label: '💡 ፍንጭ', on: hint },
        { label: '🔄 አዙር', on: turn, off: !held || ITEMS[heldId]?.spin === false },
        { label: '✓ አስቀምጥ', main: true, on: drop, off: !held },
      ]);
    };
    const show = () => {
      const c = held.userData.cell;
      const [w, d] = footprint(heldId, c.rot);
      held.position.copy(scene.at(c.x, c.z, w, d)).setY(0.02);
      held.rotation.y = (c.rot * Math.PI) / 2;
      paint(held, fits(c, MAT.w, MAT.d, taken) ? e.matGhost : e.matBad);
    };
    const moveTo = (x, y) => {
      const p = e.onPlane(x, y, 0.02);
      if (!p || !held) return;
      const [w, d] = footprint(heldId, held.userData.cell.rot);
      held.userData.cell.x = clamp(Math.round(p.x / CELL + MAT.w / 2 - w / 2), 0, MAT.w - w);
      held.userData.cell.z = clamp(Math.round(p.z / CELL + MAT.d / 2 - d / 2), 0, MAT.d - d);
      show();
    };
    function take(id) {
      if (placed.has(id) || done) return;
      if (held) scene.root.remove(held);
      heldId = id;
      held = makeItem(e, id, CELL);
      held.userData.cell = { id, x: 2, z: 2, rot: 0 };
      show();
      scene.root.add(held);
      hud.trayPick(id);
      sfx.tap();
      refresh();
    }
    function turn() {
      if (!held) return;
      held.userData.cell.rot = (held.userData.cell.rot + 1) % 4;
      show();
      sfx.tap();
    }
    function drop() {
      const c = held?.userData.cell;
      if (!c) return;
      if (!fits(c, MAT.w, MAT.d, taken)) {
        hud.say('እዚህ አይገባም', 'bad', 1100);
        return;
      }
      const want = goal.get(heldId);
      if (!samePlace(c, want, level.needRot)) {
        wrong('እዚህ አልነበረም');
        return;
      }
      scene.root.remove(held);
      const real = scene.put(want);
      cellsOf(want).forEach((k) => taken.add(k));
      placed.add(heldId);
      sfx.place();
      haptic('medium');
      hud.say('✅ ትክክል! ቀጥሉ', 'good', 1200);
      e.dust(real.position.x, 0.05, real.position.z, 8, '#9fbb63');
      held = null;
      heldId = null;
      refresh();
      if (placed.size >= level.items.length) {
        scene.root.remove(grid);
        scene.viewAll({ spin: 0.18 });
        win('ሥነ ሥርዓቱ ተዘጋጀ!');
      }
    }
    function hint() {
      const id = level.items.find((p) => !placed.has(p.id))?.id;
      if (!id) return;
      hints += 1;
      take(id);
      held.userData.cell = { ...goal.get(id) };
      show();
      hud.say(`💡 ${say(id)} እዚህ ነበር`, '', 2000);
    }
    e.onTap = (x, y) => { if (held) moveTo(x, y); };
    e.onHold = (x, y) => (held && e.pick(x, y, [held, grid]) ? { move: moveTo } : null);
    refresh();
  }

  async function pickGame() {
    const basket = PROPS.popcorn();
    basket.children[1].visible = false; // keep the sefed, drop the popcorn
    basket.position.set(0, 0.01, 0.35); // its own clear spot: nothing stands over the beans
    basket.scale.setScalar(1.35); // up to 150 beans have to lie side by side, not in a heap
    // The stock weave wraps radially on a lathe and reads as a starburst; a calm straw one does not.
    basket.children[0].material = mat('#ffffff', 0.95, { map: TEX.weave('#d9c097', '#c0a273', '#ad8c5c') });
    scene.root.add(basket);
    scene.viewSefed(basket);
    e.rig.snap();
    const geo = beanGeometry(0.0142);
    const good = mat('#8da05a', 0.75);
    const bad = mat('#6b4a2e', 0.8);
    const beans = [];
    const rng = (() => {
      let a = level.seed;
      return () => {
        a = (a * 1103515245 + 12345) & 0x7fffffff;
        return a / 0x7fffffff;
      };
    })();
    const badSet = new Set();
    while (badSet.size < level.bad) badSet.add(Math.floor(rng() * level.beans));
    const spread = 0.145 * basket.scale.x;
    for (let i = 0; i < level.beans; i += 1) {
      const isBad = badSet.has(i);
      const b = new T.Mesh(geo, isBad ? bad : good);
      // A sunflower spiral keeps every bean its own space; the jitter stops it looking printed.
      const a = i * 2.39996 + rng() * 0.5;
      const r = spread * Math.sqrt((i + 0.4) / level.beans) + (rng() - 0.5) * 0.008;
      const dish = 0.036 + (r / spread) ** 2 * 0.03;
      b.position.set(basket.position.x + Math.cos(a) * r, basket.position.y + dish * basket.scale.y, basket.position.z + Math.sin(a) * r);
      b.rotation.set(rng() * 3, rng() * 6, rng() * 3);
      b.castShadow = true;
      b.userData.bad = isBad;
      // At high levels the bad beans look almost like the good ones.
      if (isBad) b.material = mat(`#${new T.Color('#6b4a2e').lerp(new T.Color('#8da05a'), level.stealth * 0.55).getHexString()}`, 0.8);
      scene.root.add(b);
      beans.push(b);
    }
    let found = 0;
    let left = level.seconds;
    hud.badge(`0/${level.bad}`);
    views();
    hud.actions([{ label: '💡 ፍንጭ', on: () => {
      const b = beans.find((x) => x.userData.bad && x.visible);
      if (!b) return;
      hints += 1;
      e.sparkle(b.position.x, b.position.y + 0.1, b.position.z, 12);
    } }]);
    const tick = e.tween(level.seconds, (_, k) => {
      left = level.seconds * (1 - k);
      hud.time(1 - k);
    }, ease.linear);
    tick.then(() => {
      if (!done && found < level.bad) {
        hud.time(null);
        hearts = 1;
        wrong('ጊዜው አለቀ');
      }
    });
    e.onTap = (x, y) => {
      if (done) return;
      const hit = e.pick(x, y, beans.filter((b) => b.visible));
      if (!hit) return;
      const b = hit.object;
      if (b.userData.bad) {
        b.visible = false;
        found += 1;
        sfx.good();
        haptic('light');
        e.dust(b.position.x, b.position.y, b.position.z, 5, '#7a5a36');
        hud.badge(`${found}/${level.bad}`);
        if (found >= level.bad) {
          hud.time(null);
          win('ቡናው ጸዳ!');
        }
      } else if (!wrong('ይህ ጥሩ ፍሬ ነው')) {
        hud.time(null);
      }
    };
  }

  async function memoryGame({ rounds, reverse, beatMs, glow, pick, step }) {
    let tap = null;
    e.onTap = (x, y) => {
      const i = pick(x, y);
      if (i >= 0) tap?.(i);
    };
    views();
    for (let r = 0; r < rounds.length; r += 1) {
      const seq = rounds[r];
      hud.badge(`${r + 1}/${rounds.length}`);
      hud.say(reverse ? '🔄 በተገላቢጦሽ!' : `ዙር ${r + 1}`, '', 1400);
      await e.wait(700);
      for (const n of seq) {
        glow(n, true);
        step(n);
        await e.wait(beatMs * 0.6);
        glow(n, false);
        await e.wait(beatMs * 0.4);
      }
      const want = reverse ? seq.slice().reverse() : seq;
      for (let k = 0; k < want.length; k += 1) {
        hud.badge(`${k}/${want.length}`);
        const got = await new Promise((r2) => { tap = r2; });
        tap = null;
        glow(got, true);
        if (got !== want[k]) {
          if (!wrong('ቅደም ተከተሉ አይደለም')) return;
          k = -1;
          await e.wait(700);
          for (const n of want) {
            glow(n, true);
            await e.wait(beatMs * 0.5);
            glow(n, false);
            await e.wait(beatMs * 0.3);
          }
        } else {
          step(got);
          haptic('light');
        }
      }
      await e.wait(400);
    }
    await win('በትክክል!');
  }

  // Hold the fire; the roast climbs. Let go inside the band around the target.
  async function roastGame(part, quiet = false) {
    const fire = scene.brazier.position;
    const bar = roastBar(fire.x, fire.z);
    scene.root.add(bar.group);
    let heat = 0;
    let roast = 0;
    let holding = false;
    const loop = sfx.loop('fire');
    const beans = new T.InstancedMesh(beanGeometry(0.0138), mat('#9aa862', 0.8), 46);
    const o = new T.Object3D();
    for (let i = 0; i < 46; i += 1) {
      const a = i * 2.4;
      const r = 0.018 * Math.sqrt(i);
      o.position.set(fire.x + Math.cos(a) * r, 0.25, fire.z + Math.sin(a) * r);
      o.updateMatrix();
      beans.setMatrixAt(i, o.matrix);
    }
    beans.castShadow = true;
    scene.root.add(beans);
    const tint = new T.Color();
    e.onFrame = (dt, t) => {
      idle(dt, t);
      bar.face();
      heat = clamp(heat + (holding ? dt * 1.7 : -dt * 1.1), 0, 1);
      const gust = holding && part.batches[bar.index].gust ? 1 + Math.sin(t * 2.6) * part.batches[bar.index].gust : 1;
      if (holding) roast = clamp(roast + (dt / part.batches[bar.index].seconds) * gust, 0, 1.25);
      scene.fire(heat, dt);
      // The beans ride the pan, so the shake reads as one movement.
      const shake = holding ? Math.sin(t * 22) * 0.008 : 0;
      if (scene.pan) scene.pan.position.y = 0.21 + shake;
      beans.position.y = shake;
      beans.material.color.copy(tint.set('#9aa862').lerp(new T.Color('#5a2c12'), Math.min(1, roast)).lerp(new T.Color('#1a1008'), Math.max(0, roast - 1) * 4));
      if (roast > 0.55 && Math.random() < dt * 20 * roast) e.steam(fire.x, 0.38, fire.z, roast, '#c9bdae');
      if (holding && roast > 0.5 && Math.random() < dt * 6) sfx.roast();
      loop.set(heat * 0.8);
      bar.set(roast);
    };
    e.onHold = () => {
      holding = true;
      haptic('light');
      return { end: () => { holding = false; } };
    };
    views();
    for (let i = 0; i < part.batches.length; i += 1) {
      const b = part.batches[i];
      bar.index = i;
      bar.target(b.target, part.tolerance);
      roast = 0;
      hud.badge(`${i + 1}/${part.batches.length}`);
      hud.say('🔥 ተጭነው ይያዙ', '', 1800);
      // Wait until the finger comes off after the roast has started.
      await new Promise((rel) => {
        const check = setInterval(() => {
          if (done) { clearInterval(check); rel(); }
          if (!holding && roast > 0.02) {
            clearInterval(check);
            rel();
          }
        }, 60);
      });
      if (done) break;
      const off = Math.abs(roast - b.target);
      if (off <= part.tolerance) {
        sfx.good();
        e.sparkle(fire.x, 0.45, fire.z, 16);
        hud.say(off < part.tolerance * 0.4 ? '✨ ትክክለኛ ቁላት!' : 'ጥሩ ነው', 'good', 1300);
      } else if (!wrong(roast > b.target ? 'ተቃጥሏል 🔥' : 'ገና ጥሬ ነው')) break;
      await e.wait(part.showMs);
    }
    loop.stop();
    e.onHold = null;
    e.onFrame = idle;
    scene.root.remove(bar.group, beans);
    if (!quiet) await win('ቡናው ደርሷል!');
  }
  // A floating bar over the brazier that shows the roast and the band to stop in.
  function roastBar(x, z) {
    const group = new T.Group();
    group.position.set(x, 0.47, z); // just above the pan, so it reads as that pan's roast
    const back = new T.Mesh(new T.PlaneGeometry(0.9, 0.1), new T.MeshBasicMaterial({ color: '#1d1512', transparent: true, opacity: 0.85, depthTest: false }));
    const band = new T.Mesh(new T.PlaneGeometry(0.1, 0.13), new T.MeshBasicMaterial({ color: '#3dce75', transparent: true, opacity: 0.85, depthTest: false }));
    const fill = new T.Mesh(new T.PlaneGeometry(1, 0.08), new T.MeshBasicMaterial({ color: '#f5bf56', depthTest: false }));
    for (const m of [back, band, fill]) m.renderOrder = 12;
    fill.position.z = 0.002;
    band.position.z = 0.001;
    group.add(back, band, fill);
    group.scale.setScalar(0.62); // the roast view is close: a full-width bar would run off screen
    return {
      group,
      index: 0,
      // Called from the roast loop, so it keeps facing the camera however the player orbits.
      face() {
        group.quaternion.copy(e.camera.quaternion);
      },
      target(v, tol) {
        band.scale.x = (tol * 2 * 0.9) / 0.1;
        band.position.x = (v - 0.5) * 0.9;
      },
      set(v) {
        const k = clamp(v, 0, 1.1) / 1.1;
        fill.scale.x = 0.9 * k;
        fill.position.x = -0.45 + (0.9 * k) / 2;
        fill.material.color.set(v > 1 ? '#f15a45' : '#f5bf56');
      },
    };
  }

  async function grindGame(part = level, quiet = false) {
    const mukecha = scene.mortarItem.position;
    // The mortar comes with a pestle resting in it; swap it for the one we can swing.
    if (scene.mortarItem.userData.pestle) scene.mortarItem.userData.pestle.visible = false;
    const pestle = PROPS.pestle();
    const up = 0.28; // raised, but still standing in the mortar instead of hanging over it
    const down = 0.15;
    pestle.position.set(mukecha.x, up, mukecha.z);
    scene.root.add(pestle);
    // One button. What has to be remembered is the rhythm: which pauses were short and which long.
    let padTap = null;
    const flash = hud.pads([{ icon: '⚱️', name: 'ውቀጥ' }], () => padTap?.(performance.now()));
    const pound = async () => {
      await e.tween(0.1, (k) => { pestle.position.y = lerp(up, down, k); });
      sfx.pound();
      haptic('medium');
      e.dust(mukecha.x, 0.28, mukecha.z, 7, '#6a4426', 0.22);
      await e.tween(0.13, (k) => { pestle.position.y = lerp(down, up, k); });
    };
    const short = Math.max(part.beatMs, 420);
    views();
    for (let r = 0; r < part.rounds.length; r += 1) {
      // The level's beat list sets the pauses: an odd entry is preceded by a long one.
      const long = part.rounds[r].slice(1).map((n) => n % 2 === 1);
      const beats = long.length + 1;
      let threshold = short * 1.7;
      const demo = async () => {
        const at = [];
        for (let k = 0; k < beats; k += 1) {
          if (k) await e.wait(long[k - 1] ? short * 2.4 : short);
          at.push(performance.now());
          flash(0, 180);
          pound();
        }
        // Judge against the pauses as they really played, so a slow phone is not punished.
        const gaps = at.slice(1).map((t, k) => (t - at[k]) / (long[k] ? 2.4 : 1));
        if (gaps.length) threshold = (gaps.reduce((x, y) => x + y, 0) / gaps.length) * 1.7;
        await e.wait(500);
      };
      hud.badge(`${r + 1}/${part.rounds.length}`);
      hud.say('👂 ምቱን ያዳምጡ', '', 1200);
      await e.wait(900);
      await demo();
      hud.say('👆 አሁን እርስዎ', '', 1200);
      let last = 0;
      for (let k = 0; k < beats; k += 1) {
        hud.badge(`${k}/${beats}`);
        const now = await new Promise((r2) => { padTap = r2; });
        padTap = null;
        pound();
        if (k && (now - last > threshold) !== long[k - 1]) {
          if (!wrong('ምቱ አይደለም')) return;
          await e.wait(800);
          await demo();
          k = -1;
        }
        last = now;
      }
      await e.wait(500);
    }
    hud.pads(null);
    scene.root.remove(pestle);
    if (scene.mortarItem.userData.pestle) scene.mortarItem.userData.pestle.visible = true;
    if (!quiet) await win('ተወቅጧል!');
  }

  async function boilGame() {
    let ok = 0;
    const loop = sfx.loop('boil');
    const jebena = scene.jebena;
    // Roasting is over: the pan comes off and the jebena goes onto the coals.
    if (scene.pan) scene.pan.visible = false;
    const seat = scene.brazier.position.clone().setY(0.2);
    jebena.position.copy(seat);
    jebena.rotation.set(0, -0.5, 0);
    scene.viewJebena();
    e.rig.snap();
    let heat = 0;
    let boil = 0;
    let over = -1; // seconds since it boiled over
    let lifted = false;
    views();
    hud.actions([{ label: '🫖 አንሳ', main: true, on: () => lift() }]);
    e.onTap = () => lift();
    e.onFrame = (dt, t) => {
      idle(dt, t);
      if (!lifted) {
        heat = Math.min(1, heat + dt * 0.8);
        boil += dt;
        scene.fire(heat, dt);
        jebena.position.y = seat.y + Math.sin(t * 26) * 0.004 * heat;
        const want = level.pots[ok].seconds;
        const near = clamp((boil - want * 0.6) / (want * 0.4), 0, 1);
        if (Math.random() < dt * (6 + near * 40)) e.steam(seat.x, seat.y + 0.42, seat.z, 0.7 + near, '#f1ece2');
        if (boil > want) {
          if (over < 0) {
            over = 0;
            sfx.pour();
            haptic('medium');
          }
          over += dt;
          // Foam climbing out of the neck.
          for (let i = 0; i < 2; i += 1) e.soft.add({ x: seat.x + (Math.random() - 0.5) * 0.06, y: seat.y + 0.39, z: seat.z + (Math.random() - 0.5) * 0.06, vy: 0.05, vx: (Math.random() - 0.5) * 0.3, vz: (Math.random() - 0.5) * 0.3, g: 1.6, size: 0.035, a: 0.9, life: 0.8, color: '#e8dcc6', floor: 0.02 });
          if (over > level.window && !done) {
            lifted = true;
            if (wrong('ፈሷል!')) restart();
          }
        }
        loop.set(0.2 + clamp(boil / want, 0, 1.3) * 0.8);
      }
    };
    function restart() {
      boil = 0;
      over = -1;
      heat = 0.3;
      jebena.position.copy(seat); // a failed round left it mid-lift
      setTimeout(() => { lifted = false; }, 600);
    }
    async function lift() {
      if (lifted || done) return;
      lifted = true;
      const good = over >= 0 && over <= level.window;
      await e.tween(0.3, (k) => { jebena.position.y = seat.y + k * 0.3; });
      await e.tween(0.3, (k) => { jebena.position.y = seat.y + (1 - k) * 0.3; });
      if (good) {
        ok += 1;
        sfx.good();
        e.sparkle(seat.x, seat.y + 0.4, seat.z, 14);
        hud.badge(`${ok}/${level.pots.length}`);
        if (ok >= level.pots.length) {
          loop.stop();
          win('ቡናው ፈልቷል!');
          return;
        }
        hud.say('ቀጣይ ጀበና', 'good', 1200);
        restart();
      } else if (wrong(over < 0 ? 'ገና አልፈላም' : 'ዘግይተዋል')) {
        restart();
      }
    }
    hud.badge(`0/${level.pots.length}`);
  }

  async function serveGame(part) {
    const people = scene.people;
    const orders = finalOrders(part);
    const seat = people.map((_, i) => i); // seat -> guest
    const served = new Set();
    views();
    // Each guest says what they want.
    for (let i = 0; i < orders.length; i += 1) {
      const o = orders[i];
      const b = hud.bubble(`${SUGAR[o.sugar]}${o.half ? ' · ግማሽ' : ''}${EXTRA[o.extra] ? ` · ${EXTRA[o.extra]}` : ''}`);
      const head = new T.Vector3();
      people[i].userData.head.getWorldPosition(head);
      b.at(e.toScreen(head.setY(head.y + 0.25)));
      people[i].userData.happy = 1;
      sfx.chime();
      await e.wait(part.showMs);
      b.remove();
    }
    // Guests swap seats.
    for (const [a, b] of part.swaps) {
      hud.say('🔄 ቦታ ተቀያየሩ', '', 1200);
      const ia = seat.indexOf(a);
      const ib = seat.indexOf(b);
      const posA = people[ia].position.clone();
      const posB = people[ib].position.clone();
      const rotA = people[ia].rotation.y;
      const rotB = people[ib].rotation.y;
      await e.tween(0.55, (k) => {
        people[ia].position.lerpVectors(posA, posB, k).setY(Math.sin(k * Math.PI) * 0.1);
        people[ib].position.lerpVectors(posB, posA, k).setY(Math.sin(k * Math.PI) * 0.1);
        people[ia].rotation.y = lerp(rotA, rotB, k);
        people[ib].rotation.y = lerp(rotB, rotA, k);
      }, ease.inOut);
      const tmp = people[ia];
      people[ia] = people[ib];
      people[ib] = tmp;
      [seat[ia], seat[ib]] = [seat[ib], seat[ia]];
      sfx.tap();
    }
    if (part.updates.length) {
      for (const u of part.updates) {
        const where = seat.indexOf(u.guest);
        const head = new T.Vector3();
        people[where].userData.head.getWorldPosition(head);
        const b = hud.bubble(`↻ ${SUGAR[u.sugar]}`);
        b.at(e.toScreen(head.setY(head.y + 0.25)));
        people[where].userData.happy = 1;
        sfx.chime();
        hud.say('ሐሳብ ቀይረዋል!', '', 1600);
        await e.wait(part.showMs);
        b.remove();
      }
    }
    // Pour for each guest in turn.
    const cups = scene.cups;
    const jebena = scene.jebena;
    const rest = { pos: jebena.position.clone(), rot: jebena.rotation.y };
    for (let n = 0; n < people.length; n += 1) {
      const guest = seat[n];
      const want = orders[guest];
      hud.badge(`${n + 1}/${people.length}`);
      const cup = cups[n % cups.length];
      cup.userData.setFill(0);
      let fill = 0;
      let pouring = null;
      // Look the guest in the face first, so the player knows whose cup this is...
      scene.viewGuest(people[n]);
      people[n].userData.happy = 1.2;
      sfx.chime();
      await e.wait(900);
      if (done) return;
      // ...then down to the tray, where the pouring actually happens.
      scene.viewTray();
      const cupPos = new T.Vector3();
      cup.getWorldPosition(cupPos);
      e.sparkle(cupPos.x, cupPos.y + 0.1, cupPos.z, 8, '#ffd468');
      // The jebena comes over this cup, spout first.
      // Offset so that once it tilts, the spout tip sits right over this cup.
      jebena.position.set(cupPos.x - 0.29, 0.3, cupPos.z);
      jebena.rotation.y = 0;
      const marker = hud.bubble(`☕ ${n + 1}`);
      marker.at(e.toScreen(cupPos.clone().setY(cupPos.y + 0.18)));
      const got = await new Promise((pourDone) => {
        const rows = [
          { key: 'sugar', options: SUGAR.map((lbl, v) => ({ label: lbl.replace(' ስኳር', ''), v })) },
          ...(part.orders.some((o) => o.extra !== 'none') ? [{ key: 'extra', options: [...new Set(part.orders.map((o) => o.extra))].map((v) => ({ label: EXTRA[v] || 'ባዶ', v })) }] : []),
        ];
        const value = hud.order(rows, {
          onDown: () => {
            pouring = sfx.loop('pour');
            e.tween(0.25, (k) => { jebena.rotation.z = -k * 1.0; jebena.position.y = 0.3 + k * 0.05; });
          },
          onUp: () => {
            pouring?.stop();
            pouring = null;
            e.tween(0.25, (k) => { jebena.rotation.z = -(1 - k) * 1.0; jebena.position.y = 0.3 + (1 - k) * 0.05; });
            pourDone({ ...value, fill });
          },
        });
        const spout = new T.Vector3();
        e.onFrame = (dt, t) => {
          idle(dt, t);
          marker.at(e.toScreen(cupPos.clone().setY(cupPos.y + 0.18)));
          if (pouring) {
            fill = Math.min(1.25, fill + dt * 0.45);
            cup.userData.setFill(fill);
            pouring.set(0.5 + fill * 0.5);
            // The stream leaves the spout where it really is, not the middle of the cup.
            jebena.localToWorld(spout.set(0.172, 0.235, 0));
            for (let i = 0; i < 2; i += 1) {
              e.soft.add({ x: spout.x + (Math.random() - 0.5) * 0.008, y: spout.y, z: spout.z + (Math.random() - 0.5) * 0.008, vy: -0.75, size: 0.011, a: 0.95, life: (spout.y - cupPos.y - 0.04) / 0.75, color: '#3a1d0c' });
            }
            if (fill > 0.1 && Math.random() < dt * 12) e.steam(cupPos.x, cupPos.y + 0.07, cupPos.z, 0.5, '#efe7da');
          }
        };
      });
      e.onFrame = idle;
      marker.remove();
      const wantFill = want.half ? 0.5 : 0.95;
      const okFill = Math.abs(got.fill - wantFill) <= part.band;
      const okSugar = got.sugar === want.sugar;
      const okExtra = (got.extra ?? 'none') === want.extra;
      if (okFill && okSugar && okExtra) {
        served.add(guest);
        sfx.good();
        haptic('medium');
        people[n].userData.happy = 2;
        scene.viewGuest(people[n]);
        e.sparkle(people[n].position.x, 1.1, people[n].position.z, 14, '#ffd468');
        hud.say('እናመሰግናለን! ☕', 'good', 1200);
      } else if (!wrong(!okFill ? (got.fill > wantFill ? 'በዝቷል' : 'አንሷል') : !okSugar ? 'ስኳሩ አልተስማማም' : 'ጨማሪው አልተስማማም')) {
        return;
      }
      await e.wait(900);
    }
    jebena.position.copy(rest.pos);
    jebena.rotation.set(0, rest.rot, 0);
    scene.viewGuests();
    hud.order(null, {});
    await win(['አቦል ደረሰ!', 'ቶና ደረሰ!', 'በረከት! 🙏'][part.round] || 'በረከት!');
  }

  (kinds[level.kind] || kinds.arrange)();
  return scene;
}
