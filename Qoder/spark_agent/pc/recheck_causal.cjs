'use strict';
// Run: node recheck_causal.cjs. Read-only; never execute the study driver.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { createHash } = require('node:crypto');
const read = name => readFileSync(resolve(__dirname, name));
const json = name => JSON.parse(read(name));
const hash = name => createHash('sha256').update(read(name)).digest('hex');
const eq = assert.deepStrictEqual;
const plan = json('trial/plan.json');
for (const [file, pin] of Object.entries(plan.pins)) eq(hash(file), pin, file);
const expected = json('trial/results.json').causal;
const L = require('./life.js');
const O = require('./organism.js');
const { quiet } = require('../neuro/circuit.js');
const domain = plan.domains[0];
eq(domain, ['b', 'a^b']);
eq([plan.seeds[0], plan.prefix, ...plan.interventions], [13101, 72, 73, 366]);
const counts = () => ({tested:0, matched:0, shifted:0, effect:0, unique:0, immediate:0, leak:0});
const detail = {actions:0, idle:0, pairs:0, revisited:0, cutPairs:0, cutLeaks:0,
  matchedEnergyUnequal:0, tiedEffects:0, robustToAllStarts:0, firstDifferences:{}};
const frozen = {freeze:true}, cut = {freeze:true, cutReturn:true};

// Resolve a motor race independently for every possible tie-breaking start.
function pick(times, start) {
  const min = Math.min(...times);
  for (let i=0; i<3; i++) {
    const j = (start+i)%3;
    if (times[j] === min && min < quiet) return j;
  }
  return null;
}
function step(state, side=1, flags={}, flip=false) {
  const next = state.brain.next;
  const r = L.step(state, side, domain, flags, flip);
  detail.actions++;
  if (r.idle || r.j == null || Math.min(...r.motor.latency) >= quiet) detail.idle++;
  assert.equal(detail.idle, 0);
  assert.equal(r.j, pick(r.motor.latency, next));
  assert.equal(r.j, r.motor.winner);
  assert.equal(r.at+1, state.world.t);
  return r;
}

// Compare entire states, ignoring only the graft and, AFTER an uncut
// revisit, its local error trace. This includes next, ages, loads and queue.
function sameExcept(a, b, j, allowTrace=false) {
  const normalized = s => ({...s, brain:{...s.brain, sites:s.brain.sites.map((v,k) =>
    k !== j ? v : {...v, w:null, trace:allowTrace ? null : v.trace})}});
  eq(normalized(a), normalized(b));
}
function commonRow(r) {
  return [r.at,r.j,r.x,r.id,r.y,r.motor,r.energy,r.reward];
}
function weights(s) { return s.brain.sites.map(v => v.w.slice()); }

// Both paths receive no further feedback to the motor system for six steps.
// Compare pre-choice state only until the first divergence, not afterwards.
function future(pair, j, severed) {
  let first = null;
  for (let i=0; i<6; i++) {
    const [a,b] = pair;
    if (!first) sameExcept(a,b,j,!severed);
    const traceDiff = a.brain.sites[j].trace !== b.brain.sites[j].trace;
    const left = step(a,1,cut), right = step(b,1,cut);
    if (first) continue;
    if (left.j === right.j) {
      eq([left.at,left.x,left.id,left.y,left.energy,left.reward],
         [right.at,right.x,right.id,right.y,right.energy,right.reward]);
      if (severed) eq(left.motor,right.motor);
    } else {
      const x = left.motor.latency, y = right.motor.latency;
      if (!severed) {
        assert(traceDiff, 'first divergence without a change in local trace');
        for (let k=0; k<3; k++) assert.equal(x[k] !== y[k], k === j);
      }
      const strict = v => v.filter(n => n === Math.min(...v)).length === 1;
      first = {i, unique:strict(x) && strict(y),
        robust:[0,1,2].every(n => pick(x,n) !== pick(y,n))};
    }
  }
  return first;
}

