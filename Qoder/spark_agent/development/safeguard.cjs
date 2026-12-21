'use strict';
const A=require('./archive.cjs'),P=require('./plastic'),assert=require('node:assert/strict');
// This follow-up tests an applicability signal, not additional network capacity or more data.
const spec={seeds:[27001,27256],arms:['fixed','carry','guarded','singleLayerGuard'],regimes:['same','shift','mixed','sameNoisy','novelPair'],
 plan:'Same 32x16 training structure, unseen combinations, new seeds. Before an evaluation task strip the direction of previous polarity. Retain mean gain = 1 by normalization. Check consistency of the most favored input against already observed labels during the new episode. After one contradiction, restore equal learning gains and recompute the synapses from the observations already paid for. Never use test score or hidden channel index. A single adaptive model per arm. 12 x 8 test events per regime. Higher compute on rollback, equal external samples. Binary channel targets can be reversed per episode. sameNoisy flips labels independently at 12.5%, novelPair is XOR of two channels excluding the favored task channel.',
 gate:'Against fixed at the first eight trials: mean paired Brier gain >0.01 with majority wins on same, and mean degradation <=0.01 in ALL FOUR transfer regimes. Compare nested vs singleLayerGuard separately with same threshold >0.01, or report no nested benefit. No claim of open-ended RSI.'};
function rng(seed){let z=seed;return n=>{z^=z<<13;z^=z>>>17;z^=z<<5;return Math.floor((z>>>0)*n/4294967296);};}
const states=Array.from({length:64},(_,x)=>Array.from({length:6},(_,i)=>(x>>i)&1?1:-1));
function shuffle(xs,r){const a=xs.slice();for(let i=a.length-1;i;i--){const k=r(i+1);[a[k],a[i]]=[a[i],a[k]];}return a;}
function evaluate(meta,seq,guard){
 const g=structuredClone(meta);let actor=P.fresh();const best=g.gain.indexOf(Math.max(...g.gain));
 if(guard){const mean=A.mean(g.gain);g.gain=g.gain.map(x=>x/mean);}
 let relation=0,reset=0,loss=0,work=0;
 for(let t=0;t<seq.length;t++){
  const {x,y}=seq[t],out=P.report(actor,x);loss+=(out.p-y)**2;
  const now=x[best]*(2*y-1);
  if(guard&&relation&&now!==relation&&!reset){
   g.gain.fill(1);actor=P.fresh();reset=t;
   for(const obs of seq.slice(0,t)){P.update(g,actor,obs.x,obs.y,'locked');work++;}
  }
  relation=now;P.update(g,actor,x,y,'locked');work++;
 }
 return {brier:loss/seq.length,replayed:work-seq.length};
}
function one(seed){const r=rng(seed*31337),idx=r(6),other=(idx+1+r(5))%6,third=(other+1)%6===idx?(other+2)%6:(other+1)%6;
 const inputs=shuffle(states,r);const episode=(regime,training=false)=>{
  const bit=regime==='shift'?other:regime==='mixed'?r(6):idx;const sign=r(2)?1:-1;
  return shuffle(training?inputs.slice(0,32):inputs.slice(32),r).slice(0,training?16:8).map(x=>({x,y:Number((regime==='novelPair'?x[other]*x[third]:x[bit])*sign*(regime==='sameNoisy'&&r(8)===0?-1:1)>0)}));
 };
 const train=Array.from({length:32},()=>episode('same',true));
 const tests=spec.regimes.map(regime=>Array.from({length:12},()=>episode(regime)));
 const out={seed};
 for(const arm of spec.arms){const m=P.init();for(const q of train){const a=P.fresh();for(const {x,y} of q)P.update(m,a,x,y,arm==='fixed'?'frozen':arm==='singleLayerGuard'?'adaptive':'nested');}
  out[arm]=tests.map(group=>{const results=group.map(s=>evaluate(m,s,['guarded','singleLayerGuard'].includes(arm)));return [A.mean(results.map(r=>r.brier)),A.mean(results.map(r=>r.replayed))];});}
 return out;
}
if(!A.plan('safeguard',['safeguard.cjs','plastic.js','../neuro/circuit.js'],spec))process.exit(0);
const rows=Array.from({length:256},(_,i)=>one(27001+i));
const summary=spec.regimes.map((regime,i)=>({regime,...Object.fromEntries(spec.arms.map(arm=>[arm,A.mean(rows.map(r=>r[arm][i][0]))])),replayed:A.mean(rows.map(r=>r.guarded[i][1])),vsFixed:A.paired(rows.map(r=>r.fixed[i][0]-r.guarded[i][0])),vsSingle:A.paired(rows.map(r=>r.singleLayerGuard[i][0]-r.guarded[i][0]))}));
const first=summary[0];const gates={same:first.vsFixed.mean>.01&&first.vsFixed.up>first.vsFixed.down,transfer:summary.slice(1).every(g=>g.vsFixed.mean>=-.01),nested:first.vsSingle.mean>.01};
A.save('safeguard',{summary,gates,rows});console.table(summary.map(({regime,fixed,carry,guarded,singleLayerGuard,replayed})=>({regime,fixed,carry,guarded,singleLayerGuard,replayed})));console.log(gates);
