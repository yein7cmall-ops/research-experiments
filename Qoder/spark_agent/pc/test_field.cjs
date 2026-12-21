'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const Field = require('./field.js');
const { create, sense, settle } = Field;
const copy = x => JSON.parse(JSON.stringify(x));
const laws = ['a', 'b', 'c', '!a', '!b', '!c', 'a^b', 'b^c', 'a^c', 'noise'];

test('CommonJS and standalone script expose the same three operations', () => {
  assert.deepEqual(Object.keys(Field).sort(), ['create', 'sense', 'settle']);
  const context = vm.createContext({});
  vm.runInContext(fs.readFileSync(require.resolve('./field.js'), 'utf8'), context);
  const standalone = vm.runInContext('Field', context);
  const w = create(1);
  assert.deepEqual(w, { seed: 1, t: 0, energy: 24, pending: [] });
  const other = standalone.create(1);
  for (const law of laws) {
    assert.deepEqual(copy(standalone.sense(other, 2)), sense(w, 2));
    assert.deepEqual(copy(standalone.settle(other, 2, law)), settle(w, 2, law));
  }
  assert.deepEqual(copy(other), w);
});

test('read-only sensing, recomputation, all truth tables and flips', () => {
  const w = create(2147483647);
  const seen = new Set();
  for (let t = 0; t < 120; t++) {
    const j = t % 3;
    const before = copy(w);
    const input = sense(w, j);
    const { a, b, c } = input;
    assert.deepEqual(input, { a, b, c });
    for (const bit of [a, b, c]) assert.ok(bit === 0 || bit === 1);
    seen.add(`${a}${b}${c}`);
    input.a ^= 1;
    assert.deepEqual(sense(w, j), { a, b, c });
    assert.deepEqual(w, before);
    const expected = [a, b, c, 1-a, 1-b, 1-c, a^b, b^c, a^c];
    for (const [i, law] of laws.entries()) {
      const normal = settle(copy(w), j, law);
      const flipped = settle(copy(w), j, law, true);
      if (law !== 'noise') assert.equal(normal.y, expected[i]);
      assert.deepEqual(flipped, { ...normal, y: 1 - normal.y, scheduled: 3 - normal.scheduled });
    }
    settle(w, j, 'a');
  }
  assert.equal(seen.size, 8);
});

test('three-step delay, costs, single clipping, no immediate reward', () => {
  const w = create(42);
  const lights = [1, 0, 1, 1, 0, 0, 0];
  for (const [t, y] of lights.entries()) {
    const j = t % 3;
    const cost = [2, 1, 3][j];
    const due = t < 3 ? 0 : 3 * lights[t - 3];
    const old = w.energy;
    const r = settle(w, j, 'a', sense(w, j).a !== y);
    const energy = Math.max(0, Math.min(32, old + 1 - cost + due + r.event));
    assert.deepEqual(r, { y, cost, due, energy, scheduled: 3 * y, event: r.event });
    assert.equal(w.energy, energy);
    assert.equal(w.t, t + 1);
  }
  assert.deepEqual(w.pending, []);
  for (const old of [0, 32]) {
    const state = create(11);
    state.energy = old;
    state.t = 3;
    state.pending.push({ at: 3, amount: 3 });
    const r = settle(state, 2, 'b');
    assert.equal(r.energy, Math.max(0, Math.min(32, old + 1 + r.event)));
  }
});

test('JSON snapshot replays across long clock boundaries, including pending rewards', () => {
  for (const start of [4094, 2 ** 28 - 2, 2 ** 32 - 2]) {
    const w = create(37);
    w.t = start;
    settle(w, 0, 'c', sense(w, 0).c === 0);
    const restored = copy(w);
    assert.ok(restored.pending.length);
    for (let i = 0; i < 500; i++) {
      const args = [i % 3, laws[i % laws.length], i % 7 === 0];
      assert.deepEqual(sense(w, args[0]), sense(restored, args[0]));
      assert.deepEqual(settle(w, ...args), settle(restored, ...args));
      assert.deepEqual(w, restored);
    }
  }
});

test('history-independent inputs and shocks; noise balance by station, input and time', t => {
  const n = 196608;
  const w = create(202605);
  const alternate = create(w.seed);
  const counts = new Uint32Array(24);
  const ones = new Uint32Array(24);
  let shocks = 0, total = 0, repeats = 0, previous = 0, parity = 0;
  for (let i = 0; i < n; i++) {
    const j = i % 3;
    const input = sense(w, j);
    assert.deepEqual(sense(alternate, j), input);
    const { y, event } = settle(w, j, 'noise');
    const other = settle(alternate, (j + 1) % 3, 'b^c', true);
    assert.equal(other.event, event);
    assert.ok(event === 0 || event === -5);
    if (event) shocks++;
    const k = 8 * j + 4 * input.a + 2 * input.b + input.c;
    counts[k]++;
    ones[k] += y;
    total += y;
    repeats += Number(y === previous);
    parity += y ^ (i & 1);
    previous = y;
  }
  for (let k = 0; k < counts.length; k++) {
    assert.ok(Math.abs(counts[k] / (n / 24) - 1) < 0.06);
    assert.ok(Math.abs(ones[k] / counts[k] - 0.5) < 0.03);
  }
  for (const count of [total, repeats, parity]) assert.ok(Math.abs(count / n - 0.5) < 0.01);
  assert.ok(Math.abs(shocks / n - 1 / 64) < 0.002);
  t.diagnostic(`n=${n}, noise=1: ${(100 * total / n).toFixed(3)}%, shock: ${(100 * shocks / n).toFixed(3)}%`);
});

test('invalid inputs rejected before mutation', () => {
  for (const seed of [0, -1, 1.5, 2147483648, NaN, Infinity, '1', null, undefined]) {
    assert.throws(() => create(seed));
  }
  const w = create(1);
  for (const j of [-1, 3, 0.5, '0', NaN, undefined]) {
    assert.throws(() => sense(w, j));
    assert.throws(() => settle(w, j, 'a'));
  }
  for (const law of ['a^c ', 'A', 'a^b^c', 'toString', '__proto__', ['a'], undefined]) {
    assert.throws(() => settle(w, 0, law));
  }
  for (const flip of [0, 1, null, 'false']) assert.throws(() => settle(w, 0, 'noise', flip));
  assert.deepEqual(w, create(1));
  for (const patch of [{ seed: 0 }, { t: -1 }, { t: 1.5 }, { t: Number.MAX_SAFE_INTEGER },
    { energy: 33 }, { energy: -1 }, { energy: 1.2 }, { pending: null }, { pending: [{}] }]) {
    const bad = { ...w, ...patch };
    const before = copy(bad);
    assert.throws(() => settle(bad, 1, 'b'));
    assert.deepEqual(bad, before);
  }
});

test('10,000,000 actual steps with independent accounting and bounded queue', () => {
  const w = create(123456);
  const slots = [0, 0, 0];
  let energy = 24;
  for (let i = 0; i < 10000000; i++) {
    const j = i % 3;
    const r = settle(w, j, laws[i % 10]);
    energy = Math.min(32, Math.max(0, energy + 1 + slots[j] + r.event - [2, 1, 3][j]));
    if (r.due !== slots[j] || r.energy !== energy || w.energy !== energy ||
        w.t !== i + 1 || w.pending.length > 3) assert.fail(`step ${i}`);
    slots[j] = r.y * 3;
  }
  assert.equal(w.t, 10000000);
  assert.deepEqual(settle(copy(w), 0, 'noise'), settle(w, 0, 'noise'));
});
