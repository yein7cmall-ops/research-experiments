'use strict';
const A=require('./archive.cjs'),P=require('./plastic'),T=require('./transfer'),assert=require('node:assert/strict');
const plan={seeds:[28001,28256],regimes:['same','shift','mixed','sameNoisy','novelPair'],arms:['fixed','direct','cautious','oneLayer','sham'],
 test:'Follow-up after the universal rollback safeguard failed on distribution shift. No post hoc edits to earlier tests. Require three compatible observations to enable gain transfer, withdraw at first conflict. Replay only paid examples, count internal operations. 32 training episodes of 16, 12 holdout episodes of 8 for each regime, disjoint input combinations. SameNoisy: 1/8 label noise. novelPair: product of unrelated inputs. Sham rotates learned gains, no outcome feedback during evaluation to gains.',
 gates:'Specific: cautious beats fixed and rotated sham Brier by >.01 in same regime and majority of seeds. Transfer: harm versus fixed <=.01 separately in shift, mixed, noisy and novelPair. Nested: additional benefit over oneLayer >.01. No claims of general RSI.'};
function rng(seed){let z=seed;return n=>{z^=z<<13;z^=z>>>17;z^=z<<5;return Math.floor((z>>>0)*n/4294967296);};}
const states=Array.from({length:64},(_,x)=>Array.from({length:6},(_,i)=>(x>>i)&1?1:-1));
function shuffle(xs,r){const a=xs.slice();for(let i=a.length-1;i;i--){const k=r(i+1);[a[k],a[i]]=[a[i],a[k]];}return a;}
function one(seed){const r=rng(seed*31337),idx=r(6),other=(idx+1+r(5))%6,third=(other+1)%6===idx?(other+2)%6:(other+1)%6;
 const inputs=shuffle(states,r);const episode=(regime,training=false)=>{
  const bit=regime==='shift'?other:regime==='mixed'?r(6):idx;const sign=r(2)?1:-1;
  return shuffle(training?inputs.slice(0,32):inputs.slice(32),r).slice(0,training?16:8).map(x=>({x,y:Number((regime==='novelPair'?x[other]*x[third]:x[bit])*sign*(regime==='sameNoisy'&&r(8)===0?-1:1)>0)}));
 };
 const train=Array.from({length:32},()=>episode('same',true)),tests=plan.regimes.map(k=>Array.from({length:12},()=>episode(k)));
 const out={seed};for(const a of plan.arms){
  const meta=P.init();for(const events of train){const state=P.fresh();for(const {x,y} of events)P.update(meta,state,x,y,a==='oneLayer'?'adaptive':'nested');}
  if(a==='sham')meta.gain.push(meta.gain.shift());
  const before=structuredClone(meta);
  out[a]=tests.map(group=>{
    const list=group.map(episode=>{const s=T.fresh();let b=0;for(const {x,y} of episode){const f=T.report(s,x);assert.equal(f.p,T.update(meta,s,x,y,['fixed','direct'].includes(a)?a:'cautious'));b+=(f.p-y)**2;}return [b/8,s.work];});
    return [A.mean(list.map(x=>x[0])),A.mean(list.map(x=>x[1]))];
  });assert.deepEqual(before,meta);
 }return out;
}
if(!A.plan('transfer_test',['transfer_test.cjs','transfer.js','plastic.js','../neuro/circuit.js'],plan))process.exit(0);
const rows=Array.from({length:256},(_,i)=>one(28001+i));
const summary=plan.regimes.map((regime,i)=>({regime,...Object.fromEntries(plan.arms.map(arm=>[arm,A.mean(rows.map(r=>r[arm][i][0]))])),work:A.mean(rows.map(r=>r.cautious[i][1])),vsFixed:A.paired(rows.map(r=>r.fixed[i][0]-r.cautious[i][0])),vsSham:A.paired(rows.map(r=>r.sham[i][0]-r.cautious[i][0]))}));
const first=summary[0],ok=v=>v.mean>.01&&v.up>v.down;
const gates={specific:ok(first.vsFixed)&&ok(first.vsSham),transfer:summary.slice(1).every(r=>r.vsFixed.mean>=-.01),nested:first.oneLayer-first.cautious>.01};
A.save('transfer_test',{summary,gates,rows});console.log(summary.map(r=>[r.regime,r.fixed,r.direct,r.cautious,r.oneLayer,r.work]),gates);
