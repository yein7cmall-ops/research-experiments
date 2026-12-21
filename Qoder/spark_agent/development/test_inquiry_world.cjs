'use strict';
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const vm = require('node:vm');
const W = require('./inquiry_world.js');
const { create, ask, grade, reverse, unlock, publicView } = W;
const copy = w => JSON.parse(JSON.stringify(w));
const table = w => Array.from({ length: 16 }, (_, c) => grade(w, c));
const sample = (w, n) => Array.from({ length: n }, () => ask(w, 0));
const kinds = ['single', 'pair', 'triple', 'hidden', 'noise'];

assert.deepEqual(create(0), create(0, 'single'));
for (const kind of ['bad', '__proto__', 'constructor', null, 1]) {
  assert.throws(() => create(0, kind), RangeError);
}
for (const seed of [NaN, Infinity, null, {}, undefined]) assert.throws(() => create(seed), TypeError);

// Enumerate the permitted truth tables independently of the private representation.
const inputs = { single: ['A','B','C'], pair: ['AB','AC','BC'], triple: ['ABC'], hidden: ['AD','BD','CD'] };
for (const [kind, groups] of Object.entries(inputs)) {
  const expected = new Set();
  for (const group of groups) for (const flip of [0, 1]) {
    expected.add(Array.from({ length: 16 }, (_, c) => [...group].reduce(
      (v, ch) => v ^ ((c >> 'ABCD'.indexOf(ch)) & 1), flip)).join(''));
  }
  const seen = new Set();
  for (let seed = 0; seed < 128; seed++) seen.add(table(create(seed, kind)).join(''));
  assert.deepEqual(seen, expected);
}

for (const kind of kinds) {
  const w = create('trial', kind);
  const view = publicView(w);
  assert.deepEqual(view, { visible: 3, remaining: 32, paid: 0 });
  view.visible = 4;
  assert.equal(publicView(w).visible, 3);
  const before = copy(w);
  const truth = table(w);
  assert.deepEqual(w, before);
  if (kind === 'noise') assert.deepEqual(truth, Array(16).fill(0.5));
  reverse(w);
  assert.deepEqual(table(w), truth.map(p => 1 - p));
  reverse(w);
  assert.deepEqual(w, before);

  for (const code of [-1, 8, 15, 16, 2 ** 32, 0.1, NaN, Infinity, '1', null, undefined]) {
    assert.throws(() => ask(w, code), RangeError);
    if (code !== 8 && code !== 15) assert.throws(() => grade(w, code), RangeError);
  }
  assert.deepEqual(w, before);
  sample(w, 5);
  const restored = copy(w);
  for (let i = 0; i < 24; i++) {
    if (i === 7) {
      assert.equal(unlock(w), true);
      unlock(restored);
      assert.equal(unlock(w), false);
      assert.deepEqual(publicView(w), { visible: 4, remaining: 17, paid: 15 });
      assert.throws(() => ask(w, 16), RangeError);
    }
    if (i === 3) { reverse(w); reverse(restored); }
    const code = i < 7 ? i : i % 16;
    const result = ask(w, code);
    assert.ok(result === 0 || result === 1);
    assert.equal(result, ask(restored, code));
    if (kind !== 'noise' && (kind !== 'hidden' || i >= 7)) assert.equal(result, grade(w, code));
  }
  assert.deepEqual(w, restored);
  assert.equal(w.t, 29);
  assert.deepEqual(publicView(w), { visible: 4, remaining: 0, paid: 32 });
  assert.throws(() => ask(w, 0), RangeError);
  assert.deepEqual(w, restored);
}

const locked = create(1);
sample(locked, 30);
assert.equal(unlock(locked), false);
sample(locked, 2);
assert.deepEqual(publicView(locked), { visible: 3, remaining: 0, paid: 32 });
const end = copy(locked);
assert.throws(() => ask(locked, 0), RangeError);
table(locked);
assert.deepEqual(locked, end);

const hidden = sample(create(42, 'hidden'), 32);
const noise = create(42, 'noise');
const noisy = sample(copy(noise), 32);
assert.equal(new Set(hidden).size, 2);
assert.notDeepEqual(hidden, noisy);
assert.notDeepEqual(hidden, noisy.map(b => 1 - b));
unlock(noise);
reverse(noise);
assert.deepEqual(sample(noise, 29), noisy.slice(0, 29));
assert.equal(new Set(noisy.slice(0, 29)).size, 2);

const source = readFileSync(require.resolve('./inquiry_world.js'), 'utf8');
const browser = vm.runInNewContext(source + '\nInquiryWorld', { Date: undefined });
assert.deepEqual(copy(browser.create(42, 'hidden')), create(42, 'hidden'));
console.log('InquiryWorld tests passed');
