'use strict';
const assert=require('node:assert/strict'),A=require('./archive.cjs'),R=require('./resident'),V=require('./vault'),S=require('./student'),C=require('../neuro/circuit');
const eq=assert.deepStrictEqual;
function read(id){
 const dir=A.file('state_'+id),m=A.json(dir+'/identity.json').identity;
 for(const [key,hash]of Object.entries(m.pins))eq(A.digest(key),hash);
 return V.open(dir,m);
}
const s=read('subject_v2'),repeat=read('repeat_v2'),changed=read('altered_v2'),teacher=read('teacher_v2');
for(const k of repeat.steps())eq(repeat.read(k),s.read(k));
const ref=s.read(32768),initial=changed.read(32768);
const own=structuredClone(ref);R.feedbackEvent(own,'cue');eq(own,initial);eq(ref.world,initial.world);
assert.notEqual(ref.brain.language.sites[ref.world.target].v,initial.brain.language.sites[ref.world.target].v);
assert.notEqual(ref.brain.language.sites[ref.world.target].slow,initial.brain.language.sites[ref.world.target].slow);
for(let k=0;k<3;k++)eq(ref.brain.language.sites[k].w,initial.brain.language.sites[k].w);
const table=A.json('teacher_output.json').prob_an;
let actions=0,first=null,firstTask=null,caused=0,checks=0;
const worlds=[s.read(0),teacher.read(0)];eq(worlds[0],worlds[1]);
const upstream=word=>Number.isFinite(table[word])?Number(table[word]>=.5):null;
for(let t=0;t<65536;t++){
 for(const [i,q]of worlds.entries()){
  const {next}=q.brain;const old=R.decide(q.brain,q.world.energy);
  caused+=Number(old.j!==R.decide(q.brain,q.world.energy,true).j);
  const row=R.step(q,i===1?{provider:upstream}:{});eq(row.race,old);eq(old.j,C.argFirst(old.latency,next));
  eq(row.balance,Math.max(0,Math.min(32,row.energy+1-row.cost+(row.arrived?.amount||0)+row.shock)));
  if(t>=3)eq(row.arrived.at,t);actions++;
 }
 if(t>=32768){
  const x=worlds[0].log.at(-1),y=R.step(initial);
  if(x.race.j!==y.race.j&&!first)first=t+1;
  if(x.item.topic!==y.item.topic&&!firstTask)firstTask=t+1;
 }
 if((t+1)%4096===0){
  eq(worlds[0],s.read(t+1));eq(worlds[1],teacher.read(t+1));
  if(t>=32768)eq(initial,changed.read(t+1));checks++;
 }
}
eq(s.read(32768),ref);const n=s.read(65536),v=changed.read(65536);assert.notDeepEqual(n.brain.language,v.brain.language);
for(const j of [0,1,2]){
 const r=n.brain.language.sites[j];assert(Object.keys(r.w).length>0);
 const x=n.world.decks[j].find(c=>Math.abs(S.predict(n.brain.language,j,c.word).p-.5)>.2);
 assert(x);eq(S.predict(n.brain.language,j,x.word,true).p,.5);
}
console.log('Replayed current v2 boundaries: subject, intervention and teacher. Decisions:',actions,'boundaries:',checks,'instantaneous differences after disabling delayed value:',caused,'first activity divergence:',first,'first topic divergence:',firstTask);
