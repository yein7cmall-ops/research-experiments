'use strict';
const A=require('./archive.cjs'),P=require('./plastic'),assert=require('node:assert/strict');
const spec={seeds:[25001,25256],arms:['fixed','adaptive','nested','shuffled'],
 train:'32 episodes of 16 trials. Fixed relevant sensory channel per seed, randomized across individuals. Polarity changes between episodes. Reset all task weights at each episode. Only update gains, their slow learning rate and past gradient traces may carry. No direct target channel/score input. Every algorithm sees identical examples.',
 test:'New unseen input combinations from remaining half of 64 six-bit cues, 12 episodes, new polarities. Frozen learning rule but new task weights. Mean first-8 online pre-feedback Brier on (same relevant channel, changed relevant channel, random channel per episode); plus shuffled training outcome control. Save parameter traces at 0/8/16/32 episodes. No answer feedback to optimizer in evaluation.',
 gate:'To claim specific learning-to-learn: nested beats fixed and shuffled training by >0.01 on same-channel test and wins more seeds against both. Nested advantage over nonnested must independently exceed 0.01 and win more seeds. General improvement also requires no loss >0.01 in either change test. These are engineering thresholds and NOT claims of unrestricted RSI.'};
function rand(seed){let z=seed|0;return n=>{z^=z<<13;z^=z>>>17;z^=z<<5;return Math.floor((z>>>0)*n/4294967296);};}
function shuffle(a,r){const b=a.slice();for(let i=b.length-1;i>0;i--){const k=r(i+1);[b[i],b[k]]=[b[k],b[i]];}return b;}
const inputs=Array.from({length:64},(_,i)=>Array.from({length:6},(_,k)=>(i>>k&1)?1:-1));
function one(seed){
 const r=rand(seed*31337),idx=r(6),other=(idx+1+r(5))%6;
 const cues=shuffle(inputs,r);const make=(j,part,n)=>{const s=r(2)?1:-1;return shuffle(part,r).slice(0,n).map(x=>({x,y:+(x[j]*s>0)}));};
 const train=Array.from({length:32},()=>make(idx,cues.slice(0,32),16));
 const scrambled=train.map(t=>{const labs=shuffle(t.map(v=>v.y),r);return t.map((v,k)=>({x:v.x,y:labs[k]}));});
 const tests=[idx,other,-1].map(j=>Array.from({length:12},()=>make(j<0?r(6):j,cues.slice(32),8)));
 function assess(meta){return tests.map(tasks=>A.mean(tasks.map(data=>{
  const local=P.fresh(),m=structuredClone(meta);return A.mean(data.map(({x,y})=>{const before=P.report(local,x);assert.equal(P.update(m,local,x,y,'locked'),before.p);return (before.p-y)**2;}));
 })));}
 const results={};
 for(const arm of spec.arms){
  const m=P.init(),stages=[];
  for(let k=0;k<=32;k++){
   if([0,8,16,32].includes(k))stages.push({k,gain:m.gain.slice(),rate:m.meta,loss:assess(m)});
   if(k===32)break;
   const task=P.fresh();for(const {x,y} of (arm==='shuffled'?scrambled:train)[k])P.update(m,task,x,y,arm==='shuffled'?'nested':arm);
  }
  results[arm]=stages;
 }
 return {seed,idx,other,results};
}
if(!A.plan('meta',['plastic.js','meta.cjs','../neuro/circuit.js'],spec))process.exit(0);
const rows=Array.from({length:256},(_,i)=>one(spec.seeds[0]+i));
const means=Object.fromEntries(spec.arms.map(arm=>[arm,[0,1,2,3].map(k=>[0,1,2].map(t=>A.mean(rows.map(r=>r.results[arm][k].loss[t]))))]));
const gains=Object.fromEntries(['fixed','adaptive','shuffled'].map(arm=>[arm,[0,1,2].map(i=>A.paired(rows.map(r=>r.results[arm][3].loss[i]-r.results.nested[3].loss[i])))]));
const success=x=>x.mean>.01&&x.up>x.down;
const gates={specific:success(gains.fixed[0])&&success(gains.shuffled[0]),nested:success(gains.adaptive[0]),transfer:gains.fixed.slice(1).every(x=>x.mean>=-.01)};
A.save('meta',{means,gains,gates,rows});console.log(means.nested,gains.fixed,gains.adaptive[0],gates);
