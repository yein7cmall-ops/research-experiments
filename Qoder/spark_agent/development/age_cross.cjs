'use strict';
const A=require('./archive.cjs'),R=require('./resident'),S=require('./student'),H=require('./school'),assert=require('node:assert/strict');
const spec={seeds:[35001,35064],ages:[0,32768],horizon:2048,
 rationale:'The timing result confounds developmental time with overlearning a small deck. Cross early and late nonlexical state with early or late spelling synapses for all three lessons. Only copy .w; keep rate, topic value, fatigue, world, queue, deck cursor, energy, choice traces and other memories of recipient. A transplant is an artificial diagnostic, not a retrospective factual claim about the child.',
 controls:'For every identical recipient and weight set compare one cue against none. Confirm intervention does not change immediate English loss, energy or other neural subsystems. Restore all original weights in separate sham. Include independent out-of-distribution visual recoding test: apply one fixed alphabet permutation to subsequent card stimuli at late stage in BOTH branches, preserving their outcomes and schedule. Recoded strings are not real English. Never present holdout words. Use no model assistance.',
 gate:'A contribution of lexical saturation requires increasing the number of late recipients with top-level divergence by >=32/64 when substituting early weights, reducing that number by >=32 in the early recipients with late weights, and a positive increase under new symbols. Do not claim that missing age effects have been ruled out. No practice then natural-language transfer claim.'};
function transplant(base,donor){
 const q=structuredClone(base);const old=structuredClone(base);
 for(const [j,r] of q.brain.language.sites.entries())r.w=structuredClone(donor.brain.language.sites[j].w);
 const restored=structuredClone(q);for(const [j,r] of restored.brain.language.sites.entries())r.w=structuredClone(base.brain.language.sites[j].w);
 assert.deepEqual(restored,old);return q;
}
function recode(q,seed){const s=structuredClone(q),symbols=H.permute('abcdefghijklmnopqrstuvwxyz'.split(''),H.rand(seed*7+3));
 for(const deck of s.world.decks)for(const c of deck)c.word=c.word.split('').map(x=>symbols[x.charCodeAt(0)-97]).join('');return s;
}
function paired(base){
 const q=structuredClone(base),c=structuredClone(base);R.feedbackEvent(q,'cue');R.feedbackEvent(c,'none');assert.deepEqual(q.world,c.world);
 assert.deepEqual(q.brain.cognition,c.brain.cognition);
 const initial=H.score(q.brain.language,q.world.target,0).loss;assert.equal(initial,H.score(c.brain.language,c.world.target,0).loss);
 let firstTop=null,firstLesson=null,firstPay=null,earlyError=0,n=0,lateFocus=0,neutralFocus=0;
 for(let t=1;t<=spec.horizon;t++){
  const a=R.step(q),b=R.step(c);
  if(a.race.j!==b.race.j&&!firstTop)firstTop=t;
  if(a.item.event==='word'&&b.item.event==='word'&&a.item.topic!==b.item.topic&&!firstLesson)firstLesson=t;
  if(a.scheduled!==b.scheduled&&!firstPay)firstPay=t;
  if(b.item.event==='word'&&n<24){earlyError+=(b.item.p-b.item.y)**2;n++;}
  if(t>1536){lateFocus+=Number(a.item.topic===0);neutralFocus+=Number(b.item.topic===0);}
 }
 assert.equal(n,24);return {firstTop,firstLesson,firstPay,neutralFirst24:earlyError/n,lateDelta:lateFocus-neutralFocus};
}
if(!A.plan('age_cross',['age_cross.cjs','resident.js','student.js','school.js','english.js','inquiry_world.js','scientist.js','check_inquiry.js','plastic.js','transfer.js','../neuro/circuit.js'],spec))process.exit(0);
const samples=[];
for(let seed=35001;seed<=35064;seed++){
 const young=R.birth(seed,1),old=structuredClone(young);while(old.t<32768)R.step(old);
 const row={seed,early:paired(young),late:paired(old),lateWithEarly:paired(transplant(old,young)),earlyWithLate:paired(transplant(young,old)),changedAlphabet:paired(recode(old,seed))};samples.push(row);
}
const summary=Object.fromEntries(Object.keys(samples[0]).slice(1).map(k=>[k,{top:samples.filter(x=>x[k].firstTop!==null).length,content:samples.filter(x=>x[k].firstLesson!==null).length,pay:samples.filter(x=>x[k].firstPay!==null).length,neutralError:A.mean(samples.map(x=>x[k].neutralFirst24)),late:A.paired(samples.map(x=>x[k].lateDelta))}]));
const gates={lateRescue:summary.lateWithEarly.top-summary.late.top>=32,earlySuppression:summary.early.top-summary.earlyWithLate.top>=32,recoding:summary.changedAlphabet.top>summary.late.top};
A.save('age_cross',{summary,gates,samples});console.log(JSON.stringify({summary,gates}));
