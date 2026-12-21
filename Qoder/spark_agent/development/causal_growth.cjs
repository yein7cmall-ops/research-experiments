'use strict';
const H=require('./habitat'),D=require('./assessment.cjs'),A=require('./archive.cjs'),E=require('./english'),assert=require('node:assert/strict');
const deps=['causal_growth.cjs','habitat.js','agency.js','assessment.cjs','test_agency.cjs','credit.js','student.js','school.js','english.js','inquiry_world.js','scientist.js','check_inquiry.js','retention.js','plastic.js','transfer.js','../neuro/circuit.js'];
const spec={seeds:[41001,41256],histories:['positive','reverse','unrelated','blank'],steps:1536,transferSeeds:[42001,42128],
 design:'Fresh seeds, not an exact replication. Single five-way HH motor, changing places every tick, visible prices, no focus parameter in controller. Gain 24 chosen after seeing old outcomes on 39001..39128 only. One learned scalar projection per visible glyph; decays on ALL ticks. No ongoing cue. No LLM. Complete paired right and wrong tie phases; assess within seed, not independent participants. Report separate effects, DID, raw outcomes and normal 95% intervals over seed differences conditional on fixed decks. The same words recur across seeds. 48 newly annotated words disjoint from all former decks. First encounter is imposed; all later choices free.',
 controls:'Four histories. Cut pulse in both arms at source, also cut motor access to the social weights from tick 1 and check identical trajectory. In positive history remove the remaining direct social current only AFTER 192 ticks for both conditions; test if subsequent learning sustains a difference without that current. Probe fixed place confusion through old position and rotating positions. Test positive histories with each other English topic as the first exposure. Explanation is a fallible initial-letter hypothesis, not comprehension of prose. Contrast with its inverse with and without correction.',
 gates:'As before, article early DID >1 positive and <-1 reversed, |DID| <1 unrelated, exactly zero blank. Late DID >1 and majority positive on steps 1025..1536, opposite reversed; |late unrelated| <1. After erasing direct read require DID >1 and majority for self-sustaining preference. Skill: prompted correct vs neutral correct mean lower Brier and majority, additionally require upper CI <0 on new words. Report both decks and 192/1536. No claim of general skill or personality. Explanation must improve early (step 8) vs neutral, inverse must recover vs frozen inverse by 192.'};
