'use strict';
const A=require('./archive.cjs'),R=require('./retention'),V=require('./value_of_information'),Q=require('./check_inquiry'),W=require('./inquiry_world'),assert=require('node:assert/strict');
const spec={seeds:[37001,37128],histories:['predictive','irrelevant'],arms:['learned','always','never','swapped','prior'],
 design:'New seeds after failed value_test. Preserve paired 64 training and 32 held-out episodes per seed, identical 32-unit budget, first four A=B probes and price 3, same context probabilities. Replace high-decay immediate estimates with equal counts of 12 late prediction errors and cumulative synaptic updates to measure return. Remove exploratory drive only during test, as a separate sensitivity control test also with drive present. Price signal remains .02 per measurement unit. No direct cue preference. No test scores flow into either learning path.',
 gate:'Same as value_test: mean cost beats always, never and swapped by >.005 each, more than 64 winning seeds on each; >70% buys when helpful, <30% on noise; no-signal opening gap <.05. Report original cost, not just the neural criterion, and degradation under uninformative cues. No proof of inferring usefulness with literally no information.'};
function random(seed){let x=seed;return n=>{x^=x<<13;x^=x>>>17;x^=x<<5;return Math.floor((x>>>0)*n/4294967296);};}
function trials(seed,mode){const rng=random(seed*931),fav=seed%2;
 function deck(count,offset){const list=Array.from({length:count},(_,i)=>{const cue=i%2;return {cue,useful:Math.floor(i/2)%8<(mode==='irrelevant'?4:cue===fav?7:1)};});for(let i=list.length-1;i>0;i--){const k=rng(i+1);[list[i],list[k]]=[list[k],list[i]];}return list.map((e,i)=>({...e,seed:seed*1000+offset+i}));}
 return {train:deck(64,0),test:deck(32,100)};
}
function episode(state,e,arm,train=false){
 const w=W.create(e.seed,e.useful?'hidden':'noise'),q=Q.create();
 const sample=x=>{const pred=Q.report(q,x).p;const y=W.ask(w,x);Q.learn(q,x,y);return (pred-y)**2;};
 for(const x of [0,3,4,7])sample(x);
 const color=arm==='swapped'?1-e.cue:e.cue;
 const j=arm==='prior'?V.choose(state,color).pay:arm==='always'?1:arm==='never'?0:R.decide(state,color,train||arm==='explore').j;
 if(j){assert(W.unlock(w));Q.open(q);}
 const errors=[];while(w.remaining)errors.push(sample(Q.choose(q,W.publicView(w),true).x));
 if(train){if(arm==='prior')V.settle(state,color,j,errors);else R.teach(state,color,j,errors.slice(-12));return;}
 const risk=A.mean(Array.from({length:16},(_,x)=>(Q.report(q,x%(1<<q.net.width)).p-W.grade(w,x))**2));
 return {j,useful:e.useful,cost:risk+.06*j,risk};
}
function one(seed,mode){const d=trials(seed,mode),s=R.create(),old=V.create();
 for(const e of d.train){episode(s,e,'learned',true);episode(old,e,'prior',true);}
 const checkpoint=structuredClone(s),record={seed,mode};
 for(const arm of [...spec.arms,'explore']){
 const list=d.test.map(e=>episode(arm==='prior'?old:s,e,arm));assert.deepEqual(s,checkpoint);
 const rate=flag=>A.mean(list.filter(r=>r.useful===flag).map(r=>r.j));record[arm]={cost:A.mean(list.map(r=>r.cost)),risk:A.mean(list.map(r=>r.risk)),helpful:rate(true),noise:rate(false)};
 }return record;
}
if(!A.plan('retention_test',['retention_test.cjs','retention.js','value_of_information.js','scientist.js','check_inquiry.js','inquiry_world.js','../neuro/circuit.js'],spec))process.exit(0);
const rows=[],summary={};for(const mode of spec.histories){const group=Array.from({length:128},(_,i)=>one(37001+i,mode));rows.push(...group);summary[mode]=Object.fromEntries([...spec.arms,'explore'].map(arm=>[arm,{...Object.fromEntries(['cost','risk','helpful','noise'].map(k=>[k,A.mean(group.map(x=>x[arm][k]))])),delta:A.paired(group.map(x=>x[arm].cost-x.learned.cost))}]));}
const x=summary.predictive,y=summary.irrelevant;const gates={utility:['always','never','swapped'].every(k=>x[k].delta.mean>.005&&x[k].delta.up>64),discrimination:x.learned.helpful>.7&&x.learned.noise<.3,negative:Math.abs(y.learned.helpful-y.learned.noise)<.05};
A.save('retention_test',{gates,summary,rows});console.log(JSON.stringify({x,y:y.learned,off:y.always,gates}));
