// Level generator for both 3D games. Pure logic (no three.js, no DOM), so it runs in Node tests too.
// 1000 levels per game = 100 houses (or 100 coffee ceremonies) x 10 steps. Everything is seeded by
// the level number, so a level is identical for every player and every retry.

export const MAX_LEVEL = 1000;
export const STEPS = 10;

export function makeRng(seed) {
  let a = seed >>> 0;
  const next = () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const rng = {
    next,
    int: (lo, hi) => lo + Math.floor(next() * (hi - lo + 1)),
    pick: (list) => list[Math.floor(next() * list.length)],
    chance: (p) => next() < p,
    shuffle: (list) => {
      const out = list.slice();
      for (let i = out.length - 1; i > 0; i -= 1) {
        const j = Math.floor(next() * (i + 1));
        [out[i], out[j]] = [out[j], out[i]];
      }
      return out;
    },
  };
  return rng;
}

export const clampLevel = (n) => Math.max(1, Math.min(MAX_LEVEL, Math.floor(Number(n) || 1)));
// 0 at level 1, 1 at level 1000; climbs faster early so the first houses don't feel flat.
export const difficulty = (level) => Math.pow((clampLevel(level) - 1) / (MAX_LEVEL - 1), 0.6);
const ramp = (d, from, to) => Math.round(from + (to - from) * d);

// ── Items ───────────────────────────────────────────────────────────────────
// w x d is the footprint in 1 m floor cells at rotation 0, when the item faces +z.
// `spin: false` items look the same from every side, so their rotation is never judged.
// parts: [model, x, y, z, turn(quarter), scale]
export const ITEMS = {
  sofa: { am: 'ሶፋ', w: 2, d: 1, wall: true, parts: [['loungeSofa']] },
  armchair: { am: 'ባለ ክንድ ወንበር', w: 1, d: 1, parts: [['loungeChair']] },
  coffeeTable: { am: 'የቡና ጠረጴዛ', w: 2, d: 1, spin: false, parts: [['tableCoffee'], ['books', 0.3, 0.46, 0]] },
  tv: { am: 'ቴሌቪዥን', w: 2, d: 1, wall: true, parts: [['cabinetTelevision'], ['televisionModern', 0, 0.62, 0, 0, 0.9]] },
  bookcase: { am: 'የመጽሐፍ መደርደሪያ', w: 2, d: 1, wall: true, parts: [['bookcaseClosedWide']] },
  shelf: { am: 'ክፍት መደርደሪያ', w: 1, d: 1, wall: true, parts: [['bookcaseOpen'], ['books', 0, 0.9, 0]] },
  lowShelf: { am: 'አጭር መደርደሪያ', w: 1, d: 1, wall: true, parts: [['bookcaseOpenLow'], ['plantSmall1', 0.1, 0.8, 0]] },
  lamp: { am: 'መብራት', w: 1, d: 1, spin: false, parts: [['lampRoundFloor']] },
  squareLamp: { am: 'አራት ማዕዘን መብራት', w: 1, d: 1, spin: false, parts: [['lampSquareFloor']] },
  plant: { am: 'አበባ', w: 1, d: 1, spin: false, parts: [['pottedPlant']] },
  speaker: { am: 'ድምፅ ማጉያ', w: 1, d: 1, wall: true, parts: [['speaker']] },
  radio: { am: 'ሬዲዮ', w: 1, d: 1, wall: true, parts: [['sideTableDrawers', 0, 0, 0, 0, 0.85], ['radio', 0, 0.65, 0]] },
  ottoman: { am: 'መደገፊያ', w: 1, d: 1, spin: false, parts: [['loungeSofaOttoman']] },
  oldTv: { am: 'የድሮ ቴሌቪዥን', w: 1, d: 1, wall: true, parts: [['cabinetBedDrawer', 0, 0, 0, 0, 1.4], ['televisionVintage', 0, 0.74, 0]] },

  fridge: { am: 'ፍሪጅ', w: 1, d: 1, wall: true, parts: [['kitchenFridge']] },
  stove: { am: 'ምድጃ', w: 1, d: 1, wall: true, parts: [['kitchenStove']] },
  sink: { am: 'ዕቃ ማጠቢያ', w: 1, d: 1, wall: true, parts: [['kitchenSink']] },
  drawers: { am: 'መሳቢያ', w: 1, d: 1, wall: true, parts: [['kitchenCabinetDrawer']] },
  microwave: { am: 'ማይክሮዌቭ', w: 1, d: 1, wall: true, parts: [['kitchenCabinet'], ['kitchenMicrowave', 0, 0.9, 0]] },
  coffeeMachine: { am: 'የቡና ማሽን', w: 1, d: 1, wall: true, parts: [['kitchenCabinet'], ['kitchenCoffeeMachine', 0, 0.9, 0]] },
  blender: { am: 'ጁስ መፍጫ', w: 1, d: 1, wall: true, parts: [['kitchenCabinet'], ['kitchenBlender', 0, 0.9, 0]] },
  trash: { am: 'ቆሻሻ መጣያ', w: 1, d: 1, spin: false, parts: [['trashcan']] },
  stool: { am: 'ረጅም በርጩማ', w: 1, d: 1, spin: false, parts: [['stoolBar']] },

  bed: { am: 'ትልቅ አልጋ', w: 2, d: 2, wall: true, parts: [['bedDouble']] },
  singleBed: { am: 'ትንሽ አልጋ', w: 1, d: 2, wall: true, parts: [['bedSingle']] },
  nightstand: { am: 'ኮመዲኖ', w: 1, d: 1, wall: true, parts: [['cabinetBedDrawerTable'], ['plantSmall2', 0, 0.53, 0]] },
  wardrobe: { am: 'ቁም ሳጥን', w: 1, d: 1, wall: true, parts: [['bookcaseClosedDoors', 0, 0, 0, 0, 1.1]] },
  desk: { am: 'የጽሕፈት ጠረጴዛ', w: 2, d: 1, wall: true, parts: [['desk'], ['laptop', 0, 0.77, 0]] },
  deskChair: { am: 'የቢሮ ወንበር', w: 1, d: 1, parts: [['chairDesk']] },
  coatRack: { am: 'ልብስ መስቀያ', w: 1, d: 1, spin: false, parts: [['coatRackStanding']] },
  bear: { am: 'አሻንጉሊት', w: 1, d: 1, parts: [['bear']] },

  toilet: { am: 'መጸዳጃ', w: 1, d: 1, wall: true, parts: [['toilet']] },
  tub: { am: 'ገንዳ', w: 2, d: 1, wall: true, parts: [['bathtub']] },
  shower: { am: 'ሻወር', w: 1, d: 1, wall: true, parts: [['shower']] },
  basin: { am: 'እጅ መታጠቢያ', w: 1, d: 1, wall: true, parts: [['bathroomSink']] },
  washer: { am: 'ልብስ ማጠቢያ', w: 1, d: 1, wall: true, parts: [['washer']] },
  dryer: { am: 'ልብስ ማድረቂያ', w: 1, d: 1, wall: true, parts: [['dryer']] },
  bathCabinet: { am: 'የመታጠቢያ ቁም ሳጥን', w: 1, d: 1, wall: true, parts: [['bathroomCabinet', 0, 0, 0, 0, 1.3]] },

  diningTable: { am: 'የምግብ ጠረጴዛ', w: 2, d: 1, spin: false, parts: [['tableCloth']] },
  chair: { am: 'ወንበር', w: 1, d: 1, parts: [['chair']] },
  cushionChair: { am: 'ትራስ ያለው ወንበር', w: 1, d: 1, parts: [['chairCushion']] },

  // Coffee ceremony (built in props.mjs, one mat cell each)
  rekebot: { am: 'ረከቦት', w: 2, d: 1, spin: false, prop: true },
  jebena: { am: 'ጀበና', w: 1, d: 1, prop: true },
  brazier: { am: 'ከሰል ምድጃ', w: 1, d: 1, spin: false, prop: true },
  incense: { am: 'እጣን ማጨሻ', w: 1, d: 1, spin: false, prop: true },
  popcorn: { am: 'ፈንዲሻ', w: 1, d: 1, spin: false, prop: true },
  mortar: { am: 'ሙቀጫ', w: 1, d: 1, spin: false, prop: true },
  sugar: { am: 'ስኳር', w: 1, d: 1, spin: false, prop: true },
  mesob: { am: 'መሶብ', w: 1, d: 1, spin: false, prop: true },
  dabo: { am: 'ድፎ ዳቦ', w: 1, d: 1, spin: false, prop: true },
  berchuma: { am: 'በርጩማ', w: 1, d: 1, spin: false, prop: true },
  pan: { am: 'የቡና ምጣድ', w: 1, d: 1, prop: true },
  water: { am: 'የውሃ እንስራ', w: 1, d: 1, spin: false, prop: true },
  tenaAdam: { am: 'ጤና አዳም', w: 1, d: 1, spin: false, prop: true },
};

