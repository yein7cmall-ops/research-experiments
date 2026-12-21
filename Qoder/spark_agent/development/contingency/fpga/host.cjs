'use strict';
// Offline only. No controller dependency on the prepare path.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const W = require('../bench.cjs');
const second = require('../second.cjs');
const {first, n} = require('../study_plan.json');
const PAGE = 128, PACKET = 561, STEP = 6;

function schedule(seed) {
  const a = W.build(seed), b = W.build(seed + 300000, second);
  const segment = (w, live, start, length, tape = '', probe = false) =>
    ({w, live, start, length, tape, probe});
  const prefix = segment(a, a.original, 0, 512);
  const half = [prefix, segment(a, a.other, 512, 512)];
  const cold = segment(b, b.original, 1024, 512);
  const full = [...half, cold, segment(b, b.other, 1536, 512)];
  const replay = (tape, probe) => [prefix, segment(a, a.original, 512, 256, tape, probe)];
  const runs = {
    main: full, flat: full, noGoal: full,
    alt0: [segment(a, a.other, 0, 640)],
    alt1: [...half, segment(b, b.other, 1024, 640)], fresh: [cold],
    replayOld: replay('write', false), replaySame: replay('read', false),
    replayLive: replay('', true), replayTape: replay('read', true)
  };
  let index = 0;
  const blocks = Object.entries(runs).flatMap(([name, parts]) => parts.map((part, i) => {
    const base = index;
    index += part.length;
    return {...part, name, base, reset: i === 0,
      mode: name === 'flat' || name === 'noGoal' ? name : ''};
  }));
  return {seed, blocks, steps: index};
}

function source(seed, block, i) {
  const q = W.sources(seed, block.start + i);
  if (block.probe) q.random.motor = q.probe;
  return q;
}

function prepare({seed, blocks, steps}) {
  const out = Buffer.alloc(steps / PAGE * PACKET);
  for (const b of blocks) for (let j = 0; j < b.length; j += PAGE) {
    const k = (b.base + j) / PAGE * PACKET;
    out[k] = +(b.reset && !j) | (b.mode === 'flat') << 1 | (b.mode === 'noGoal') << 2 |
      b.live << 3 | (b.tape === 'read') << 5 | (b.tape === 'write') << 6 |
      (b.tape ? (j / PAGE) << 7 : 0);
    out.set(b.w.outcomes.flat(), k + 1);
    for (let i = 0; i < PAGE; i++) {
      const {ports: p, random: r, ghost, flicker} = source(seed, b, j + i);
      const word = p[0] | p[1] << 2 | p[2] << 4 | r.slot << 6 | r.tie << 8 | r.roam << 10 |
        (r.jitter[0]+3) << 11 | (r.jitter[1]+3) << 14 | (r.jitter[2]+3) << 17 |
        r.offset << 20 | r.motor << 24 | ghost << 28;
      out.writeUInt32LE(word >>> 0, k + 33 + 4*i);
      out[k + 545 + (i >> 3)] |= flicker << (i & 7);
    }
  }
  return out;
}

// Each reset starts from birth, including every checkpoint prefix. Only the
// environment reads the retained moves; observe always learns the actor move.
function reference({seed, blocks, steps}) {
  const B = require('../agent.cjs');
  const bytes = Buffer.alloc(steps * STEP), old = [];
  let s;
  for (const b of blocks) {
    if (b.reset) { s = B.birth(); s.t = b.start; }
    assert.equal(s.t, b.start);
    for (let i = 0; i < b.length; i++) {
      const q = source(seed, b, i), e = B.choose(s, q.ports, q.random, b.mode);
      const p = s.panels[e.id], g = e.goal, tries = g ? g.tries + 1 : 0;
      const flip = tries === 1 ? B.pursue(p, {...g, bits: g.bits ^ (g.mask & -g.mask)},
        q.random.offset, b.mode) : 0;
      if (b.tape === 'write') old[i] = e.move;
      const env = b.tape === 'read' ? {...e, move: old[i]} : e;
      const y = W.emit(b.w, b.live, env, q);
      B.observe(s, y, b.mode);
      bytes.set([e.id | e.move << 2 | tries << 6, y, g?.mask ?? 0, g?.bits ?? 0,
        p.gain + 48, flip], (b.base + i) * STEP);
    }
  }
  return bytes;
}

