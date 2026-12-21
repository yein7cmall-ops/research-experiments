'use strict';
// node controls.cjs. All policies are called with a capability for one car only.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const M = require('../legacy/legacy.js');
const cfg = {firstSeed:73,lastSeed:104,steps:960,price:0.07,shuffles:32,
  baseline:'live', bootstrap:10000, bootstrapSeed:61216, compareRounds:12};
const methods=['initial','passive','fixedGate','waste','live','random','nowOnly','both'];
const stages=['all','start','shift','return'];
const fields=['n','miss','probes','extra','changes','saved','harmed'];
function rng(s) {
  return () => {s=(Math.imul(s,1664525)+1013904223)>>>0;return s/4294967296;};
}
function shuffled(items, next) {
  const out=items.slice();
  for(let i=out.length-1;i>0;--i) {
    const j=Math.floor(next()*(i+1)); [out[i],out[j]]=[out[j],out[i]];
  }
  return out;
}
function makeSequence(rivals, initial, next) {
  const seq = Array.from({length:rivals.length*cfg.compareRounds},(_,i)=>i%rivals.length);
  if(!next) return seq;
  // Some rivals reuse both readings. Keep free slots free and paid slots paid.
  const paid = k => rivals[k].plan.second!==initial.second;
  const p=shuffled(seq.filter(paid),next), f=shuffled(seq.filter(k=>!paid(k)),next);
  const randomSeq = seq.map(k=>paid(k)?p.pop():f.pop());
  assert.deepEqual([...randomSeq].sort(),[...seq].sort());
  return randomSeq;
}
function challenger(options, type, next) {
  const start=options.initial;
  const rivals=options.candidates.filter(p=>p!==start && p.kind==='pair' &&
    p.first===start.first && p.band===start.band).map(plan=>({plan,score:0}));
  const sequence=makeSequence(rivals,start,next);
  const current=type==='both'||type==='nowOnly';
  const future=type==='both'||type==='live'||type==='random';
  let plan=start,alert=null,finish=null,turn=0,cursor=0;
  const recent=[];
  function step({read,attempt}) {
    turn++;
    const main=M.decide(plan,read);
    let rival,alt,shot=main.shot,extra=0;
    if(alert!==null && finish===null && main.count===2) {
      rival=rivals[sequence[cursor++]];
      alt=M.decide(rival.plan,read);
      extra=Number(rival.plan.second!==plan.second);
      // The current car's success is unknown here. Use the rival's PREVIOUS record.
      if(current && extra && rival.score>0) shot=alt.shot;
    }
    const failure=!attempt(shot), changed=Number(shot!==main.shot);
    // Exactly one of two shots works. Reconstruct the baseline label AFTER acting.
    const label=failure?3-shot:shot;
    if(alert===null) {
      recent.push(Number(failure));
      if(recent.length>24) recent.shift();
      if(rivals.length && recent.reduce((a,b)=>a+b,0)>=3) alert=turn;
    } else if(rival) {
      rival.score+=Number(main.shot!==label)-Number(alt.shot!==label);
      if(cursor===sequence.length) {
        const best=rivals.reduce((a,b)=>a.score>=b.score?a:b);
        if(future && best.score>=2) plan=best.plan;
        finish=turn;
      }
    }
    return {failure,extra,probes:main.count+extra,changes:changed,
      saved:changed*Number(!failure),harmed:changed*Number(failure)};
  }
  return {step,report:()=>({alert,finish,switched:plan!==start,comparisons:cursor,
    selected:[plan.first,plan.op,plan.second]})};
}
function baseline(options, kind) {
  const monitor=kind==='passive'?M.monitor(options.initial,options.robust):null;
  return {step:({read,attempt})=>{
    const d=M.decide(monitor?monitor.plan:options[kind],read);
    const failure=!attempt(d.shot);
    if(monitor) monitor.observe(failure);
    return {failure,extra:0,probes:d.count};
  },report:()=>({switchAfter:monitor?.changeAfter??null})};
}
function runOne(world, agent) {
  const reads=new Map();
  let committed=false,shot,ok;
  const read=i=>{
    assert(!committed && Number.isInteger(i) && i>=0 && i<5);
    if(!reads.has(i)) reads.set(i,world.read(i));
    return reads.get(i);
  };
  const attempt=a=>{
    assert(!committed && (a===1||a===2));
    committed=true;shot=a;ok=world.attempt(a);return ok;
  };
  const result=agent.step(Object.freeze({read,attempt}));
  assert(committed && result.failure===!ok && result.probes===reads.size && reads.size<=3);
  return {...result,shot,access:[...reads.keys()].join(',')};
}
function table(keys) {return Object.fromEntries(keys.map(k=>[k,
  Object.fromEntries(stages.map(s=>[s,Object.fromEntries(fields.map(f=>[f,0]))]))]));}
