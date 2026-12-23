// Checks that all 2000 levels of the 3D games are valid and solvable.
//   node test-standalone/game-levels.test.mjs
import assert from 'node:assert';
import {
  MAX_LEVEL, ITEMS, MAT, buildLevel, cellsOf, fits, housePlan, mergeProgress,
  openLevel, poweredCells, starsFor, turnMask, wallRuns, withResult, builtRooms, houseRooms,
} from '../public/game3d/levels.mjs';

const seen = {};
function noOverlap(items, w, d, label) {
  const taken = new Set();
  for (const p of items) {
    assert.ok(ITEMS[p.id], `${label}: unknown item ${p.id}`);
    assert.ok(fits(p, w, d, taken), `${label}: ${p.id} overlaps or leaves the room`);
    cellsOf(p).forEach((c) => taken.add(c));
  }
}

for (let level = 1; level <= MAX_LEVEL; level += 1) {
  for (const mode of ['house', 'coffee']) {
    const L = buildLevel(mode, level);
    const label = `${mode} ${level} (${L.kind})`;
    seen[`${mode}:${L.kind}`] = (seen[`${mode}:${L.kind}`] || 0) + 1;
    if (L.kind === 'furnish' || L.kind === 'arrange') {
      const { w, d } = L.room || MAT;
      noOverlap(L.items, w, d, label);
      assert.ok(L.items.length >= 3, `${label}: too few items`);
      assert.deepStrictEqual(L.tray.slice().sort(), L.items.map((p) => p.id).sort(), `${label}: tray differs from the outlines`);
    } else if (L.kind === 'wires') {
      const { w, h, source, solved, masks, par } = L.wires;
      assert.strictEqual(poweredCells({ w, h, source, masks: solved }).size, w * h, `${label}: unsolvable`);
      assert.ok(poweredCells(L.wires).size < w * h, `${label}: already solved`);
      assert.ok(par > 0 && masks.every((m, i) => [0, 1, 2, 3].some((k) => turnMask(m, k) === solved[i])), label);
    } else if (L.kind === 'grind') {
      assert.ok(L.beats > 0, label);
    } else if (L.kind === 'serve' || L.kind === 'grand') {
      const part = L.serve || L;
      assert.strictEqual(part.orders.length, part.guests, label);
      assert.ok(part.band > 0.05, label);
    }
  }
}
for (let h = 1; h <= 100; h += 1) {
  const plan = housePlan(h);
  const cells = plan.rooms.reduce((s, r) => s + r.w * r.d, 0);
  assert.strictEqual(cells, plan.w * plan.d, `house ${h}: rooms must tile the plan`);
  assert.ok(plan.rooms.every((r) => r.w >= 3 && r.d >= 3), `house ${h}: room too small`);
  assert.strictEqual(plan.doors.length, plan.rooms.length - 1, `house ${h}: unreachable room`);
  for (const id of ['salon', 'kitchen', 'bedroom', 'bath']) assert.ok(plan.rooms.some((r) => r.id === id), `house ${h}: no ${id}`);
}
for (const u of [1, 50, 100]) {
  assert.strictEqual(Object.keys(builtRooms(u, 0)).length, 0);
  assert.strictEqual(Object.keys(builtRooms(u, 10)).length, houseRooms(housePlan(u)).length);
}
assert.deepStrictEqual(buildLevel('house', 437).items, buildLevel('house', 437).items);

assert.strictEqual(withResult('', 1, 3), '3');
assert.strictEqual(withResult('3', 3, 3), '3', 'levels cannot be skipped');
assert.strictEqual(withResult('12', 1, 2), '22');
assert.strictEqual(withResult('32', 1, 1), '32', 'stars never go down');
assert.strictEqual(mergeProgress('31', '122'), '322');
assert.strictEqual(openLevel('3'.repeat(1000)), 1000);
assert.deepStrictEqual([starsFor(0), starsFor(1), starsFor(0, 1), starsFor(3)], [3, 2, 2, 1]);
console.log('game levels ok', seen);
