'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),B=require('./agency'),H=require('./habitat'),E=require('./english'),C=require('../neuro/circuit'),D=require('./assessment.cjs');
const eq=assert.deepEqual;
function trial(seed=40013){const q=H.birth(seed);H.condition(q,'positive');H.lock(q,1);return q;}
test('Unseen new words are disjoint from all previous exercises and exams',()=>{
 eq(D.fresh.length,48);eq(D.fresh.filter(x=>x.y===0).length,24);
 for(const x of D.fresh)for(const t of E.tasks)assert(!t.train.concat(t.test).some(c=>c.word===x.word));
});
test('All quiet means no action, no learning and no energy spent. First spikes alone select the motor.',()=>{
 const q=H.birth(40017),prior=structuredClone(q.brain),r=H.step(q,{block:31});eq(r.choice.j,null);eq(r.event.kind,'idle');eq(r.cost,0);eq(q.brain.language,prior.language);eq(q.brain.inquiry,prior.inquiry);eq(q.brain.method,prior.method);eq(q.world.pending,[]);
 const v=H.visible(q.world,q.t);eq(B.action(q.brain,v,0).j,null);
 for(let t=0;t<2048;t++){
  const m=H.visible(q.world,q.t),start=q.brain.next,before=q.world.balance,step=H.step(q),{choice}=step;
  const order=Array.from({length:5},(_,i)=>(i+start)%5),min=Math.min(...choice.latency);
  eq(choice.j,min===C.quiet?null:order.find(k=>choice.latency[k]===min));
  eq(choice.glyph,choice.j===null?null:m[choice.j].glyph);assert(step.cost<=before);
  eq(step.balance,Math.max(0,Math.min(32,before-step.cost+1+(step.arrival?.amount||0)+step.shock)));
 }
});
test('The controller cannot use the teaching arm or first glyph metadata, even after switching all physical places',()=>{
 const q=trial();H.deliver(q,'signal');const other=structuredClone(q);other.world.first.glyph=(q.world.first.glyph+1)%3;other.world.first.y^=1;other.events=[];
 for(let i=0;i<300;i++)eq(H.step(q),H.step(other));
 const brain=B.create(),v=Array.from({length:5},(_,glyph)=>({glyph,cost:1}));
 for(let j=0;j<5;j++){
  brain.motor[j].social=.25;
  for(let n=0;n<5;n++){v.push(v.shift());eq(B.action(brain,v,12).glyph,j);eq(B.action(brain,v,12,{cutSocial:true}).j,0);}
  brain.motor[j].social=0;
 }
});
test('Lock precedes outcome; cut is symmetric; changing only the stimulus cannot write answer synapses',()=>{
 const q=trial(),b=structuredClone(q),neutral=structuredClone(q);eq(q.locked.p,.5);assert.throws(()=>H.step(q));
 H.deliver(q,'signal');H.deliver(b,'cut');H.deliver(neutral,'neutral');eq(b.brain.language,q.brain.language);eq(neutral.brain.language,q.brain.language);
 assert.throws(()=>H.deliver(q,'signal'));const blind=trial();H.deliver(blind,'noPulse');eq(blind.brain,b.brain);
 for(let t=0;t<400;t++){const a=H.step(neutral,{cutSocial:true}),c=H.step(q,{cutSocial:true});eq(a,c);}
 eq(q.brain.language,neutral.brain.language);
});
test('Delayed returns apply to the original glyph. Training signals and observations never query holdouts.',()=>{
 const q=trial();H.deliver(q,'neutral');const records=[];
 const provider=(...x)=>{eq(x.length,1);assert(E.tasks[0].train.some(z=>z.word===x[0]));return 1;};
 for(let t=0;t<2000;t++){
  const r=H.step(q,{provider});records.push(r);const s=records[t-3];
  if(s&&s.choice.j!==null)eq(r.arrival,{amount:s.gain,glyph:s.choice.glyph,at:t});else eq(r.arrival,null);
 }
 const z=structuredClone(q);D.score(q.brain,q.world.first.glyph,D.fresh);eq(q,z);
 for(let i=0;i<300;i++)eq(H.step(z),H.step(q));eq(z,q);
});
test('Counterexamples revise a provisional claim and a locked claim does not learn',()=>{
 const q=trial();H.deliver(q,'inverse');const clone=structuredClone(q),j=q.world.first.glyph;
 for(let i=0;i<192;i++){H.step(q);H.step(clone,{lockRule:true});}
 assert(q.brain.rules[j].checks>0);assert(q.brain.rules[j].w<0);eq(clone.brain.rules[j].w,3);
});