export const ROOMS = {
  salon: { am: 'ሳሎን', icon: '🛋️', color: '#d9a066', items: ['sofa', 'tv', 'coffeeTable', 'armchair', 'lamp', 'plant', 'bookcase', 'speaker', 'radio', 'ottoman', 'lowShelf', 'oldTv'] },
  kitchen: { am: 'ኩሽና', icon: '🍳', color: '#7fb7be', items: ['fridge', 'stove', 'sink', 'drawers', 'microwave', 'coffeeMachine', 'blender', 'trash', 'stool'] },
  bedroom: { am: 'መኝታ ቤት', icon: '🛏️', color: '#b48ead', items: ['bed', 'nightstand', 'wardrobe', 'desk', 'deskChair', 'squareLamp', 'coatRack', 'bear', 'plant', 'shelf'] },
  bath: { am: 'መታጠቢያ ቤት', icon: '🛁', color: '#88b8e0', items: ['toilet', 'shower', 'basin', 'washer', 'dryer', 'bathCabinet', 'trash', 'plant'] },
  dining: { am: 'የምግብ ክፍል', icon: '🍽️', color: '#c98a7d', items: ['diningTable', 'chair', 'cushionChair', 'plant', 'lowShelf', 'radio', 'lamp', 'stool'] },
  study: { am: 'የጥናት ክፍል', icon: '📚', color: '#8fae7a', items: ['desk', 'deskChair', 'bookcase', 'shelf', 'squareLamp', 'armchair', 'plant', 'radio'] },
  kids: { am: 'የልጆች ክፍል', icon: '🧸', color: '#e6b85c', items: ['singleBed', 'bear', 'lowShelf', 'wardrobe', 'squareLamp', 'chair', 'oldTv', 'plant'] },
};

export const footprint = (id, rot) => {
  const it = ITEMS[id];
  return rot % 2 ? [it.d, it.w] : [it.w, it.d];
};
export function cellsOf(p) {
  const [w, d] = footprint(p.id, p.rot);
  const out = [];
  for (let i = 0; i < w; i += 1) for (let j = 0; j < d; j += 1) out.push(`${p.x + i},${p.z + j}`);
  return out;
}
export function fits(p, w, d, taken) {
  const [fw, fd] = footprint(p.id, p.rot);
  if (p.x < 0 || p.z < 0 || p.x + fw > w || p.z + fd > d) return false;
  return cellsOf(p).every((c) => !taken.has(c));
}
// Right cells are enough unless the turn can be seen and this level asks for it.
export const samePlace = (a, b, needRot = true) => {
  if (a.x !== b.x || a.z !== b.z) return false;
  const [w, d] = footprint(a.id, a.rot);
  const [bw, bd] = footprint(b.id, b.rot);
  return w === bw && d === bd && (ITEMS[a.id].spin === false || !needRot || a.rot === b.rot);
};

