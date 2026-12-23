// The 3D house game: ten kinds of level, each one a step in building one house.
import { GUIDES } from './guides.mjs';
import { T, ease, clamp } from './engine.mjs';
import { House, WALL_H } from './house.mjs';
import { ITEMS, ROOMS, STEPS, builtRooms, poweredCells, turnMask, WIRE_DIRS } from './levels.mjs';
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

  // Build piece by piece: tap a ghost, or press the button for the next one.
  function buildEach(pieces, button, doneText) {
    const left = new Set(pieces);
    let busy = false;
    const badge = () => hud.badge(`${pieces.length - left.size}/${pieces.length}`);
    const build = async (piece) => {
      if (busy || done || !left.has(piece)) return;
      busy = true;
      left.delete(piece);
      haptic('medium');
      await piece.build();
      badge();
      busy = false;
      if (!left.size) win(doneText);
    };
    views();
    badge();
    hud.actions([{ label: button, main: true, on: () => build(left.values().next().value) }]);
    e.onTap = (x, y) => {
      if (walkTap(x, y)) return;
      const hit = e.pick(x, y, [...left].map((p) => p.mesh).filter(Boolean));
      if (hit) build([...left].find((p) => p.mesh === hit.object));
    };
  }

  const cement = mat('#b4aea4', 0.95);

  const kinds = {
    // 1. Lay the floor of every room.
    async floors() {
      house.allFloors();
      house.viewAll({});
      e.rig.snap();
      hud.title('📐', 'መሠረት', `ደረጃ ${level.level}`);
      house.floors.forEach((f) => paint(f, e.matGhost));
      await intro({ icon: '📐', title: 'መሠረት ይጣሉ', text: 'እያንዳንዱን ክፍል ይንኩ፣ ወለሉ ይነጠፋል።', button: '▶ ጀምር' });
      buildEach(house.floors.map((f, i) => ({
        mesh: f,
        build: async () => {
          const c = house.center(i);
          paint(f, null);
          await e.tween(0.35, (k) => { f.position.y = -0.02 + (1 - k) * 1.2; }, ease.inOut);
          e.dust(c.x, 0.1, c.z, 16, '#d9cdb8');
          sfx.brick();
        },
      })), '⛏️ ወለል አንጥፍ', 'መሠረቱ ተጣለ!');
    },
    // 2. Raise the walls one by one.
    async walls() {
      house.allFloors().walls();
      house.viewAll({});
      e.rig.snap();
      hud.title('🧱', 'ግድግዳ ገንቡ');
      house.manual = true; // the doll-house cut would fight the rising walls
      house.runs.forEach((w) => { w.group.scale.y = 0.08; paint(w.body, e.matGhost); });
      await intro({ icon: '🧱', title: 'ግድግዳ ገንቡ', text: 'ሰማያዊውን መስመር ይንኩ ወይም «ግድግዳ ገንባ» ይጫኑ።', button: '▶ ጀምር' });
      buildEach(house.runs.map((w) => ({
        mesh: w.body,
        build: async () => {
          paint(w.body, null);
          sfx.brick();
          await e.tween(0.4, (k) => { w.group.scale.y = 0.08 + 0.92 * k; }, ease.inOut);
          e.dust(w.x, 0.1, w.z, 12, '#d9cdb8');
        },
      })), '🧱 ግድግዳ ገንባ', 'ግድግዳዎቹ ቆሙ!');
    },
    // 3. Put each piece of furniture where its outline is.
    async furnish() {
      house.allFloors().walls().fill(builtRooms(level.house, level.step));
      house.viewRoom(roomIndex, { pitch: 0.95 });
      e.rig.snap();
      hud.title(level.icon, level.title, `${level.items.length} ዕቃዎች`);
      await intro({ icon: level.icon, title: `${level.title} ያስውቡ`, text: 'ከታች ዕቃ ይምረጡ፣ ከዚያ ያበራውን ቦታ ይንኩ።', button: '▶ ጀምር' });
      placeGame(level.items, level.tray);
    },
    // 4. Turn the wires until every room has power.
    async wires() {
      house.allFloors().walls();
      house.viewTop(null);
      e.rig.snap();
      hud.title('💡', 'መብራት አስገቡ');
      await intro({ icon: '💡', title: 'ሽቦውን አገናኙ', text: 'እያንዳንዱን ሽቦ ነክተው ያዙሩ። ከኃይል ምንጩ ጀምሮ ሁሉም ሳጥኖች እስኪበሩ ድረስ።', button: '▶ ጀምር' });
      await wireGame();
    },
    // 5. Paint the bare cement walls.
    async paint() {
      house.allFloors().walls().fill(builtRooms(level.house, level.step));
      house.viewAll({});
      e.rig.snap();
      hud.title('🎨', 'ቀለም ቅቡ');
      house.runs.forEach((w) => paint(w.body, cement));
      await intro({ icon: '🎨', title: 'ግድግዳውን ቀለም ቅቡ', text: 'ግራጫውን ግድግዳ ይንኩ ወይም «ቀለም ቅባ» ይጫኑ።', button: '▶ ጀምር' });
      buildEach(house.runs.map((w) => ({
        mesh: w.body,
        build: async () => {
          paint(w.body, null);
          e.sparkle(w.x, 1.3, w.z, 14, '#ffd468');
          sfx.place();
          await e.wait(160);
        },
      })), '🖌️ ቀለም ቅባ', 'ቤቱ አሸበረቀ!');
    },
    // 6. Lay the roof sheet by sheet.
    async roof() {
      house.allFloors().walls().fill(builtRooms(level.house, STEPS - 1)).roof();
      house.viewOutside({});
      e.rig.snap();
      hud.title('🏡', 'ጣሪያ ምቱ');
      const sheets = house.roofGroup.children.slice();
      sheets.forEach((m) => { m.visible = false; });
      await intro({ icon: '🏡', title: 'ጣሪያውን ይምቱ', text: '«ቆርቆሮ ምታ» እየተጫኑ ጣሪያውን ያጠናቅቁ።', button: '▶ ጀምር' });
      buildEach(sheets.map((m) => ({
        build: async () => {
          const y = m.position.y;
          m.visible = true;
          await e.tween(0.3, (k) => { m.position.y = y + (1 - k) * 1.5; }, ease.inOut);
          sfx.hammer();
        },
      })), '🔨 ቆርቆሮ ምታ', 'ቤቱ ተጠናቋል! 🏡');
    },
  };

  // ── Shared mini games ─────────────────────────────────────────────────────
  // Every piece shows its outline from the start: nothing has to be remembered.
  function placeGame(goal, tray) {
    const ghosts = new Map(goal.map((p) => {
      const o = makeItem(e, p.id);
      const s = house.spot(roomIndex, p);
      o.position.set(s.x, 0.005, s.z);
      o.rotation.y = s.turn;
      paint(o, e.matGhost);
      house.root.add(o);
      return [p.id, o];
    }));
    let heldId = null;
    const take = (id) => {
      if (done || !ghosts.has(id)) return;
      if (heldId && ghosts.has(heldId)) paint(ghosts.get(heldId), e.matGhost);
      heldId = id;
      const o = ghosts.get(id);
      paint(o, e.matGood);
      e.sparkle(o.position.x, 0.6, o.position.z, 8);
      hud.trayPick(id);
      sfx.tap();
      buttons();
    };
    const drop = () => {
      if (!ghosts.has(heldId) || done) return;
      house.root.remove(ghosts.get(heldId));
      const real = house.put(roomIndex, goal.find((p) => p.id === heldId));
      ghosts.delete(heldId);
      heldId = null;
      sfx.place();
      haptic('medium');
      e.dust(real.position.x, 0.06, real.position.z, 10);
      hud.say('✅ ጥሩ!', 'good', 900);
      refresh();
      if (!ghosts.size) win(`${level.title} አማረ!`);
    };
    const refresh = () => {
      hud.tray(tray.filter((id) => ghosts.has(id)).map((id) => ({ key: id, img: itemPicture(e, id), name: say(id) })), { onPick: take });
      hud.badge(`${goal.length - ghosts.size}/${goal.length}`);
      buttons();
    };
    function buttons() {
      hud.actions([{ label: '✓ አስቀምጥ', main: true, on: drop, off: !heldId }]);
    }
    e.onTap = (x, y) => {
      if (walkTap(x, y)) return;
      const hit = e.pick(x, y, [...ghosts.values()]);
      if (!hit) return;
      const id = [...ghosts].find(([, o]) => o === hit.object)[0];
      if (id === heldId) drop();
      else take(id);
    };
    views();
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

  (kinds[level.kind] || kinds.furnish)();
  return house;
}
