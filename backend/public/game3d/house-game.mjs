// The 3D house game: ten kinds of level, each one a step in building one house.
import { GUIDES } from './guides.mjs';
import { T, ease, clamp } from './engine.mjs';
import { House, WALL_H } from './house.mjs';
import { ITEMS, ROOMS, STEPS, builtRooms, cellsOf, clueHolds, clueText, fits, footprint, poweredCells, samePlace, turnMask, WIRE_DIRS } from './levels.mjs';
import { itemPicture, label, makeItem, mat, paint } from './props.mjs';

const say = (n) => ITEMS[n].am;
const LOOKS = [
  { key: 'doll', icon: '🏠', name: 'ሙሉ ቤት' },
  { key: 'top', icon: '🗺️', name: 'ከላይ' },
  { key: 'in', icon: '🚶', name: 'ወደ ውስጥ' },
];

// A still house to look at behind the level menu.
export function previewHouse(engine, level) {
  const house = new House(engine, level.plan);
  engine.setSky(level.plan.sky);
  house.garden().base().allFloors().walls().roof().fill(builtRooms(level.house, STEPS));
  house.viewOutside({ spin: 0.1 });
  engine.rig.snap();
  engine.onFrame = (dt) => house.update(dt);
  return house;
}

export function playHouse(ctx) {
  const { engine: e, hud, level, sfx, haptic, finish } = ctx;
  const house = new House(e, level.plan);
  const roomIndex = level.room ? level.plan.rooms.findIndex((r) => r.x === level.room.x && r.z === level.room.z) : 0;
  let hearts = level.hearts;
  let hints = 0;
  let done = false;

  const beat = () => {
    hud.hearts(hearts, level.hearts);
  };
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
    hud.say(text || 'ጎበዝ!', 'good', 2200);
    hud.clear();
    const c = house.center(roomIndex);
    e.confetti(c.x, 1.6, c.z, 110);
    e.sparkle(c.x, 1.4, c.z, 40);
    await e.wait(900);
    finish({ ok: true, mistakes: level.hearts - hearts, hints });
  };

  e.setSky(level.plan.sky);
  house.garden().base();
  e.onFrame = (dt) => house.update(dt);
  beat();

  const views = (extra = []) => {
    let at = 'doll';
    const pick = (key) => {
      at = key;
      if (key === 'in') {
        house.viewInside(roomIndex);
        hud.say('መሬቱን ነክተው ይራመዱ · ጣት ጎትተው ይዙሩ', '', 2600);
      } else {
        if (e.rig.mode === 'walk') house.leaveInside();
        e.rig.mode = 'orbit';
        if (key === 'top') house.viewTop(level.room ? roomIndex : null);
        else if (level.room) house.viewRoom(roomIndex);
        else house.viewAll({});
      }
    };
    hud.views([...LOOKS.map((v) => ({ ...v, on: () => pick(v.key) })), ...extra], 'doll');
    return () => at;
  };
  // Walking: tap the floor to go there.
  const walkTap = (x, y, lookAt) => {
    if (e.rig.mode !== 'walk') return false;
    const p = e.onPlane(x, y, 0);
    if (p && house.roomAt(p.x, p.z) >= 0) house.walk(p.x, p.z);
    return true;
  };

  // Every step opens with its how-to pop-up.
  const intro = (card, kind = level.kind) => hud.card({ ...card, how: GUIDES[`house.${kind}`] });

  const kinds = {
    // 1. Watch the plan, then name each room from the shape alone.
    async plan() {
      house.allFloors().walls();
      house.viewAll({ spin: level.spin * 0.25 });
      e.rig.snap();
      hud.title('📐', 'መሠረት', `ደረጃ ${level.level}`);
      const names = level.plan.rooms.map((r, i) => {
        const l = label(`${ROOMS[r.id].icon} ${ROOMS[r.id].am}`, { size: 0.52 });
        l.position.copy(house.center(i)).setY(1.1);
        house.root.add(l);
        return l;
      });
      await intro({ icon: '📐', title: 'የቤቱ ንድፍ', text: `${level.plan.rooms.length} ክፍሎች። በደንብ ይዩ፣ ከዚያ እያንዳንዱን ክፍል ይለዩ።`, button: '👀 አሳየኝ' });
      const total = level.viewMs;
      await e.tween(total / 1000, (_, k) => hud.time(1 - k), ease.linear);
      hud.time(null);
      names.forEach((l) => house.root.remove(l));
      await askRooms();
    },
    // 2. The walls light up in order; repeat the order.
    async walls() {
      house.allFloors().walls();
      house.viewAll({});
      e.rig.snap();
      hud.title('🧱', 'ግድግዳ ገንቡ');
      await intro({ icon: '🧱', title: 'ግድግዳ ገንቡ', text: 'ግድግዳዎቹ በቅደም ተከተል ይበራሉ። እርስዎም በዚያው ቅደም ተከተል ይንኩ።', button: '▶ ጀምር' });
      await memoryGame({
        rounds: level.rounds,
        reverse: level.reverse,
        beatMs: level.beatMs,
        count: level.pads,
        glow: (i, on) => {
          const w = house.runs[i % house.runs.length];
          paint(w.body, on ? e.matGhost : null);
          if (on) e.sparkle(w.x, 1.3, w.z, 8, '#9fe9ff');
        },
        pick: (x, y) => {
          const hit = e.pick(x, y, house.runs.map((w) => w.body));
          return hit ? house.runs.findIndex((w) => w.body === hit.object) : -1;
        },
        step: (n) => {
          const w = house.runs[n % house.runs.length];
          e.dust(w.x, 0.1, w.z, 10, '#d9cdb8');
          sfx.brick();
        },
      });
    },
    // 3. Remember where the furniture stood, then put it back.
    async furnish() {
      house.allFloors().walls().fill(builtRooms(level.house, level.step));
      house.viewRoom(roomIndex, { pitch: 0.95 });
      e.rig.snap();
      hud.title(level.icon, level.title, `${level.items.length} ዕቃዎች`);
      await intro({ icon: level.icon, title: `${level.title} ያስውቡ`, text: `${level.items.length} ዕቃዎች የት እንደነበሩ ያስታውሱ${level.needRot ? '፣ አቅጣጫቸውንም ጨምሮ' : ''}።`, button: '👀 አሳየኝ' });
      const shown = level.items.map((p) => house.put(roomIndex, p));
      shown.forEach((o) => e.sparkle(o.position.x, 0.5, o.position.z, 6));
      if (level.spin) e.rig.spin = level.spin * 0.22;
      await e.tween(level.viewMs / 1000, (_, k) => hud.time(1 - k), ease.linear);
      hud.time(null);
      e.rig.spin = 0;
      house.empty(roomIndex);
      await placeGame(level.items, level.tray, level.needRot);
    },
    // 4. Place the kitchen (or bathroom) from written clues.
    async clues() {
      house.allFloors().walls().fill(builtRooms(level.house, level.step));
      house.viewRoom(roomIndex, { pitch: 1.0 });
      e.rig.snap();
      hud.title(level.icon, level.title, 'ፍንጭ');
      await intro({ icon: '🔎', title: `${level.title} በፍንጭ`, text: 'የተጻፉትን ፍንጮች አንብበው እያንዳንዱን ዕቃ በትክክለኛው ቦታ ያስቀምጡ።', button: '▶ ጀምር' });
      await clueGame();
    },
    // 5. Turn the wires until every room has power.
    async wires() {
      house.allFloors().walls();
      house.viewTop(null);
      e.rig.snap();
      hud.title('💡', 'መብራት አስገቡ');
      await intro({ icon: '💡', title: 'ሽቦውን አገናኙ', text: 'እያንዳንዱን ሽቦ ነክተው ያዙሩ። ከኃይል ምንጩ ጀምሮ ሁሉም ሳጥኖች እስኪበሩ ድረስ።', button: '▶ ጀምር' });
      await wireGame();
    },
    // 6. One room changed while you were away. Find what moved.
    async spot() {
      house.allFloors().walls().fill(builtRooms(level.house, level.step));
      level.before.forEach((p) => house.put(roomIndex, p));
      house.viewRoom(roomIndex, { pitch: 0.95 });
      e.rig.snap();
      hud.title('🔍', 'ምን ተቀየረ?', `${level.changed.length} ለውጦች`);
      await intro({ icon: '🔍', title: 'ክፍሉን ያጥኑ', text: `ክፍሉን በደንብ ይዩ። ከዚያ ${level.changed.length} ነገሮች ይቀየራሉ — የተቀየሩትን ያግኙ።`, button: '👀 አሳየኝ' });
      if (level.spin) e.rig.spin = level.spin * 0.22;
      await e.tween(level.viewMs / 1000, (_, k) => hud.time(1 - k), ease.linear);
      hud.time(null);
      e.rig.spin = 0;
      await spotGame();
    },
    // 7. Everything is on the lawn; carry each item to the room it belongs in.
    async sort() {
      house.allFloors().walls().roof();
      const rooms = {};
      level.items.forEach((p) => { (rooms[p.room] ||= []).push(p); });
      house.viewAll({});
      e.rig.snap();
      hud.title('🏡', 'ርክክብ', `${level.items.length} ዕቃዎች`);
      await intro({ icon: '🏡', title: 'የት ነበር?', text: 'ሁሉም ዕቃዎች በየክፍላቸው ይቀመጣሉ። በደንብ ይዩ፣ ከዚያ እያንዳንዱ የት እንደነበረ ይናገሩ።', button: '👀 አሳየኝ' });
      const shown = level.items.map((p) => house.put(p.room, p));
      await e.tween(level.viewMs / 1000, (_, k) => hud.time(1 - k), ease.linear);
      hud.time(null);
      shown.forEach((o) => house.root.remove(o));
      house.furniture.forEach((m) => m.clear());
      await sortGame();
    },
  };

  // ── Shared mini games ─────────────────────────────────────────────────────
  async function askRooms() {
    const order = level.plan.rooms.map((_, i) => i).sort(() => Math.random() - 0.5);
    const choices = [...new Set(level.plan.rooms.map((r) => r.id))];
    const marks = [];
    const at = views();
    for (let n = 0; n < order.length; n += 1) {
      const i = order[n];
      const c = house.center(i);
      const ring = new T.Mesh(new T.RingGeometry(0.3, 0.46, 24).rotateX(-Math.PI / 2), new T.MeshBasicMaterial({ color: '#ffd468', transparent: true, depthWrite: false }));
      ring.position.copy(c).setY(0.04);
      house.root.add(ring);
      e.sparkle(c.x, 0.6, c.z, 10);
      if (at() !== 'in') house.viewRoom(i, { pitch: 1.15 });
      house.focus.copy(c);
      hud.badge(`${n + 1}/${order.length}`);
      const picked = await new Promise((pickDone) => {
        hud.tray(choices.map((id) => ({ key: id, emoji: ROOMS[id].icon, name: ROOMS[id].am })), { onPick: pickDone });
      });
      house.root.remove(ring);
      if (picked === level.plan.rooms[i].id) {
        sfx.good();
        haptic('light');
        const l = label(`${ROOMS[picked].icon} ${ROOMS[picked].am}`, { size: 0.5, back: 'rgba(23,92,52,.85)' });
        l.position.copy(c).setY(1);
        house.root.add(l);
        marks.push(l);
        e.sparkle(c.x, 0.8, c.z, 14, '#6ff2a0');
      } else if (!wrong(`${ROOMS[level.plan.rooms[i].id].am} ነበር`)) return;
    }
    await win('ንድፉን አወቁት!');
  }

  async function memoryGame({ rounds, reverse, beatMs, count, glow, pick, step }) {
    const at = views();
    let padTap = null;
    hud.pads(null);
    e.onTap = (x, y) => {
      if (walkTap(x, y)) return;
      const i = pick(x, y);
      if (i >= 0) padTap?.(i);
    };
    for (let r = 0; r < rounds.length; r += 1) {
      const seq = rounds[r];
      hud.badge(`${r + 1}/${rounds.length}`);
      hud.say(reverse ? '🔄 በተገላቢጦሽ!' : `ዙር ${r + 1}`, '', 1400);
      await e.wait(650);
      for (const n of seq) {
        glow(n, true);
        step(n);
        haptic('light');
        await e.wait(beatMs * 0.62);
        glow(n, false);
        await e.wait(beatMs * 0.38);
      }
      const want = reverse ? seq.slice().reverse() : seq;
      for (let k = 0; k < want.length; k += 1) {
        hud.badge(`${k}/${want.length}`);
        const got = await new Promise((tapDone) => { padTap = tapDone; });
        padTap = null;
        glow(got, true);
        setTimeout(() => glow(got, false), 180);
        if (got !== want[k]) {
          if (!wrong('ቅደም ተከተሉ አይደለም')) return;
          k = -1;
          await e.wait(600);
          for (const n of want) {
            glow(n, true);
            await e.wait(beatMs * 0.5);
            glow(n, false);
            await e.wait(beatMs * 0.3);
          }
        } else {
          step(got);
          haptic('medium');
        }
      }
      hud.badge(`${r + 1}/${rounds.length} ✓`);
      await e.wait(400);
    }
    await win('ትክክል!');
  }

  // Drag items from the tray into the room. `goal` is where each belongs.
  async function placeGame(goal, tray, needRot) {
    const room = level.plan.rooms[roomIndex];
    const grid = house.grid(roomIndex);
    const left = new Map(goal.map((p) => [p.id, p]));
    const placed = new Map();
    const taken = new Set();
    let held = null;
    let heldId = null;
    const at = views();

    const trayItems = () => tray.filter((id) => !placed.has(id)).map((id) => ({ key: id, img: itemPicture(e, id), name: say(id) }));
    const refresh = () => {
      hud.tray(trayItems(), { onPick: take, onDrag: (id, x, y) => { take(id); moveTo(x, y); } });
      hud.badge(`${placed.size}/${goal.length}`);
    };
    // Where the ghost would sit for the cell under the finger.
    const cellAt = (x, y) => {
      const p = e.onPlane(x, y, 0.02);
      if (!p) return null;
      const [w, d] = footprint(heldId, held.userData.rot);
      const cx = Math.round(p.x - house.ox - room.x - w / 2);
      const cz = Math.round(p.z - house.oz - room.z - d / 2);
      return { id: heldId, x: clamp(cx, 0, room.w - w), z: clamp(cz, 0, room.d - d), rot: held.userData.rot };
    };
    const moveTo = (x, y) => {
      const cell = cellAt(x, y);
      if (!cell) return;
      held.userData.cell = cell;
      const s = house.spot(roomIndex, cell);
      held.position.set(s.x, 0.02, s.z);
      held.rotation.y = s.turn;
      paint(held, fits(cell, room.w, room.d, taken) ? e.matGhost : e.matBad);
    };
    function take(id) {
      if (placed.has(id) || done) return;
      if (held) house.root.remove(held);
      heldId = id;
      held = makeItem(e, id);
      held.userData.rot = 0;
      paint(held, e.matGhost);
      const c = house.center(roomIndex);
      held.position.copy(c).setY(0.02);
      held.userData.cell = { id, x: Math.floor(room.w / 2), z: Math.floor(room.d / 2), rot: 0 };
      moveToCell();
      house.root.add(held);
      hud.trayPick(id);
      sfx.tap();
      buttons();
    }
    const moveToCell = () => {
      const s = house.spot(roomIndex, held.userData.cell);
      held.position.set(s.x, 0.02, s.z);
      held.rotation.y = s.turn;
      paint(held, fits(held.userData.cell, room.w, room.d, taken) ? e.matGhost : e.matBad);
    };
    const turn = () => {
      if (!held) return;
      held.userData.rot = (held.userData.rot + 1) % 4;
      held.userData.cell.rot = held.userData.rot;
      const [w, d] = footprint(heldId, held.userData.rot);
      held.userData.cell.x = clamp(held.userData.cell.x, 0, room.w - w);
      held.userData.cell.z = clamp(held.userData.cell.z, 0, room.d - d);
      moveToCell();
      sfx.tap();
      haptic('light');
    };
    const drop = () => {
      if (!held) return;
      const cell = held.userData.cell;
      if (!fits(cell, room.w, room.d, taken)) {
        hud.say('እዚህ አይገባም', 'bad', 1100);
        sfx.bad();
        return;
      }
      const want = left.get(heldId);
      if (!samePlace(cell, want, needRot)) {
        if (!wrong('እዚህ አልነበረም')) return;
        return;
      }
      house.root.remove(held);
      const real = house.put(roomIndex, want);
      cellsOf(want).forEach((c) => taken.add(c));
      placed.set(heldId, true);
      sfx.place();
      haptic('medium');
      e.dust(real.position.x, 0.06, real.position.z, 10);
      paint(real, e.matGood);
      setTimeout(() => paint(real, null), 420);
      held = null;
      heldId = null;
      refresh();
      buttons();
      if (placed.size >= goal.length) {
        house.root.remove(grid);
        win(`${level.title} አማረ!`);
      }
    };
    const hint = () => {
      const id = goal.find((p) => !placed.has(p.id))?.id;
      if (!id) return;
      hints += 1;
      take(id);
      const want = left.get(id);
      held.userData.cell = { ...want };
      held.userData.rot = want.rot;
      moveToCell();
      hud.say(`💡 ${say(id)} እዚህ ነበር`, '', 2000);
    };
    function buttons() {
      hud.actions([
        { label: '💡 ፍንጭ', on: hint },
        { label: '🔄 አዙር', on: turn, off: !held },
        { label: '✓ አስቀምጥ', main: true, on: drop, off: !held },
      ]);
    }
    e.onTap = (x, y) => {
      if (walkTap(x, y)) return;
      if (held) {
        moveTo(x, y);
        return;
      }
      const hit = e.pick(x, y, [grid]);
      if (hit && tray.length) take(trayItems()[0]?.key);
    };
    e.onHold = (x, y) => {
      if (!held || e.rig.mode === 'walk') return null;
      const hit = e.pick(x, y, [held, grid]);
      if (!hit) return null;
      return { move: (mx, my) => moveTo(mx, my) };
    };
    refresh();
    buttons();
  }

  async function clueGame() {
    const room = level.plan.rooms[roomIndex];
    const at = views();
    const marks = level.pads.map((p, i) => {
      const g = new T.Group();
      const s = house.spot(roomIndex, { ...p, id: level.ids[0] });
      const ring = new T.Mesh(new T.RingGeometry(0.26, 0.4, 20).rotateX(-Math.PI / 2), new T.MeshBasicMaterial({ color: '#ffd468', transparent: true, opacity: 0.85, depthWrite: false }));
      const l = label(String(i + 1), { size: 0.34 });
      l.position.y = 0.55;
      g.add(ring, l);
      g.position.set(s.x, 0.03, s.z);
      house.root.add(g);
      return { group: g, ring, pad: p, object: null, id: null };
    });
    const update = hud.clues(level.clues.map((c) => clueText(c, say)));
    let picked = null;
    const where = () => {
      const atNow = {};
      for (const m of marks) if (m.id) atNow[m.id] = m.pad;
      return atNow;
    };
    const review = () => {
      const atNow = where();
      update(level.clues.map((c) => {
        const ready = atNow[c.a] && (c.b === undefined || atNow[c.b]);
        return ready ? clueHolds(c, atNow, level.ctx) : null;
      }));
      hud.badge(`${marks.filter((m) => m.id).length}/${level.ids.length}`);
    };
    const put = (mark, id) => {
      if (mark.object) house.root.remove(mark.object);
      mark.id = id;
      mark.ring.visible = !id;
      mark.group.children[1].visible = !id;
      if (!id) {
        mark.object = null;
        return;
      }
      const o = makeItem(e, id);
      const s = house.spot(roomIndex, { ...mark.pad, id });
      o.position.set(s.x, 0.005, s.z);
      o.rotation.y = s.turn;
      house.root.add(o);
      mark.object = o;
      e.dust(s.x, 0.05, s.z, 8);
    };
    const refresh = () => {
      const used = new Set(marks.map((m) => m.id).filter(Boolean));
      hud.tray(level.ids.map((id) => ({ key: id, img: itemPicture(e, id), name: say(id) })).filter((x) => !used.has(x.key)), { onPick: (id) => { picked = id; hud.trayPick(id); sfx.tap(); } });
      review();
      hud.actions([
        { label: '💡 ፍንጭ', on: () => {
          const m = marks.find((x) => !x.id || x.id !== level.ids.find((id) => level.answer[id] === marks.indexOf(x)));
          if (!m) return;
          hints += 1;
          const want = level.ids.find((id) => level.answer[id] === marks.indexOf(m));
          for (const other of marks) if (other.id === want) put(other, null);
          put(m, want);
          hud.say(`💡 ${say(want)}`, '', 1800);
          refresh();
        } },
        { label: '✓ ጨርሻለሁ', main: true, on: check, off: marks.some((m) => !m.id) },
      ]);
    };
    function check() {
      const atNow = where();
      const bad = level.clues.filter((c) => !clueHolds(c, atNow, level.ctx));
      if (!bad.length) {
        marks.forEach((m) => house.root.remove(m.group));
        win('ሁሉም ፍንጭ ተሟልቷል!');
        return;
      }
      wrong(`${bad.length} ፍንጭ አልተሟላም`);
      review();
    }
    e.onTap = (x, y) => {
      if (walkTap(x, y)) return;
      const hit = e.pick(x, y, marks.flatMap((m) => [m.group, m.object].filter(Boolean)));
      if (!hit) return;
      const m = marks.find((k) => k.group === hit.object || k.object === hit.object);
      if (!m) return;
      if (picked) {
        for (const other of marks) if (other.id === picked) put(other, null);
        put(m, picked);
        picked = null;
        sfx.place();
        haptic('light');
      } else if (m.id) {
        put(m, null);
        sfx.tap();
      }
      refresh();
    };
    refresh();
  }

  async function wireGame() {
    const { w, h, source, masks, solved, par } = level.wires;
    const grid = masks.slice();
    const cellSize = Math.min(level.plan.w / w, level.plan.d / h) * 0.9;
    const x0 = -(w * cellSize) / 2 + cellSize / 2;
    const z0 = -(h * cellSize) / 2 + cellSize / 2;
    const live = mat('#ffd468', 0.3, { emissive: '#ffae18', emissiveIntensity: 1.3 });
    const dead = mat('#5c6672', 0.5);
    const tiles = [];
    for (let i = 0; i < w * h; i += 1) {
      const g = new T.Group();
      g.position.set(x0 + (i % w) * cellSize, 1.1, z0 + Math.floor(i / w) * cellSize);
      const plate = new T.Mesh(new T.BoxGeometry(cellSize * 0.92, 0.07, cellSize * 0.92), mat('#2a2f36', 0.8));
      g.add(plate);
      const arms = new T.Group();
      g.add(arms);
      house.root.add(g);
      tiles.push({ group: g, arms, plate, turns: 0 });
      if (i === source) {
        const bulb = new T.Mesh(new T.SphereGeometry(cellSize * 0.2, 14, 10), mat('#fff0c0', 0.2, { emissive: '#ffbe2e', emissiveIntensity: 2 }));
        bulb.position.y = 0.16;
        g.add(bulb);
      }
    }
    const draw = () => {
      const on = poweredCells({ w, h, source, masks: grid });
      tiles.forEach((t, i) => {
        t.arms.clear();
        const m = grid[i];
        const material = on.has(i) ? live : dead;
        const hub = new T.Mesh(new T.CylinderGeometry(cellSize * 0.13, cellSize * 0.13, 0.1, 12), material);
        hub.position.y = 0.09;
        t.arms.add(hub);
        for (const [bit, dx, dz] of WIRE_DIRS) {
          if (!(m & bit)) continue;
          const arm = new T.Mesh(new T.BoxGeometry(dx ? cellSize * 0.5 : 0.09, 0.09, dz ? cellSize * 0.5 : 0.09), material);
          arm.position.set((dx * cellSize) / 4, 0.09, (dz * cellSize) / 4);
          t.arms.add(arm);
        }
        t.arms.traverse((o) => { o.castShadow = true; });
      });
      hud.badge(`${on.size}/${w * h}`);
      return on;
    };
    const check = () => {
      if (draw().size === w * h) {
        tiles.forEach((t, i) => e.sparkle(t.group.position.x, 1.4, t.group.position.z, 4));
        house.lights(true);
        win('ቤቱ በራ! 💡');
        return true;
      }
      return false;
    };
    let taps = 0;
    e.onTap = (x, y) => {
      if (done) return;
      const hit = e.pick(x, y, tiles.map((t) => t.group));
      if (!hit) return;
      const i = tiles.findIndex((t) => t.group === hit.object);
      grid[i] = turnMask(grid[i], 1);
      taps += 1;
      const t = tiles[i];
      t.turns += 1;
      e.tween(0.18, (k) => { t.arms.rotation.y = (-(t.turns - 1 + k) * Math.PI) / 2; });
      sfx.click();
      haptic('light');
      check();
      hud.title('💡', 'መብራት አስገቡ', `${taps} ጥቅልል · ዝቅተኛው ${par}`);
    };
    hud.actions([{ label: '💡 ፍንጭ', on: () => {
      const i = grid.findIndex((m, k) => m !== solved[k]);
      if (i < 0) return;
      hints += 1;
      grid[i] = solved[i];
      const t = tiles[i];
      t.arms.rotation.y = 0;
      e.sparkle(t.group.position.x, 1.4, t.group.position.z, 10);
      check();
    } }]);
    views();
    draw();
    hud.title('💡', 'መብራት አስገቡ', `0 ጥቅልል · ዝቅተኛው ${par}`);
  }

  async function spotGame() {
    const after = level.after;
    const objects = [];
    house.empty(roomIndex);
    after.forEach((p) => objects.push(house.put(roomIndex, p)));
    const found = new Set();
    hud.badge(`0/${level.changed.length}`);
    hud.say('የተቀየሩትን ይንኩ', '', 2000);
    views();
    hud.actions([{ label: '💡 ፍንጭ', on: () => {
      const i = level.changed.find((k) => !found.has(k));
      if (i === undefined) return;
      hints += 1;
      const o = objects[i];
      e.sparkle(o.position.x, 0.9, o.position.z, 18);
      hud.say(`💡 ${say(after[i].id)}`, '', 2000);
    } }]);
    e.onTap = (x, y) => {
      if (walkTap(x, y) || done) return;
      const hit = e.pick(x, y, objects);
      if (!hit) return;
      const i = objects.indexOf(hit.object);
      if (found.has(i)) return;
      if (level.changed.includes(i)) {
        found.add(i);
        sfx.good();
        haptic('medium');
        paint(hit.object, e.matGood);
        e.sparkle(hit.object.position.x, 0.8, hit.object.position.z, 18, '#6ff2a0');
        const l = label('✓', { size: 0.4, back: 'rgba(23,92,52,.9)' });
        l.position.copy(hit.object.position).setY(1);
        house.root.add(l);
        hud.badge(`${found.size}/${level.changed.length}`);
        if (found.size >= level.changed.length) win('ሁሉንም አገኙ!');
      } else wrong('ይህ አልተቀየረም');
    };
  }

  async function sortGame() {
    const queue = level.items.slice().sort(() => Math.random() - 0.5);
    house.viewAll({});
    const choices = level.plan.rooms.map((r, i) => ({ key: String(i), emoji: ROOMS[r.id].icon, name: ROOMS[r.id].am }));
    views();
    for (let n = 0; n < queue.length; n += 1) {
      const p = queue[n];
      hud.badge(`${n + 1}/${queue.length}`);
      // The item floats over the middle of the house until it is sent to a room.
      const o = makeItem(e, p.id);
      o.position.set(0, 2.4, 0);
      house.root.add(o);
      const l = label(say(p.id), { size: 0.46 });
      l.position.set(0, 3.2, 0);
      house.root.add(l);
      const float = (dt, t) => {
        o.rotation.y += dt * 0.8;
        o.position.y = 2.4 + Math.sin(t * 2) * 0.08;
      };
      const prev = e.onFrame;
      e.onFrame = (dt, t) => { prev(dt, t); float(dt, t); };
      const pickedRoom = await new Promise((pickDone) => hud.tray(choices, { onPick: pickDone }));
      e.onFrame = prev;
      house.root.remove(l);
      if (Number(pickedRoom) === p.room) {
        sfx.good();
        haptic('light');
        const s = house.spot(p.room, p);
        await e.tween(0.42, (k) => {
          o.position.set(s.x * k, 2.4 * (1 - k) + 0.1, s.z * k);
          o.rotation.y = (1 - k) * 3 + p.rot * (Math.PI / 2) * k;
        }, ease.inOut);
        o.position.set(s.x, 0.005, s.z);
        o.rotation.y = s.turn;
        e.dust(s.x, 0.06, s.z, 10);
      } else {
        house.root.remove(o);
        if (!wrong(`${ROOMS[level.plan.rooms[p.room].id].am} ነበር`)) return;
      }
    }
    house.viewOutside({ spin: 0.2 });
    await win('ቤቱ ተጠናቋል! 🏡');
  }

  (kinds[level.kind] || kinds.furnish)();
  return house;
}