// ── House plans ─────────────────────────────────────────────────────────────
const EXTRA_ROOMS = ['dining', 'study', 'kids'];

export function housePlan(house) {
  for (let attempt = 0; ; attempt += 1) {
    const plan = tryPlan(house, makeRng(house * 7919 + attempt * 104729 + 17));
    if (plan) return plan;
  }
}

function tryPlan(house, rng) {
  const p = (house - 1) / 99;
  const count = Math.min(7, 4 + Math.floor(p * 3.2 + rng.next() * 0.8));
  const w = rng.int(8, 9) + (count > 5 ? 2 : count > 4 ? 1 : 0);
  const d = rng.int(7, 8) + (count > 6 ? 2 : count > 5 ? 1 : 0);
  const rects = [{ x: 0, z: 0, w, d }];
  while (rects.length < count) {
    rects.sort((a, b) => b.w * b.d - a.w * a.d);
    const i = rects.findIndex((r) => r.w >= 6 || r.d >= 6);
    if (i < 0) return null;
    const r = rects.splice(i, 1)[0];
    const alongX = r.w >= 6 && (r.d < 6 || r.w >= r.d);
    const size = alongX ? r.w : r.d;
    const cut = rng.int(3, size - 3);
    rects.push(
      alongX ? { ...r, w: cut } : { ...r, d: cut },
      alongX ? { ...r, x: r.x + cut, w: r.w - cut } : { ...r, z: r.z + cut, d: r.d - cut }
    );
  }
  rects.sort((a, b) => b.w * b.d - a.w * a.d);
  const types = ['salon', 'bedroom', 'kitchen', ...rng.shuffle(EXTRA_ROOMS).slice(0, count - 4), 'bath'];
  const rooms = rects.map((r, i) => ({ id: types[i], ...r }));

  // Doors: a spanning tree over touching rooms, starting at the salon.
  const shared = (a, b) => {
    const out = [];
    for (const [p1, p2] of [[a, b], [b, a]]) {
      if (p1.x + p1.w === p2.x) for (let z = Math.max(p1.z, p2.z); z < Math.min(p1.z + p1.d, p2.z + p2.d); z += 1) out.push({ x: p2.x, z, axis: 'x' });
      if (p1.z + p1.d === p2.z) for (let x = Math.max(p1.x, p2.x); x < Math.min(p1.x + p1.w, p2.x + p2.w); x += 1) out.push({ x, z: p2.z, axis: 'z' });
    }
    return out;
  };
  const doors = [];
  const reached = new Set([0]);
  while (reached.size < rooms.length) {
    const options = [];
    for (const i of reached) for (let j = 0; j < rooms.length; j += 1) if (!reached.has(j)) for (const e of shared(rooms[i], rooms[j])) options.push([j, e]);
    if (!options.length) return null;
    const [j, edge] = rng.pick(options);
    reached.add(j);
    doors.push(edge);
  }
  // Edge {x,z,axis:'x'} is the wall on the -x side of cell x,z; axis 'z' is on its -z side.
  const outer = (r) => {
    const out = [];
    for (let i = 0; i < r.w; i += 1) {
      if (r.z === 0) out.push({ x: r.x + i, z: 0, axis: 'z' });
      if (r.z + r.d === d) out.push({ x: r.x + i, z: d, axis: 'z' });
    }
    for (let i = 0; i < r.d; i += 1) {
      if (r.x === 0) out.push({ x: 0, z: r.z + i, axis: 'x' });
      if (r.x + r.w === w) out.push({ x: w, z: r.z + i, axis: 'x' });
    }
    return out;
  };
  const front = rng.pick(outer(rooms[0]).filter((e) => e.axis === 'z' && e.z === d).concat(outer(rooms[0])).slice(0, 4));
  const key = (e) => `${e.axis}${e.x},${e.z}`;
  const used = new Set([key(front), ...doors.map(key)]);
  const windows = [];
  for (const r of rooms) {
    const free = rng.shuffle(outer(r).filter((e) => !used.has(key(e))));
    if (!free.length) return null;
    for (const e of free.slice(0, r.w * r.d > 12 ? 2 : 1)) {
      used.add(key(e));
      windows.push(e);
    }
  }
  return {
    house, w, d, rooms, doors, front, windows,
    roof: rng.pick(['gable', 'gable', 'hip', 'flat']),
    palette: rng.int(0, 5),
    roofColor: rng.int(0, 4),
    sky: rng.int(0, 3),
  };
}

// Straight wall pieces: unit edges on one line that separate the same two sides (-1 = outside).
// axis 'x' runs along z at x = at; axis 'z' runs along x at z = at. lo/hi = room on the -/+ side.
export function wallRuns(plan) {
  const roomAt = (x, z) => plan.rooms.findIndex((r) => x >= r.x && x < r.x + r.w && z >= r.z && z < r.z + r.d);
  const runs = [];
  const scan = (axis, lines, length) => {
    for (let at = 0; at <= lines; at += 1) {
      let run = null;
      for (let i = 0; i < length; i += 1) {
        const lo = axis === 'x' ? roomAt(at - 1, i) : roomAt(i, at - 1);
        const hi = axis === 'x' ? roomAt(at, i) : roomAt(i, at);
        if (lo === hi) run = null;
        else if (run && run.lo === lo && run.hi === hi) run.to = i + 1;
        else runs.push((run = { axis, at, from: i, to: i + 1, lo, hi }));
      }
    }
  };
  scan('x', plan.w, plan.d);
  scan('z', plan.d, plan.w);
  const has = (list, run, i) => list.some((e) => e.axis === run.axis && (run.axis === 'x' ? e.x === run.at && e.z === i : e.z === run.at && e.x === i));
  for (const run of runs) {
    run.cells = [];
    for (let i = run.from; i < run.to; i += 1) run.cells.push(has([...plan.doors, plan.front], run, i) ? 'door' : has(plan.windows, run, i) ? 'window' : 'wall');
  }
  return runs;
}