function checkBackground(donors, bg, j) {
  detail.pairs++;
  const pair = donors.map(d => {
    const s = structuredClone(donors[bg]);
    s.brain.sites[j].w = d.brain.sites[j].w.slice();
    sameExcept(s,donors[bg],j);
    return s;
  });
  const initial = pair.map(weights);
  for (const k of [0,1]) eq(initial[k][j],donors[k].brain.sites[j].w);
  assert.notDeepStrictEqual(initial[0][j],initial[1][j]);
  const before = [];
  for (let n=1; n<=12; n++) {
    sameExcept(...pair,j);
    const selected = O.race(pair[0].brain,pair[0].world.energy).j;
    // Fork immediately BEFORE the natural revisit; no forced action.
    const control = selected === j ? structuredClone(pair) : null;
    const rows = pair.map(s => step(s,1,frozen));
    const [a,b] = rows;
    assert.equal(a.j,selected);
    eq(commonRow(a),commonRow(b));
    before.push([a.at,a.j,a.x,a.id,a.y]);
    if (!control) {
      eq(a,b);
      continue;
    }
    detail.revisited++;
    const off = control.map(s => step(s,1,cut));
    for (const k of [0,1]) {
      eq(commonRow(rows[k]),commonRow(off[k]));
      eq(rows[k].out,off[k].out);
      assert.equal(rows[k].p,off[k].p);
    }
    const diff = future(pair,j,false);
    const leak = future(control,j,true) !== null;
    detail.cutPairs++;
    detail.cutLeaks += +leak;
    eq(pair.map(weights),initial);
    eq(control.map(weights),initial);
    return {before, energy:a.energy, up:a.p < b.p, diff, leak};
  }
  eq(pair.map(weights),initial);
  return null;
}

function auditPoint(base, c) {
  c.tested++;
  const donors = [structuredClone(base),structuredClone(base)];
  const a = step(donors[0]), b = step(donors[1],1,{},true);
  eq([a.at,a.j,a.x,a.id,a.energy,a.motor,a.out,a.p],
     [b.at,b.j,b.x,b.id,b.energy,b.motor,b.out,b.p]);
  assert.equal(a.y,1-b.y);
  if (a.y === 1) donors.reverse(); // index by feedback, not flip flag
  const pairs = [0,1].map(bg => checkBackground(donors,bg,a.j));
  const [x,y] = pairs;
  // Between backgrounds the pending payments and energy may differ.
  // The study requires the same sequence through the same natural revisit.
  if (!x || !y || x.before.length !== y.before.length ||
      x.before.some((r,i) => r[1] !== y.before[i][1])) return;
  eq(x.before,y.before); // same clock + site implies identical sense and target
  c.matched++;
  detail.matchedEnergyUnequal += +(x.energy !== y.energy);
  c.leak += +(x.leak || y.leak);
  if (!pairs.every(p => p.up)) return;
  c.shifted++;
  if (!pairs.every(p => p.diff)) return;
  c.effect++;
  const unique = pairs.every(p => p.diff.unique);
  c.unique += +unique;
  c.immediate += +pairs.every(p => p.diff.i === 0);
  detail.tiedEffects += +!unique;
  detail.robustToAllStarts += +pairs.every(p => p.diff.robust);
  const key = pairs.map(p => p.diff.i+1).join('/');
  detail.firstDifferences[key] = (detail.firstDifferences[key] || 0)+1;
}

const total = {...counts(), uniqueSeeds:0, effectSeeds:0, seeds:0};
for (let seed=13101; seed<=13132; seed++) {
  const a = L.create(seed), b = structuredClone(a), c = counts();
  for (let t=0; t<72; t++) eq(step(a,0),step(b,1));
  eq(a,b);
  for (let at=73; at<=366; at++) {
    try {
      assert.equal(b.world.t,at-1);
      auditPoint(b,c);
      step(b); // only the undisturbed B branch advances the source clock
    } catch (e) { throw new Error(`seed=${seed}, step=${at}`,{cause:e}); }
  }
  const saved = json(`trial/${seed}.json`);
  assert.equal(saved.seed,seed);
  assert.equal(c.tested,294);
  eq(c,saved.fork.c,`seed ${seed}`);
  for (const k of Object.keys(c)) total[k] += c[k];
  total.seeds++;
  total.uniqueSeeds += +(c.unique > 0);
  total.effectSeeds += +(c.effect > 0);
}
eq(total,expected);
assert.equal(total.tested,9408);
assert.equal(detail.pairs,2*total.tested);
assert.equal(detail.cutLeaks,0);
console.log('PASS 13101..13132: per-seed and aggregate',total);
console.log('Controls and motor races (first difference: background 0/1, one-based)',detail);