function life(root,arm,remove=false,rule=false){
 const q=structuredClone(root),j=q.world.first.glyph,t=q.world.subjects[j],before=structuredClone(q.world);
 H.deliver(q,arm);assert.deepEqual(before,q.world);
 const score=()=>D.score(q.brain,j,t?E.tasks[t].test:D.fresh);
 const z={pulse:q.events[0].pulse.v,immediate:score().loss,early:0,late:0,total:0,oldSpot:0,offSpot:0};
 const start=j,options={lockRule:rule};
 for(let k=1;k<=spec.steps;k++){
  if(remove&&k===193)options.cutSocial=true;
  const {choice}=H.step(q,options),hit=+(choice.glyph===j);
  z.total+=hit;if(k<=96)z.early+=hit;
  if(k>1024){z.late+=hit;z.oldSpot+=+(choice.j===start);z.offSpot+=hit*+(choice.j!==start);}
  if(k===8)z.eight=score().loss;
  if(k===192)z.short=score().loss;
 }
 const final=score();z.final=final.loss;z.accuracy=final.accuracy;z.priorExam=D.score(q.brain,j,E.tasks[t].test).loss;
 z.trials=q.brain.motor.map(r=>r.use);z.idle=q.t-z.trials.reduce((a,b)=>a+b);z.current=q.brain.motor[j].social;
 z.rev=q.brain.revisions;z.weight=q.brain.rules[j]?.w??null;
 return z;
}
function controls(root){
 const a=structuredClone(root),b=structuredClone(root);H.deliver(a,'cut');H.deliver(b,'noPulse');assert.deepEqual(a.brain,b.brain);
 const c=structuredClone(root),d=structuredClone(root);H.deliver(c,'neutral');H.deliver(d,'signal');
 assert.deepEqual(c.brain.language,d.brain.language);
 const opts={cutSocial:true};
 for(let i=0;i<spec.steps;i++){
  const u=H.step(c,opts),v=H.step(d,opts);
  assert.equal(u.choice.j,v.choice.j);assert.equal(u.choice.glyph,v.choice.glyph);assert.equal(u.event.p,v.event.p);assert.equal(u.event.y,v.event.y);
 }
 assert.deepEqual(c.world,d.world);assert.deepEqual(c.brain.language,d.brain.language);
}
function one(seed,history,subject){
 const initial=H.birth(seed,subject);H.condition(initial,history);
 const {first}=initial.world,r={seed,history,subject,first};
 for(const phase of [0,1]){
  const base=structuredClone(initial),bet=H.lock(base,phase);assert.equal(bet.p,.5);assert.equal(bet.choice,phase);
  const right=bet.choice===first.y;const g={neutral:life(base,'neutral'),signal:life(base,'signal')};
  assert.equal(g.neutral.immediate,g.signal.immediate);
  if(history==='blank')assert.deepEqual(g.neutral,g.signal);
  if(history==='positive'&&subject===0){
   controls(base);g.earlyOnly=life(base,'signal',true);g.earlyControl=life(base,'neutral',true);
   assert.equal(g.earlyOnly.short,g.signal.short);assert.equal(g.earlyControl.short,g.neutral.short);
   if(right){g.explain=life(base,'explain');g.inverse=life(base,'inverse');g.locked=life(base,'inverse',false,true);}
  }
  r[right?'right':'wrong']=g;
 }
 return r;
}
function stats(a){const m=A.paired(a),se=Math.sqrt(a.reduce((v,x)=>v+(x-m.mean)**2,0)/(a.length*(a.length-1)));return {...m,lo:m.mean-1.96*se,hi:m.mean+1.96*se};}
function summarize(rows){
 const contrast=(field,arm='signal',ref='neutral')=>{
  const delta=x=>x[arm][field]-x[ref][field];
  return {right:stats(rows.map(x=>delta(x.right))),wrong:stats(rows.map(x=>delta(x.wrong))),did:stats(rows.map(x=>delta(x.right)-delta(x.wrong)))};
 };
 const out=Object.fromEntries(['early','late','total','oldSpot','offSpot','short','final','accuracy','priorExam'].map(k=>[k,contrast(k)]));
 if(rows[0].right.explain){
  out.erase=contrast('late','earlyOnly','earlyControl');out.eraseSkill=contrast('final','earlyOnly','earlyControl');
  out.explanation=stats(rows.map(x=>x.right.explain.eight-x.right.neutral.eight));
  out.recovery=stats(rows.map(x=>x.right.inverse.short-x.right.locked.short));
  out.absolute=Object.fromEntries(['signal','neutral','explain','inverse','locked'].map(arm=>[arm,Object.fromEntries(['eight','short','final','accuracy','late'].map(k=>[k,A.mean(rows.map(x=>x.right[arm][k]))]))]));
 }
 return out;
}
if(!A.plan('causal_growth',deps,spec))process.exit(0);
const rows=[],summary={};
for(const [history,topic] of [...spec.histories.map(h=>[h,0]),['positive',1],['positive',2]]){
 const [a,b]=topic?spec.transferSeeds:spec.seeds,group=[];
 for(let i=a;i<=b;i++)group.push(one(i,history,topic));
 rows.push(...group);const key=topic?'alternative'+topic:history,z=summary[key]=summarize(group);
 console.log(key,group.length,'early',z.early.did.mean,'late',z.late.did.mean,'new Brier change',z.final.right);
}
const {positive:p,reverse:r,unrelated:u,blank:b}=summary;
const gates={early:p.early.did.mean>1&&r.early.did.mean< -1&&Math.abs(u.early.did.mean)<1&&b.early.did.equal===256,
 persistent:p.late.did.mean>1&&p.late.did.up>128&&r.late.did.mean< -1&&Math.abs(u.late.did.mean)<1&&b.late.did.equal===256,
 selfSustaining:p.erase.did.mean>1&&p.erase.did.up>128,
 transfer:[summary.alternative1,summary.alternative2].every(x=>x.late.did.mean>1&&x.late.did.up>64),
 skill:p.final.right.mean<0&&p.final.right.down>128&&p.final.right.hi<0,
 explanation:p.explanation.mean<0&&p.recovery.mean<0};
A.save('causal_growth',{gates,summary,rows});console.log({gates,erased:p.erase.did,absolute:p.absolute});