// The wall of a room touches edge e when the edge borders one of the room's cells.
function edgeCell(r, e) {
  const cells = e.axis === 'x' ? [[e.x, e.z], [e.x - 1, e.z]] : [[e.x, e.z], [e.x, e.z - 1]];
  const c = cells.find(([x, z]) => x >= r.x && x < r.x + r.w && z >= r.z && z < r.z + r.d);
  return c ? [c[0] - r.x, c[1] - r.z] : null;
}
export function roomOpenings(plan, room) {
  const list = (edges) => edges.map((e) => edgeCell(room, e)).filter(Boolean);
  return { doors: list([...plan.doors, plan.front]), windows: list(plan.windows) };
}

// ── Furniture layouts ───────────────────────────────────────────────────────
function wallSpots(id, w, d) {
  const out = [];
  for (let rot = 0; rot < 4; rot += 1) {
    const [fw, fd] = footprint(id, rot);
    // rot 0 faces +z, so its back is on the -z wall; each quarter turn moves it to the next wall.
    if (rot === 0) for (let x = 0; x + fw <= w; x += 1) out.push({ id, x, z: 0, rot });
    if (rot === 1) for (let z = 0; z + fd <= d; z += 1) out.push({ id, x: 0, z, rot });
    if (rot === 2) for (let x = 0; x + fw <= w; x += 1) out.push({ id, x, z: d - fd, rot });
    if (rot === 3) for (let z = 0; z + fd <= d; z += 1) out.push({ id, x: w - fw, z, rot });
  }
  return out.filter((p) => fits(p, w, d, new Set()));
}
function anySpots(id, w, d) {
  const out = [];
  for (let rot = 0; rot < 4; rot += 1) for (let x = 0; x < w; x += 1) for (let z = 0; z < d; z += 1) out.push({ id, x, z, rot });
  return out.filter((p) => fits(p, w, d, new Set()));
}
export function layoutItems(rng, ids, w, d, blocked) {
  const taken = new Set(blocked);
  const out = [];
  const order = ids.slice().sort((a, b) => ITEMS[b].w * ITEMS[b].d - ITEMS[a].w * ITEMS[a].d);
  for (const id of order) {
    const spots = (ITEMS[id].wall ? wallSpots(id, w, d) : anySpots(id, w, d)).filter((p) => fits(p, w, d, taken));
    if (!spots.length) continue;
    const spot = rng.pick(spots);
    cellsOf(spot).forEach((c) => taken.add(c));
    out.push(spot);
  }
  return out;
}

// The finished furniture of a room. Later steps show earlier rooms with exactly this layout.
export function roomLayout(plan, room, count) {
  const rng = makeRng(plan.house * 31337 + room.x * 101 + room.z * 977 + room.w * 13 + count);
  const pool = ROOMS[room.id].items;
  const { doors } = roomOpenings(plan, room);
  const ids = [...pool.slice(0, 2), ...rng.shuffle(pool.slice(2))].slice(0, Math.min(count, Math.floor((room.w * room.d) / 1.7)));
  return layoutItems(rng, ids, room.w, room.d, doors.map((c) => c.join()));
}

// ── Clue puzzles ────────────────────────────────────────────────────────────
const dist = (a, b) => Math.abs(a.x - b.x) + Math.abs(a.z - b.z);

export function clueHolds(clue, at, ctx) {
  const a = at[clue.a];
  const b = clue.b === undefined ? null : at[clue.b];
  switch (clue.type) {
    case 'window': return ctx.windows.some(([x, z]) => dist(a, { x, z }) === 0);
    case 'notWindow': return !ctx.windows.some(([x, z]) => dist(a, { x, z }) === 0);
    case 'corner': return (a.x === 0 || a.x === ctx.w - 1) && (a.z === 0 || a.z === ctx.d - 1);
    case 'notCorner': return !((a.x === 0 || a.x === ctx.w - 1) && (a.z === 0 || a.z === ctx.d - 1));
    case 'near': return dist(a, b) === 1;
    case 'notNear': return dist(a, b) !== 1;
    case 'line': return a.x === b.x || a.z === b.z;
    case 'notLine': return a.x !== b.x && a.z !== b.z;
    case 'farther': return ctx.door(a) > ctx.door(b);
    default: return false;
  }
}
// "ከ" (from/than) swallows a leading "የ" (of): ከ + የቡና ማሽን -> ከቡና ማሽን.
const from = (name) => `ከ${name.replace(/^የ/, '')}`;

export function clueText(clue, name) {
  const a = name(clue.a);
  const b = clue.b === undefined ? '' : name(clue.b);
  return {
    window: `${a} መስኮት ሥር ነው`,
    notWindow: `${a} መስኮት ሥር አይደለም`,
    corner: `${a} ጥግ ላይ ነው`,
    notCorner: `${a} ጥግ ላይ አይደለም`,
    near: `${a} ${from(b)} አጠገብ ነው`,
    notNear: `${a} ${from(b)} አጠገብ አይደለም`,
    line: `${a} እና ${b} በአንድ መስመር ናቸው`,
    notLine: `${a} እና ${b} በአንድ መስመር አይደሉም`,
    farther: `${from(b)} ይልቅ ${a} ከበሩ ይርቃል`,
  }[clue.type];
}

