'use strict';
const H=require('./habitat'),A=require('./archive.cjs'),P=require('./plastic'),T=require('./transfer'),assert=require('node:assert/strict');
const spec={seeds:[45001,45128],episodes:96,samples:16,arms:['trained','fixed','oneLayer','indexOnly','uniform','rotated','relearn'],
 intent:'Collect 96 self-selected method episodes per newborn and perform within-seed mechanism interventions after 64 episodes. Same exact observation stream per arm; any changed activity scheduling is excluded on purpose. Only 32 scored episodes feed online updates. No social pulse or teacher. At the boundary clear all answer weights. Report regular episodes and independent counterfactual episodes where all six channels are secretly permuted anew every episode, same labels and frequencies. Reset the test synapses at each new episode. The host does not disclose the channel permutation to the actor.',
 armsMeaning:'trained = trained gains and nested plasticity as in habitat; oneLayer uses fixed 0.035 adaptation rate throughout; fixed = no gain transfer; indexOnly = keep only best index, replace all others with mean of remaining gains, preserving magnitude and total; uniform = remove preference, preserve mean rate; rotated = rotate gains to a decoy; relearn = forget all previous gains. Cautious transfer checks paid observations with the same rule for all except fixed.',
 gate:'Same observations as fixed: ordinary gain >.01 and majority. Advantage over oneLayer >.01 and majority needed for nested claim. Advantage over indexOnly >.01 and majority for information beyond index+scale. Trained versus fixed >.01 on the fresh permutation regime required for channel-independent improvement. Negative results kept, no substitution of easier endpoints.'};
const learn=(m,x,y,s,arm)=>{
 const p=T.report(s.gate,x).p;T.update(m,s.gate,x,y,arm==='fixed'?'none':'cautious');
 P.update(m,s.local,x,y,arm==='fixed'?'locked':arm==='oneLayer'?'adaptive':'nested');return (p-y)**2;
};
function replay(episodes,arm){
 let m=P.init();const losses=[];
 for(const [i,rows] of episodes.entries()){
  if(i===64&&arm==='relearn')m=P.init();
  const s={gate:T.fresh(),local:P.fresh()};
  if(i>=64){const high=Math.max(...m.gain),j=m.gain.indexOf(high),mean=A.mean(m.gain);
   if(arm==='indexOnly')m.gain=m.gain.map((v,k)=>j===k?high:(6*mean-high)/5);
   if(arm==='uniform')m.gain.fill(mean);
   if(arm==='rotated')m.gain.push(m.gain.shift());
  }
  const loss=A.mean(rows.map(({x,y})=>learn(m,x,y,s,arm)));
  if(i>=64)losses.push(loss);
 }
 return {loss:A.mean(losses),late:A.mean(losses.slice(-16)),early:A.mean(losses.slice(0,4))};
}
function one(seed){
 const q=H.birth(seed),all=Array.from({length:96},()=>[]),permuted=Array.from({length:96},()=>[]),seen=[];
 const rand=require('./school').rand(seed*79+3),perms=all.map(()=>require('./school').permute([0,1,2,3,4,5],rand));
 while(q.world.round<96*16){
  const r=q.world.round,k=Math.floor(r/16),{event:e}=H.step(q);if(e.kind!=='method')continue;
  all[k].push({x:e.x,y:e.y});permuted[k].push({x:k<64?e.x:perms[k].map(j=>e.x[j]),y:e.y});if(k>=64)seen.push((e.p-e.y)**2);
 }
 const group=list=>Object.fromEntries(spec.arms.map(arm=>[arm,replay(list,arm)]));
 const actual=group(all);assert(Math.abs(actual.trained.loss-A.mean(seen))<1e-12);
 return {seed,actual,permuted:group(permuted)};
}
if(!A.plan('cross_method',['cross_method.cjs','agency.js','habitat.js','credit.js','student.js','school.js','english.js','inquiry_world.js','scientist.js','check_inquiry.js','retention.js','plastic.js','transfer.js','../neuro/circuit.js'],spec))process.exit(0);
const rows=Array.from({length:128},(_,i)=>one(45001+i)),summary={};
for(const k of ['actual','permuted'])summary[k]=Object.fromEntries(spec.arms.map(arm=>[arm,{loss:A.mean(rows.map(r=>r[k][arm].loss)),gain:A.paired(rows.map(r=>r[k][arm].loss-r[k].trained.loss))}]));
const pass=x=>x.gain.mean>.01&&x.gain.up>64;
const gates={ordinary:pass(summary.actual.fixed),nested:pass(summary.actual.oneLayer),beyondIndex:pass(summary.actual.indexOnly),channelFree:pass(summary.permuted.fixed)};
A.save('cross_method',{summary,gates,rows});console.log(JSON.stringify({summary,gates}));