function add(row,out) {
  row.n++;row.miss+=Number(out.failure);
  for(const f of fields.slice(2)) row[f]+=out[f]||0;
}
function combine(rows,scale=1) {
  return Object.fromEntries(stages.map(s=>[s,Object.fromEntries(fields.map(f=>[f,
    rows.reduce((a,x)=>a+x[s][f],0)*scale]))]));
}
function trial(seed) {
  const options=M.alternatives(seed,cfg.price);
  const reference=M.liveComparison(options);
  const policies={};
  for(const k of ['initial','passive','fixedGate']) policies[k]=baseline(options,k);
  for(const k of ['live','waste','nowOnly','both']) policies[k]=challenger(options,k);
  const randKeys=Array.from({length:cfg.shuffles},(_,j)=>'random'+j);
  randKeys.forEach((key,j)=>{
    policies[key]=challenger(options,'random',rng((Math.imul(seed,419471)+Math.imul(j+1,113813))>>>0));
  });
  const keys=Object.keys(policies);
  const sums=table(keys);
  for(let t=0;t<cfg.steps;t++) {
    const stage=t<240?'start':t<720?'shift':'return';
    const world=M.makeWorld(seed,3000+t,stage==='shift'?'independent':'shared');
    const test=runOne(world,reference);
    for(const k of keys) {
      const out=runOne(world,policies[k]);
      if(k==='live') {
        for(const f of ['shot','access','failure','probes','extra']) assert.equal(out[f],test[f]);
      }
      if(k==='both') assert.equal(out.access,test.access);
      if(k==='nowOnly' && test.extra) assert.equal(out.access,test.access);
      if(!['initial','passive','fixedGate'].includes(k)) {
        assert.equal(out.probes,test.probes);assert.equal(out.extra,test.extra);
      }
      add(sums[k].all,out);add(sums[k][stage],out);
    }
  }
  const info=Object.fromEntries(keys.map(k=>[k,policies[k].report()]));
  for(const k of ['both','waste','nowOnly',...randKeys]) {
    assert.equal(info[k].alert,info.live.alert);assert.equal(info[k].finish,info.live.finish);
  }
  assert.deepEqual(info.both.selected,info.live.selected);
  for(const s of stages) {
    for(const [a,b] of [['live','both'],['waste','nowOnly']]) {
      assert.equal(sums[a][s].miss-sums[b][s].miss,sums[b][s].saved-sums[b][s].harmed);
    }
    assert.equal(sums.initial[s].miss,sums.waste[s].miss);
    assert.equal(sums.initial[s].probes+sums.waste[s].extra,sums.waste[s].probes);
  }
  const random=randKeys.map(k=>({report:info[k],all:sums[k].all,shift:sums[k].shift}));
  sums.random=combine(randKeys.map(k=>sums[k]),1/cfg.shuffles);
  for(const k of randKeys) {delete sums[k];delete info[k];}
  return {seed,sums,info,random};
}
const loss=r=>(r.miss+cfg.price*r.probes)/r.n;
function delta(rows,method,base,stage) {
  const diffs=rows.map(r=>loss(r.sums[method][stage])-loss(r.sums[base][stage]));
  const next=rng(cfg.bootstrapSeed);
  const boot=Array.from({length:cfg.bootstrap},()=>{
    let sum=0;
    for(let j=0;j<diffs.length;j++) sum+=diffs[Math.floor(next()*diffs.length)];
    return sum/diffs.length;
  }).sort((a,b)=>a-b);
  return {method,base,stage,mean:diffs.reduce((a,b)=>a+b,0)/diffs.length,
    ci95:[boot[Math.floor(boot.length*.025)],boot[Math.ceil(boot.length*.975)-1]]};
}
const rows=Array.from({length:cfg.lastSeed-cfg.firstSeed+1},(_,i)=>trial(i+cfg.firstSeed));
const overall={};
for(const m of methods) {
  overall[m]=combine(rows.map(r=>r.sums[m]));
  for(const s of stages) {
    const a=overall[m][s];
    a.error=a.miss/a.n;a.loss=loss(a);
  }
}
const paired=['all','shift'].flatMap(s=>['initial','passive','fixedGate','random','both','waste']
  .map(m=>delta(rows,m,'live',s)).concat(delta(rows,'nowOnly','waste',s),
    delta(rows,'both','passive',s),delta(rows,'both','fixedGate',s),
    delta(rows,'nowOnly','initial',s)));
const checks={legacyMatchedSteps:rows.length*cfg.steps, oneSubmissionPerCar:true,
  noPostSubmissionRead:true, sameBudgetEachStep:true, bothSameAccessAsLive:true,
  sameAlertsAndCompletion:true, costOnlyIdentity:true, currentActionIdentity:true};
const value={cfg,checks,overall,paired,rows};
fs.writeFileSync(path.join(__dirname,'controls.json'),JSON.stringify(value)+'\n','utf8');
for(const s of ['all','shift']) {
  console.log(s);console.table(Object.fromEntries(methods.map(k=>[k,overall[k][s]])));
}
console.log(paired);