function permutations(n) {
  const out = [];
  const walk = (left, cur) => {
    if (!left.length) out.push(cur);
    else left.forEach((v, i) => walk([...left.slice(0, i), ...left.slice(i + 1)], [...cur, v]));
  };
  walk(Array.from({ length: n }, (_, i) => i), []);
  return out;
}
// pads[i] is the spot; order[i] = index of the pad item i stands on.
export function clueSolutions(puzzle) {
  const { pads, ids, clues, ctx } = puzzle;
  return permutations(ids.length).filter((perm) => {
    const at = {};
    ids.forEach((id, i) => { at[id] = pads[perm[i]]; });
    return clues.every((c) => clueHolds(c, at, ctx));
  });
}

function cluePuzzle(rng, d, w, h, openings, pool) {
  const n = Math.min(pool.length, 6, ramp(d, 3, 6));
  const blocked = new Set(openings.doors.map((c) => c.join()));
  const ctx = {
    w, d: h, windows: openings.windows,
    door: (p) => Math.min(...openings.doors.map(([x, z]) => dist(p, { x, z }))),
  };
  for (let attempt = 0; attempt < 400; attempt += 1) {
    const ids = rng.shuffle(pool).slice(0, n);
    // Pads sit along walls and always hold one 1x1 item, already turned to face the room.
    const spots = rng.shuffle(wallSpots(ids[0], w, h).filter((p) => !blocked.has(`${p.x},${p.z}`)));
    const pads = [];
    for (const s of spots) if (pads.length < n && !pads.some((p) => p.x === s.x && p.z === s.z)) pads.push({ x: s.x, z: s.z, rot: s.rot });
    if (pads.length < n) return null;
    const at = {};
    ids.forEach((id, i) => { at[id] = pads[i]; });

    // Early levels lean on direct clues; later ones on relations and negatives.
    const weights = { window: 3 - 2.6 * d, corner: 3 - 2.6 * d, near: 2.2, line: 1.4, farther: 1 + d, notNear: 0.5 + d * 1.4, notWindow: 0.3 + d, notCorner: 0.3 + d, notLine: 0.3 + d * 1.2 };
    const all = [];
    for (const a of ids) {
      for (const type of ['window', 'corner', 'notWindow', 'notCorner']) all.push({ type, a });
      for (const b of ids) {
        if (a === b) continue;
        all.push({ type: 'farther', a, b });
        if (a < b) for (const type of ['near', 'notNear', 'line', 'notLine']) all.push({ type, a, b });
      }
    }
    const truths = all
      .filter((c) => clueHolds(c, at, ctx))
      .map((c) => [Math.pow(rng.next(), 1 / weights[c.type]), c])
      .sort((x, y) => y[0] - x[0])
      .map((x) => x[1]);

    let worlds = permutations(n);
    const clues = [];
    for (const c of truths) {
      if (worlds.length === 1) break;
      const left = worlds.filter((perm) => {
        const here = {};
        ids.forEach((id, i) => { here[id] = pads[perm[i]]; });
        return clueHolds(c, here, ctx);
      });
      if (left.length < worlds.length) {
        worlds = left;
        clues.push(c);
      }
    }
    if (worlds.length !== 1) continue;
    // Drop clues that turned out to be redundant.
    for (let i = clues.length - 1; i >= 0; i -= 1) {
      const rest = clues.filter((_, k) => k !== i);
      if (clueSolutions({ pads, ids, clues: rest, ctx }).length === 1) clues.splice(i, 1);
    }
    if (clues.length > 9) continue;
    return { pads, ids, clues: rng.shuffle(clues), ctx, answer: Object.fromEntries(ids.map((id, i) => [id, i])) };
  }
  return null;
}

// ── Wiring puzzle ───────────────────────────────────────────────────────────
// Bits: 1 = -z, 2 = +x, 4 = +z, 8 = -x.
export const WIRE_DIRS = [[1, 0, -1, 4], [2, 1, 0, 8], [4, 0, 1, 1], [8, -1, 0, 2]];
export const turnMask = (mask, turns) => {
  let m = mask;
  for (let i = 0; i < ((turns % 4) + 4) % 4; i += 1) m = ((m << 1) & 15) | (m >> 3);
  return m;
};
export function poweredCells(grid) {
  const { w, h, source, masks } = grid;
  const seen = new Set([source]);
  const queue = [source];
  while (queue.length) {
    const at = queue.pop();
    const x = at % w;
    const z = Math.floor(at / w);
    for (const [bit, dx, dz, back] of WIRE_DIRS) {
      const nx = x + dx;
      const nz = z + dz;
      if (!(masks[at] & bit) || nx < 0 || nz < 0 || nx >= w || nz >= h) continue;
      const next = nz * w + nx;
      if (masks[next] & back && !seen.has(next)) {
        seen.add(next);
        queue.push(next);
      }
    }
  }
  return seen;
}
function wirePuzzle(rng, d, w, h) {
  const n = w * h;
  const solved = new Array(n).fill(0);
  const source = rng.int(0, n - 1);
  const seen = new Set([source]);
  const stack = [source];
  while (seen.size < n) {
    // Mostly depth-first gives long winding wires; the random jumps add branches.
    const i = rng.chance(0.75) ? stack.length - 1 : rng.int(0, stack.length - 1);
    const at = stack[i];
    const options = WIRE_DIRS.filter(([bit, dx, dz]) => {
      const nx = (at % w) + dx;
      const nz = Math.floor(at / w) + dz;
      return nx >= 0 && nz >= 0 && nx < w && nz < h && !seen.has(nz * w + nx);
    });
    if (!options.length) {
      stack.splice(i, 1);
      continue;
    }
    const [bit, dx, dz, back] = rng.pick(options);
    const next = at + dx + dz * w;
    solved[at] |= bit;
    solved[next] |= back;
    seen.add(next);
    stack.push(next);
  }
  let turns;
  do {
    turns = solved.map((m) => (m === 15 ? 0 : rng.int(0, 3)));
  } while (poweredCells({ w, h, source, masks: solved.map((m, i) => turnMask(m, turns[i])) }).size === n);
  // Fewest taps: every tap is one clockwise quarter turn.
  const par = solved.reduce((sum, m, i) => {
    for (let k = 0; k < 4; k += 1) if (turnMask(m, turns[i] + k) === m) return sum + k;
    return sum;
  }, 0);
  return { w, h, source, solved, masks: solved.map((m, i) => turnMask(m, turns[i])), par };
}

