'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { open } = require('./vault.js');

const tmp = fs.mkdtempSync(path.join(__dirname, '.vault-test-'));
const dir = path.join(tmp, 'main');
const file = name => path.join(dir, name);
const identity = { program: 'v1', initial: { seed: 42 } };
try {
  assert.throws(() => open('relative', identity), TypeError);
  for (const bad of [null, [], 'id', { seed: NaN }])
    assert.throws(() => open(dir, bad), TypeError);
  const first = open(dir, identity);
  assert.deepEqual(first.steps(), []);
  assert.equal(first.latest(), null);
  for (const step of [NaN, 1.5, Infinity, 2 ** 53, '1', '../1']) {
    assert.throws(() => first.save(step, {}), TypeError);
    assert.throws(() => first.read(step), TypeError);
  }
  const cycle = {};
  cycle.self = cycle;
  for (const bad of [undefined, { x: NaN }, [Infinity], 1n, new Date(), cycle,
    { x: undefined }, Array(1), { get x() { throw Error('getter executed'); } }])
    assert.throws(() => first.save(1, bad), TypeError);
  assert.deepEqual(first.steps(), []);

  const state = { values: [1, null, true], name: '起点' };
  const digest = first.save(2, state);
  assert.match(digest, /^[0-9a-f]{64}$/);
  state.values[0] = 99;
  assert.equal(first.save(2, { name: '起点', values: [1, null, true] }), digest);
  assert.throws(() => first.save(2, state), /conflict/);
  assert.throws(() => open(dir, { ...identity, program: 'v2' }), /identity/);
  assert.throws(() => open(dir, { ...identity, initial: { seed: 43 } }), /identity/);

  const resumed = open(dir, { initial: { seed: 42 }, program: 'v1' });
  const next = resumed.latest();
  next.values[0] = 10;
  resumed.save(10, next);
  resumed.save(-1, false);
  assert.deepEqual(first.steps(), [-1, 2, 10]);
  assert.deepEqual(open(dir, identity).latest(), next);
  const branch = open(path.join(tmp, 'branch'), identity);
  const old = resumed.read(2);
  assert.equal(old.values[0], 1);
  assert.equal(branch.save(2, old), digest);
  old.values[0] = 77;
  branch.save(10, old);
  assert.equal(branch.latest().values[0], 77);
  assert.equal(branch.read(2).values[0], 1);
  assert.equal(resumed.read(2).values[0], 1);
  assert.equal(resumed.latest().values[0], 10);

  fs.writeFileSync(file('.interrupted.tmp'), '{');
  const before = fs.readdirSync(dir);
  const link = fs.linkSync;
  try {
    fs.linkSync = () => { throw Error('simulated failure'); };
    assert.throws(() => resumed.save(11, next), /simulated failure/);
  } finally {
    fs.linkSync = link;
  }
  assert.deepEqual(fs.readdirSync(dir), before);
  assert.deepEqual(open(dir, identity).steps(), [-1, 2, 10]);
  assert.throws(() => resumed.read(11));

  fs.copyFileSync(file('2.json'), file('11.json'));
  assert.throws(() => resumed.read(11), /step/);
  fs.unlinkSync(file('11.json'));
  const changed = JSON.parse(fs.readFileSync(file('10.json'), 'utf8'));
  changed.state.values[0]++;
  fs.writeFileSync(file('10.json'), JSON.stringify(changed) + '\n');
  assert.throws(() => resumed.latest(), /digest/);
  assert.throws(() => resumed.save(10, next), /conflict/);
  assert.equal(branch.latest().values[0], 77);
  const manifest = file('identity.json');
  const id = JSON.parse(fs.readFileSync(manifest, 'utf8'));
  id.identity.initial.seed++;
  fs.writeFileSync(manifest, JSON.stringify(id) + '\n');
  assert.throws(() => open(dir, identity), /identity/);
  assert.throws(() => resumed.save(12, next), /identity/);
  fs.unlinkSync(manifest);
  assert.throws(() => open(dir, identity));
  console.log('vault: all checks passed');
} finally {
  fs.rmSync(tmp, { recursive: true, force: true });
}