function decode(data, index) {
  const k = index * STEP, x = data[k];
  return {id: x & 3, move: (x >> 2) & 15, tries: x >> 6, y: data[k+1],
    mask: data[k+2], bits: data[k+3], gain: data[k+4]-48, flip: data[k+5]};
}

function compare(plan, data, expected, result) {
  for (const b of plan.blocks) {
    const stats = result.branches[b.name] ??= {steps: 0, mismatches: 0};
    for (let i = 0; i < b.length; i++) {
      stats.steps++;
      const index = b.base+i, offset = index*STEP;
      if (data.compare(expected, offset, offset+STEP, offset, offset+STEP) === 0) continue;
      stats.mismatches++;
      const want = decode(expected, index), got = decode(data, index);
      const fields = Object.keys(want).filter(k => want[k] !== got[k]);
      result.differences.push({branch: b.name, t: b.start+i, index, offset, fields, expected: want, actual: got});
    }
  }
}

// Rebuild trial's 10-byte records and station statistics from verified file
// fields. Retry history belongs to a port and survives stage boundaries.
function stage(seed, b, data, used, trace) {
  const station = () => ({plans:0, first:0, alternative:0, masked:0, flipped:0,
    retry:0, changed:0, met:0, abandon:0, feasible:0, impossible:0});
  const real = station(), ghost = station(), raw = Buffer.alloc(b.length*10);
  let early=0, initial=0, tail=0, free=0, eligible=0;
  for (let i=0; i<b.length; i++) {
    const q = source(seed, b, i), e = decode(data, b.base+i);
    const {id, move, tries, y, mask, bits, gain, flip} = e;
    const live = +(id === b.live), z = live ? real : ghost;
    if (i < 32) early += live;
    if (i < 128) initial += live;
    if (i >= b.length-128) {
      tail += live;
      if (!q.random.roam) { free += live; eligible++; }
    }
    let alternative=0, masked=0, flipped=0;
    if (tries) {
      const met = (y & mask) === bits;
      if (tries === 1) {
        used[id] = 0;
        const hit = m => +((W.emit(b.w, b.live, {id, move:m}, q) & mask) === bits);
        for (let m=0; m<16; m++) alternative += hit(m);
        masked = hit(q.random.motor); flipped = hit(flip);
        z.plans++; z.first += +met; z.alternative += alternative/16;
        z.masked += masked; z.flipped += flipped;
        if (alternative) z.feasible++; else z.impossible++;
      } else {
        z.retry++; z.changed += +!(used[id] & (1 << move));
      }
      used[id] |= 1 << move;
      if (met) z.met++; else if (tries === 3) z.abandon++;
    }
    if (trace) raw.set([id | move << 2 | q.random.roam << 6, y, mask, bits, tries,
      alternative, masked | flipped << 1, gain+48, q.ghost | q.flicker << 4, q.random.motor], i*10);
  }
  const stats = {live:b.live, early:early/32, initial:initial/128, tail:tail/128,
    free:eligible ? free/eligible : null, real, ghost};
  if (trace) stats.raw = raw.toString('base64');
  return stats;
}

function reconstruct({seed, blocks}, data, row) {
  const parts = name => blocks.filter(b => b.name === name);
  const last = name => parts(name).at(-1);
  const stages = name => {
    const used = [];
    return parts(name).map(b => stage(seed, b, data, used, name === 'main'));
  };
  const main = stages('main'), flat = stages('flat'), without = stages('noGoal');
  const share = (b, start, count) => {
    let hits = 0;
    for (let i=0; i<count; i++) hits += +(decode(data, b.base+start+i).id === b.live);
    return hits/count;
  };
  main.forEach((s, i) => {
    Object.assign(row.stages[i], s, {flat:flat[i].tail, flatFree:flat[i].free, noGoal:without[i].tail});
    if (!(i%2)) row.stages[i].altHistory = share(last('alt'+(i/2)), 512, 32);
  });
  Object.assign(row.fresh, stages('fresh')[0]);
  const old = last('replayOld'), same = last('replaySame');
  const live = last('replayLive'), tape = last('replayTape');
  const slice = b => data.subarray(b.base*STEP, (b.base+b.length)*STEP);
  let changedObservations = 0;
  for (let i=0; i<256; i++) {
    const a = decode(data, live.base+i), b = decode(data, tape.base+i);
    if (a.id===b.id && a.move===b.move && a.y!==b.y) changedObservations++;
  }
  row.playback = {equivalent:slice(old).equals(slice(same)), on:share(live,128,128),
    off:share(tape,128,128), changedObservations};
  return row;
}