// ── House levels ────────────────────────────────────────────────────────────
export const HOUSE_STEPS = [
  { id: 'plan', icon: '📐', am: 'መሠረት' },
  { id: 'walls', icon: '🧱', am: 'ግድግዳ' },
  { id: 'furnish', room: 'salon', icon: '🛋️', am: 'ሳሎን' },
  { id: 'clues', room: 'kitchen', icon: '🍳', am: 'ኩሽና' },
  { id: 'wires', icon: '💡', am: 'መብራት' },
  { id: 'furnish', room: 'bedroom', icon: '🛏️', am: 'መኝታ ቤት' },
  { id: 'spot', room: 'salon', icon: '🔍', am: 'ምን ተቀየረ?' },
  { id: 'clues', room: 'bath', icon: '🛁', am: 'መታጠቢያ ቤት' },
  { id: 'furnish', room: 'extra', icon: '🪑', am: 'ተጨማሪ ክፍል' },
  { id: 'sort', icon: '🏡', am: 'ጣሪያና ርክክብ' },
];

export function splitLevel(level) {
  const n = clampLevel(level);
  return { level: n, unit: Math.floor((n - 1) / STEPS) + 1, step: (n - 1) % STEPS };
}

const roomCount = (house) => 5 + Math.round(((house - 1) / 99) * 4);

export function houseRooms(plan) {
  return plan.rooms.map((room) => ({ ...room, items: roomLayout(plan, room, roomCount(plan.house)) }));
}

export function houseLevel(level) {
  const { level: n, unit, step } = splitLevel(level);
  const d = difficulty(n);
  const rng = makeRng(n * 2654435761 + 11);
  const plan = housePlan(unit);
  const def = HOUSE_STEPS[step];
  const base = { mode: 'house', level: n, house: unit, step, kind: def.id, icon: def.icon, title: def.am, d, plan, hearts: 3 };
  const room = def.room === 'extra' ? plan.rooms.find((r) => EXTRA_ROOMS.includes(r.id)) : plan.rooms.find((r) => r.id === def.room);

  if (def.id === 'plan') return { ...base, viewMs: ramp(d, 7000, 2600), spin: d > 0.12 ? rng.pick([1, 2, 3]) : 0 };

  if (def.id === 'walls') {
    const pads = plan.rooms.length + 4;
    return { ...base, pads, ...sequencePart(rng, d, pads) };
  }

  if (def.id === 'clues') {
    const pool = ROOMS[room.id].items.filter((id) => ITEMS[id].w === 1 && ITEMS[id].d === 1 && ITEMS[id].wall);
    const puzzle = cluePuzzle(rng, d, room.w, room.d, roomOpenings(plan, room), pool);
    if (puzzle) return { ...base, room, title: ROOMS[room.id].am, ...puzzle };
    return furnishLevel(base, rng, plan, room);
  }

  if (def.id === 'wires') return { ...base, wires: wirePuzzle(rng, d, ramp(d, 4, 8), ramp(d, 4, 7)) };

  if (def.id === 'spot' || (def.room === 'extra' && !room)) {
    const target = room || plan.rooms.find((r) => r.id === 'bedroom');
    return { ...base, kind: 'spot', icon: '🔍', title: 'ምን ተቀየረ?', room: target, ...spotPuzzle(rng, d, target, roomOpenings(plan, target), ROOMS[target.id].items) };
  }

  if (def.id === 'sort') {
    // Which item was in which room? Later houses hide things where you would not expect them.
    const count = Math.min(14, ramp(d, 5, 13));
    const ids = rng.shuffle(Object.keys(ITEMS).filter((id) => !ITEMS[id].prop && ITEMS[id].w === 1)).slice(0, count);
    const items = ids.map((id, i) => {
      const home = plan.rooms.findIndex((r) => ROOMS[r.id].items.includes(id));
      const odd = home < 0 || rng.chance(0.25 + d * 0.6);
      return { id, room: i < plan.rooms.length && odd ? i : odd ? rng.int(0, plan.rooms.length - 1) : home };
    });
    const spots = plan.rooms.map((r) => {
      const { doors } = roomOpenings(plan, r);
      const mine = items.filter((x) => x.room === plan.rooms.indexOf(r)).map((x) => x.id);
      return layoutItems(rng, mine, r.w, r.d, doors.map((c) => c.join()));
    });
    const placed = spots.flatMap((list, i) => list.map((p) => ({ ...p, room: i })));
    return { ...base, items: placed, viewMs: 2500 + placed.length * ramp(d, 1300, 650) };
  }

  return furnishLevel(base, rng, plan, room);
}

// Nobody holds 12 taps in mind at once, so hard levels ask for more rounds, speed and reverse order.
function sequencePart(rng, d, pads) {
  const reverse = d > 0.3 && rng.chance(0.5);
  const size = ramp(d, 4, 7) - (reverse ? 1 : 0);
  const rounds = Array.from({ length: ramp(d, 2, 3) }, () => {
    const seq = [];
    while (seq.length < size) {
      const next = rng.int(0, pads - 1);
      if (next !== seq[seq.length - 1]) seq.push(next);
    }
    return seq;
  });
  return { rounds, reverse, beatMs: ramp(d, 720, 360) };
}

