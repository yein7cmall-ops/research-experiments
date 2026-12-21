'use strict';
const A=require('./archive.cjs'),H=require('./habitat'),S=require('./school'),T=require('./transfer'),P=require('./plastic'),M=require('./shared_plasticity'),assert=require('node:assert/strict');
const spec={seeds:[46001,46128],development:64,test:32,interventions:['permuted','reversed','noisy','pair','independent'],
 mechanism:'Use 64 actual sets of 16 previously chosen method exercises (not intervention seeds). A shared function sets each synapse from the same four local correlation/recency features. Meta-parameters learn via previous eligibility and subsequent prediction error during the 64 episodes only. The method has no feature index or persisted answer state. Teacher off. Held-out trials freeze its 4 coefficients but reset and relearn all task synapses per episode. A matched untrained same architecture and a shuffled-training-label control distinguish learned structure from innate features. Compare to static and previous nested rule with normal online adaptations. No proposal or selection based on test scores.',
 design:'At episode 65 permute the six feature channels afresh every episode, never revealing order, and score the next 32 actual 16-observation episodes. Separately create fresh episodes with the same lengths, polarity reversal halfway through, 1/8 noise, product of two inputs and independent fair noise. All arms get the same samples and budget. Score Brier on predictions locked before each label. Not a broad measure of intelligence or recursive self-modification.',
 gates:'Paired mean benefit >.01 and wins >64 on permutations against EACH: static, nested, same architecture untrained, same architecture trained with episode-shuffled labels. Reject general promotion if mean loss rises by more than .01 versus static on any other intervention. Report all results including shared-rule failures. No inference of RSI.'};
function trials(seed){
 const life=H.birth(seed),d=Array.from({length:96},()=>[]);
 while(life.world.round<96*16){const {event}=H.step(life);if(event.kind==='method')d[Math.floor((life.world.round-1)/16)].push({x:event.x,y:event.y});}
 const rng=S.rand(500000+seed*177);const shuffled=d.slice(0,64).map(seq=>{const ys=S.permute(seq.map(c=>c.y),rng);return seq.map(({x},i)=>({x,y:ys[i]}));});
 const permuted=d.slice(64).map(seq=>{const p=S.permute([0,1,2,3,4,5],rng);return seq.map(({x,y})=>({x:p.map(k=>x[k]),y}));});
 const tests={permuted};
 for(const kind of spec.interventions.slice(1))tests[kind]=Array.from({length:32},()=>{
  const j=Math.floor(rng()*6),k=(j+1+Math.floor(rng()*5))%6,side=rng()<.5?1:-1;
  return Array.from({length:16},(_,i)=>{const x=Array.from({length:6},()=>rng()>.5?1:-1);
   const z=kind==='independent'?(rng()>.5?1:-1):x[j]*side*(kind==='pair'?x[k]:1)*(kind==='noisy'&&rng()<.125?-1:1)*(kind==='reversed'&&i>=8?-1:1);
   return {x,y:+(z>0)};});});
 return {train:d.slice(0,64),shuffled,tests};
}
function train(data){const g=M.create();for(const e of data){const s=M.fresh();for(const {x,y} of e)M.teach(g,s,x,y);}return g;}
function score(g,set){const frozen=structuredClone(g),loss=[];
 for(const episode of set){const m=M.fresh();for(const {x,y} of episode){const p=M.pre(m,x).p;assert.equal(M.teach(g,m,x,y,false).p,p);loss.push((y-p)**2);}}
 assert.deepEqual(g,frozen);return A.mean(loss);
}
function old(g,set,nested){const loss=[];for(const seq of set){const s=T.fresh(),v=P.fresh();for(const {x,y} of seq){const p=T.report(s,x).p;loss.push((y-p)**2);T.update(g,s,x,y,nested?'cautious':'none');P.update(g,v,x,y,nested?'nested':'locked');}}return A.mean(loss);}
function one(seed){const {train:data,shuffled,tests}=trials(seed),g=train(data),wrong=train(shuffled),meta=P.init();old(meta,data,true);
 const row={seed,g,wrong};for(const k of spec.interventions){const e=tests[k];row[k]={trained:score(g,e),shuffle:score(wrong,e),innate:score(M.create(),e),nested:old(structuredClone(meta),e,true),fixed:old(P.init(),e,false)};}
 return row;
}
if(!A.plan('portable',['portable.cjs','shared_plasticity.js','agency.js','habitat.js','credit.js','student.js','school.js','english.js','inquiry_world.js','scientist.js','check_inquiry.js','retention.js','plastic.js','transfer.js','../neuro/circuit.js'],spec))process.exit(0);
const rows=Array.from({length:128},(_,i)=>one(spec.seeds[0]+i)),summary={};
for(const key of spec.interventions){const g=rows.map(x=>x[key]);summary[key]=Object.fromEntries(Object.keys(g[0]).map(k=>[k,{loss:A.mean(g.map(x=>x[k])),benefit:A.paired(g.map(x=>x[k]-x.trained))}]));}
const gates={channelFree:['fixed','nested','innate','shuffle'].every(k=>{const a=summary.permuted[k].benefit;return a.mean>.01&&a.up>64;}),noHarm:spec.interventions.slice(1).every(k=>summary[k].fixed.benefit.mean>=-.01)};
A.save('portable',{gates,summary,rows});console.log(gates);console.table(Object.entries(summary).map(([key,s])=>({key,...Object.fromEntries(Object.entries(s).map(([k,v])=>[k,v.loss]))})));console.log(summary.permuted);
