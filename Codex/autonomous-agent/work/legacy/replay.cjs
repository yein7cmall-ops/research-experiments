'use strict';
// Zero-dependency replication. Run with node replay.cjs.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const model = require('./legacy.js');
const original = require('./reference.json');
const price = 0.07;
const ref = model.comparisonSummary(49,24);
const stream = model.streamSummary(25,24);
const reproduction = {
  tests:model.summarize(24).results, stream:stream.phases, switches:stream.changes,
  experiment:ref.overall, changes:ref.switches
};
assert.deepStrictEqual(reproduction,original,'Original three-batch tables changed');
const stages = ['start','shift','return','all'];
const totals = () => ({miss:0, probes:0});
const add = (to, x) => { for (const k of Object.keys(x)) to[k] = (to[k]||0)+x[k]; };
const diff = (a,b) => ({miss:a.miss-b.miss, probes:a.probes-b.probes});
const loss = a => a.miss + price*a.probes;
const score = (plan,w) => {
  const d = model.decide(plan,w.read);
  return {miss:Number(!w.attempt(d.shot)), probes:d.count};
};
const label = p => [p.first,p.op,p.second,p.band].join('/');
const byStage = f => Object.fromEntries(stages.map(s=>[s,f()]));
const group = byStage(()=>({}));
const seeds = [];
// Diagnostic data only. No replayed decisions receive these samples.
const checkN = 2048, checkStart=12000;
const independentCheck = {
  from:checkStart, through:checkStart+checkN-1, n:checkN*ref.count,
  selected:totals(), bestObserved:totals(), fixedGate:totals(), robust:totals()
};
for(const {seed,evidence,totals:known} of ref.runs){
  const o = model.alternatives(seed,price);
  const live = model.liveComparison(o), monitor = model.monitor(o.initial,o.robust);
  const pool = [o.initial,...evidence.rivals.map(r=>r.plan)];
  const poolScores = pool.map(totals);
  const keys = ['live','fixedGate','monitor','plain','early','final','lateBackup'];
  const m = byStage(()=>Object.fromEntries(keys.map(k=>[k,totals()])));
  const {alert,finished,selected} = evidence;
  assert(alert && finished> alert && finished<960);
  // Events use 1-based end-of-turn timestamps. A switch is applied next turn.
  for(let t=1;t<=960;t++){
    const stage = t<=240?'start':t<=720?'shift':'return';
    const w = model.makeWorld(seed,2999+t,stage==='shift'?'independent':'shared');
    const r = live.step(w);
    const row = {
      live:{miss:Number(r.failure),probes:r.probes},
      fixedGate:score(o.fixedGate,w), monitor:score(monitor.plan,w),
      plain:score(t>finished?selected:o.initial,w),
      early:score(t>alert?selected:o.initial,w),
      final:score(selected,w),
      lateBackup:score(t>finished?o.robust:o.initial,w)
    };
    assert.equal(row.plain.miss,row.live.miss);
    assert.equal(row.plain.probes+r.extra,row.live.probes);
    assert(r.extra===0 || (t>alert && t<=finished && r.extra===1));
    monitor.observe(row.monitor.miss);
    for(const k of keys)for(const part of [stage,'all'])add(m[part][k],row[k]);
    if(stage==='shift')pool.forEach((p,k)=>add(poolScores[k],score(p,w)));
  }
  assert.deepStrictEqual(live.report(),evidence);
  const row = {seed,alert,finished,switched:evidence.switched,monitorChange:monitor.changeAfter,
    initial:label(o.initial), selected:label(selected), backup:label(o.robust),
    fixedGate:label(o.fixedGate), fixedInPool:pool.some(p=>label(p)===label(o.fixedGate)),
    endpointDiffInPool:pool.some(p=>Math.abs(p.first-p.second)===4&&p.op==='−'),
    selectedEndpoints:Math.abs(selected.first-selected.second)===4};
  const bestIndex = poolScores.reduce((k,x,i)=>loss(x)<loss(poolScores[k])?i:k,0);
  row.bestObserved = label(pool[bestIndex]);
  const diagnostic = {selected,bestObserved:pool[bestIndex],fixedGate:o.fixedGate,robust:o.robust};
  row.holdout=Object.fromEntries(Object.keys(diagnostic).map(k=>[k,totals()]));
  for(let i=0;i<checkN;i++){
    const w = model.makeWorld(seed,checkStart+i,'independent');
    for(const [k,p] of Object.entries(diagnostic)) add(row.holdout[k],score(p,w));
  }
  for(const [k,v] of Object.entries(row.holdout))add(independentCheck[k],v);
  for(const s of stages){
    const v = m[s];
    for(const k of ['live','fixedGate','monitor']){
      for(const field of ['miss','probes'])assert.equal(v[k][field],known[s][k][field]);
    }
    const decomp = {
      liveMinusMonitor:diff(v.live,v.monitor), liveMinusFixed:diff(v.live,v.fixedGate),
      extra:diff(v.live,v.plain), waitAfterAlert:diff(v.plain,v.early),
      selectionVsMonitor:diff(v.early,v.monitor), beforeAlert:diff(v.early,v.final),
      finalVsFixed:diff(v.final,v.fixedGate), waitIfBackup:diff(v.lateBackup,v.monitor),
      selectionAfterWait:diff(v.plain,v.lateBackup)
    };
    if(s==='shift'){
      decomp.finalVsBestObserved=diff(v.final,poolScores[bestIndex]);
      decomp.bestObservedVsFixed=diff(poolScores[bestIndex],v.fixedGate);
    }
    for(const k of ['miss','probes']){
      const d = name=>decomp[name][k];
      assert.equal(d('extra'),k==='probes'?known[s].live.extra:0);
      assert.equal(d('liveMinusMonitor'),d('extra')+d('waitAfterAlert')+d('selectionVsMonitor'));
      assert.equal(d('liveMinusMonitor'),d('extra')+d('waitIfBackup')+d('selectionAfterWait'));
      assert.equal(d('liveMinusFixed'),d('extra')+d('waitAfterAlert')+d('beforeAlert')+d('finalVsFixed'));
      if(s==='shift')assert.equal(d('finalVsFixed'),d('finalVsBestObserved')+d('bestObservedVsFixed'));
    }
    for(const [k,x] of Object.entries(decomp)) add(group[s][k]??=totals(),x);
    if(s==='shift'||s==='all')row[s]=decomp;
  }
  seeds.push(row);
}
const out = {
  sourceSHA256:crypto.createHash('sha256').update(fs.readFileSync(path.join(__dirname,'legacy.js'))).digest('hex'),
  identicalToArchivedTables:true,firstSeed:49,lastSeed:72,price,
  stageTurns:{start:[1,240],shift:[241,720],return:[721,960]},
  overall:ref.overall, switches:ref.switches,
  earlyAlertSeeds:seeds.filter(r=>r.alert<=240).map(r=>r.seed),
  missingFixedPlan:seeds.filter(r=>!r.fixedInPool).length,
  endpointDiffInPool:seeds.filter(r=>r.endpointDiffInPool).length,
  selectedEndpoints:seeds.filter(r=>r.selectedEndpoints).length,
  decomposition:group, independentCheck, seeds
};
fs.writeFileSync(path.join(__dirname,'replay.json'), JSON.stringify(out)+'\n');
console.table(out.overall.shift);
console.table(out.decomposition.shift);
console.log('Three-batch tables match. Early alerts',out.earlyAlertSeeds,'Fixed outside pool',out.missingFixedPlan);
for(const k of ['selected','bestObserved','fixedGate','robust']){
  console.log('Static holdout',k,independentCheck[k],'loss',loss(independentCheck[k])/independentCheck.n);
}