function furnishLevel(base, rng, plan, room) {
  const { d } = base;
  const { doors } = roomOpenings(plan, room);
  const pool = ROOMS[room.id].items;
  const n = Math.min(ramp(d, 3, 9), Math.floor((room.w * room.d) / 2));
  const ids = [...pool.slice(0, 1), ...rng.shuffle(pool.slice(1))].slice(0, n);
  const items = layoutItems(rng, ids, room.w, room.d, doors.map((c) => c.join()));
  const used = new Set(items.map((p) => p.id));
  const decoys = rng.shuffle(pool.filter((id) => !used.has(id))).slice(0, ramp(d, 0, 4));
  return {
    ...base, kind: 'furnish', title: ROOMS[room.id].am, icon: ROOMS[room.id].icon, room,
    ...arrangeRules(rng, d, items, decoys),
  };
}

function arrangeRules(rng, d, items, decoys) {
  return {
    items,
    tray: rng.shuffle([...items.map((p) => p.id), ...decoys]),
    decoys,
    needRot: d > 0.1,
    viewMs: 2200 + items.length * ramp(d, 1500, 750),
    spin: d > 0.18 ? rng.pick([1, 2, 3]) : 0,
  };
}

function spotPuzzle(rng, d, room, openings, pool) {
  const blocked = openings.doors.map((c) => c.join());
  const want = Math.min(pool.length, ramp(d, 5, 10), Math.floor((room.w * room.d) / 1.8));
  let before = [];
  for (let i = 0; i < 20 && before.length < Math.min(want, 5); i += 1) before = layoutItems(rng, rng.shuffle(pool).slice(0, want), room.w, room.d, blocked);
  const goal = Math.min(before.length - 2, ramp(d, 1, 4));
  const after = before.map((p) => ({ ...p }));
  const changed = [];
  for (const i of rng.shuffle(before.map((_, k) => k))) {
    if (changed.length >= goal) break;
    const others = new Set([...blocked, ...after.flatMap((p, k) => (k === i ? [] : cellsOf(p)))]);
    const p = after[i];
    const kinds = rng.shuffle(d < 0.15 ? ['move', 'swap'] : ['move', 'swap', 'turn']);
    for (const kind of kinds) {
      let next = null;
      if (kind === 'turn' && ITEMS[p.id].spin !== false) next = { ...p, rot: (p.rot + 2) % 4 };
      if (kind === 'move') {
        const spots = (ITEMS[p.id].wall ? wallSpots(p.id, room.w, room.d) : anySpots(p.id, room.w, room.d)).filter(
          (s) => fits(s, room.w, room.d, others) && dist(s, p) >= 1 && !samePlace(s, p)
        );
        if (spots.length) next = rng.pick(spots);
      }
      if (kind === 'swap') {
        const usedIds = new Set(after.map((q) => q.id).concat(before.map((q) => q.id)));
        const alts = pool.filter((id) => !usedIds.has(id) && ITEMS[id].w === ITEMS[p.id].w && ITEMS[id].d === ITEMS[p.id].d);
        if (alts.length) next = { ...p, id: rng.pick(alts) };
      }
      if (next && fits(next, room.w, room.d, others)) {
        after[i] = next;
        changed.push(i);
        break;
      }
    }
  }
  return { before, after, changed, viewMs: 3000 + before.length * ramp(d, 900, 450), spin: d > 0.3 ? rng.pick([1, 2, 3]) : 0 };
}

// ── Coffee levels ───────────────────────────────────────────────────────────
export const COFFEE_STEPS = [
  { id: 'arrange', icon: '🌿', am: 'ዝግጅት' },
  { id: 'pick', icon: '🫘', am: 'ቡና መልቀም' },
  { id: 'roast', icon: '🔥', am: 'ቡና መቁላት' },
  { id: 'aroma', icon: '💨', am: 'ጭሱን ማሽተት' },
  { id: 'grind', icon: '⚱️', am: 'መውቀጥ' },
  { id: 'boil', icon: '🫖', am: 'በጀበና ማፍላት' },
  { id: 'serve', round: 0, icon: '☕', am: 'አቦል' },
  { id: 'serve', round: 1, icon: '☕', am: 'ቶና' },
  { id: 'serve', round: 2, icon: '☕', am: 'በረካ' },
  { id: 'grand', icon: '👑', am: 'ሙሉ ሥነ ሥርዓት' },
];
const CEREMONY_ITEMS = ['jebena', 'brazier', 'rekebot', 'incense', 'popcorn', 'mortar', 'sugar', 'mesob', 'dabo', 'berchuma', 'pan', 'water', 'tenaAdam'];
export const MAT = { w: 5, d: 5 };

const guestsFor = (d) => ramp(d, 3, 6);