function audit(plan, data, batch, result) {
  const {seed} = plan, start = first[batch], index = seed-start;
  const study = require('../study_results.json');
  const file = path.resolve(__dirname, '..', `records_${start}.json.gz`);
  const bytes = require('node:zlib').gunzipSync(fs.readFileSync(file));
  assert.equal(require('../../archive.cjs').hash(bytes), study.shards[batch].rawSHA, 'archive digest');
  const rows = JSON.parse(bytes);
  assert.equal(rows.length, n);
  rows.forEach((r,i) => assert.equal(r.seed, start+i));
  // Hidden weights and state hashes are not on the wire. Recompute them with
  // trial, never infer that they were measured or fill missing file fields.
  const cpu = require('../trial.cjs').life(seed, index === 0);
  const row = reconstruct(plan, data, cpu);
  row.stages.forEach((s,i) => {
    const a = Buffer.from(s.raw,'base64'), b = Buffer.from(rows[index].stages[i].raw,'base64');
    for (let j=0; j<a.length; j++) if (a[j] !== b[j]) {
      result.differences.push({branch:'records', stage:i, step:Math.floor(j/10), byte:j%10,
        expected:b[j], actual:a[j]});
    }
  });
  if (result.differences.length) return;
  assert.deepStrictEqual(row, rows[index]);
  rows[index] = row;
  const summary = require('../score.cjs').score(rows);
  assert.deepStrictEqual(summary, study.summaries[batch]);
  result.recordsMatch = true;
  result.stages = row.stages.map(({raw,start,end,flatEnd,...stats}) => stats);
  result.playback = row.playback;
  result.transfer = {zero:row.zero, fresh:row.fresh};
  result.score = {batchStart:start, fileSeeds:1, archivedSeeds:n-1, modelSource:'CPU trial',
    matchesArchive:true, summary};
  result.ok = true;
}

module.exports={schedule,prepare,reference,decode,compare,reconstruct};
if(require.main!==module)return;
const [cmd, text, file, ...extra] = process.argv.slice(2);
const seed = Number(text), batch = first.findIndex(start => seed>=start && seed<start+n);
const result = {ok:false, seed, branches:{}, differences:[]};
try {
  if (!['prepare','golden','check'].includes(cmd) || extra.length ||
      (cmd === 'check' ? !file : file !== undefined))
    throw Error('Usage: node host.cjs prepare|golden <seed> OR check <seed> <file>');
  if (!/^\d+$/.test(text) || batch<0) throw Error('Seed outside study cohorts');
  const plan = schedule(seed);
  if (cmd === 'prepare') process.stdout.write(prepare(plan));
  else if (cmd === 'golden') process.stdout.write(reference(plan));
  else {
    const data = fs.readFileSync(path.resolve(file));
    Object.assign(result, {steps:plan.steps, packets:plan.steps/PAGE, bytes:data.length});
    if (data.length !== plan.steps*STEP) {
      result.differences.push({field:'length', expected:plan.steps*STEP, actual:data.length});
    } else {
      compare(plan, data, reference(plan), result);
      if (!result.differences.length) audit(plan, data, batch, result);
    }
  }
} catch (err) {
  if (cmd === 'check') result.error = err.message;
  else { console.error(err.message); process.exitCode = 1; }
}
if (cmd === 'check') {
  console.log(JSON.stringify(result));
  if (!result.ok) process.exitCode = 1;
}