function roastPart(rng, d, batches) {
  return {
    batches: Array.from({ length: batches }, () => ({
      target: Math.round((0.38 + rng.next() * 0.5) * 100) / 100,
      seconds: ramp(d, 17, 9),
      gust: d > 0.2 ? rng.next() * d * 0.5 : 0, // fire that speeds up and slows down
    })),
    tolerance: 0.11 - 0.065 * d,
    showMs: ramp(d, 3200, 1300),
  };
}
function grindPart(rng, d, count) {
  const pads = d > 0.25 ? 4 : 3;
  const size = ramp(d, 4, 8);
  return { rounds: Array.from({ length: count }, () => Array.from({ length: size }, () => rng.int(0, pads - 1))), pads, beatMs: ramp(d, 680, 380) };
}
function servePart(rng, d, round, guests) {
  const extras = d > 0.3 ? ['none', 'tenaAdam', 'salt', 'butter'] : d > 0.08 ? ['none', 'tenaAdam'] : ['none'];
  const order = () => ({ sugar: rng.int(0, 3), extra: rng.pick(extras), half: d > 0.05 && rng.chance(0.4) });
  const orders = Array.from({ length: guests }, order);
  // Same order for everyone would not need any memory.
  if (orders.every((o) => o.sugar === orders[0].sugar)) orders[0].sugar = (orders[0].sugar + 1) % 4;
  const swaps = [];
  for (let i = 0; i < Math.min(4, Math.round(round * (0.6 + d * 1.6))); i += 1) {
    const a = rng.int(0, guests - 1);
    swaps.push([a, (a + rng.int(1, guests - 1)) % guests]);
  }
  const updates = [];
  if (round === 2) {
    for (const g of rng.shuffle(orders.map((_, i) => i)).slice(0, 1 + Math.round(d))) {
      updates.push({ guest: g, sugar: (orders[g].sugar + rng.int(1, 3)) % 4 });
    }
  }
  return { round, guests, orders, swaps, updates, showMs: ramp(d, 2600, 1150), band: 0.17 - 0.08 * d };
}
export function finalOrders(part) {
  const out = part.orders.map((o) => ({ ...o }));
  for (const u of part.updates) out[u.guest].sugar = u.sugar;
  return out;
}

export function coffeeLevel(level) {
  const { level: n, unit, step } = splitLevel(level);
  const d = difficulty(n);
  const rng = makeRng(n * 1597334677 + 5);
  const def = COFFEE_STEPS[step];
  const look = makeRng(unit * 6151 + 3);
  const base = {
    mode: 'coffee', level: n, house: unit, step, kind: def.id, icon: def.icon, title: def.am, d, hearts: 3,
    sky: look.int(0, 3), cloth: look.int(0, 4), guests: guestsFor(d), guestSeed: unit,
  };
  switch (def.id) {
    case 'arrange': {
      const ids = [...CEREMONY_ITEMS.slice(0, 2), ...rng.shuffle(CEREMONY_ITEMS.slice(2))].slice(0, ramp(d, 3, 9));
      const items = layoutItems(rng, ids, MAT.w, MAT.d, []);
      const used = new Set(items.map((p) => p.id));
      const decoys = rng.shuffle(CEREMONY_ITEMS.filter((id) => !used.has(id))).slice(0, ramp(d, 0, 4));
      return { ...base, ...arrangeRules(rng, d, items, decoys), needRot: d > 0.3 };
    }
    case 'pick': return { ...base, beans: ramp(d, 70, 150), bad: ramp(d, 4, 14), stealth: d, seconds: ramp(d, 45, 30), seed: rng.int(1, 1e9) };
    case 'roast': return { ...base, ...roastPart(rng, d, ramp(d, 1, 4)) };
    case 'aroma': return { ...base, ...sequencePart(rng, d, base.guests) };
    case 'grind': return { ...base, ...grindPart(rng, d, ramp(d, 2, 3)) };
    case 'boil': {
      const pots = d > 0.45 ? 3 : d > 0.1 ? 2 : 1;
      return { ...base, pots: Array.from({ length: pots }, () => ({ seconds: ramp(d, 7, 4.6) + rng.next() * 3 })), lifts: 3, window: 1.7 - 0.9 * d };
    }
    case 'serve': return { ...base, ...servePart(rng, d, def.round, base.guests) };
    default:
      return {
        ...base,
        roast: roastPart(rng, d, 1),
        grind: grindPart(rng, d, 1),
        serve: servePart(rng, d, 2, base.guests),
      };
  }
}

export const buildLevel = (mode, level) => (mode === 'house' ? houseLevel(level) : coffeeLevel(level));
export const stepsOf = (mode) => (mode === 'house' ? HOUSE_STEPS : COFFEE_STEPS);

// Three stars = clean run. Each lost heart or used hint costs one.
export const starsFor = (mistakes, hints = 0) => Math.max(1, 3 - Math.min(2, mistakes + hints));

// ── Progress ────────────────────────────────────────────────────────────────
// One digit (1-3 stars) per finished level, e.g. "3321" = levels 1-4 done, level 5 open.
export const cleanProgress = (s) => (typeof s === 'string' && /^[1-3]{0,1000}$/.test(s) ? s : '');
export const openLevel = (progress) => Math.min(MAX_LEVEL, progress.length + 1);
export function withResult(progress, level, stars) {
  const p = cleanProgress(progress);
  const i = level - 1;
  if (i < 0 || i > p.length || i >= MAX_LEVEL || !(stars >= 1 && stars <= 3)) return p;
  return p.slice(0, i) + Math.max(stars, Number(p[i]) || 0) + p.slice(i + 1);
}
export function mergeProgress(a, b) {
  const x = cleanProgress(a);
  const y = cleanProgress(b);
  return Array.from({ length: Math.max(x.length, y.length) }, (_, i) => Math.max(Number(x[i]) || 0, Number(y[i]) || 0)).join('');
}

// ── What earlier steps already built ────────────────────────────────────────
// Furniture per room index, exactly as the player placed it in steps before `step`.
export function builtRooms(unit, step) {
  const plan = housePlan(unit);
  const out = {};
  for (let s = 0; s < step; s += 1) {
    const L = houseLevel((unit - 1) * STEPS + s + 1);
    if (!L.room) continue;
    const at = plan.rooms.findIndex((r) => r.x === L.room.x && r.z === L.room.z);
    if (L.kind === 'furnish') out[at] = L.items;
    if (L.kind === 'clues') out[at] = L.ids.map((id) => ({ id, ...L.pads[L.answer[id]] }));
    if (L.kind === 'spot') out[at] = L.after;
  }
  if (step >= STEPS) houseRooms(plan).forEach((r, i) => { out[i] ||= r.items; });
  return out;
}
