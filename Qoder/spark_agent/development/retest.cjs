'use strict';
const P=require('./check_inquiry'),W=require('./inquiry_world'),A=require('./archive.cjs'),assert=require('node:assert/strict');
const plan={seeds:[26001,26256],kinds:['single','pair','triple','hidden','noise'],arms:['active','random','sequence','blind','locked','always'],
 rationale:'Follow-up to both unsuccessful inquiry tests. Retain a suspect belief while checking a second independent input. Opening D is restricted to pre-switch, no hidden reset in locked arm. The environment supplies four A=B samples; all later actions in the active condition come from the neural race. Never give it the seed, type or change time. 32 units including cost 3 for D. One reversal after 20 units. Post-switch 12 physical queries. No source voting.',
 goals:'Beat both random and sequential pre-switch hidden loss, beat blind, beat locked on all deterministic visible tasks, noise excess <.03. Separately require fewer than half the noise worlds charged for D to claim detection of useless sensors (not expected: before unlock both are observationally equivalent). Report early hidden loss at spend 12 with linear budget accounting, purchase at 10-11 still pending. Full 16 inputs including counterfactual D for scoring only.'};
const risk=(w,s)=>A.mean(Array.from({length:16},(_,x)=>(P.report(s,x%(1<<s.net.width)).p-W.grade(w,x))**2));
function run(seed,kind,arm,trace=false){
 const w=W.create(seed,kind),s=P.create(),rows=[];let z=seed^0x9539d;let early,pre,after,flipped=false,opened=false,first;
 while(w.remaining){
  const v=W.publicView(w);
  if(v.paid===12)early=risk(w,s);
  if(v.paid===20&&!flipped){pre=risk(w,s);W.reverse(w);flipped=true;after=risk(w,s);}
  const q=P.choose(s,v,v.paid>17||arm==='blind');
  if(w.t>=4&&(q.x===null||(arm==='always'&&v.visible===3))){
    if(v.paid<12&&v.paid+3>12)early=risk(w,s);
    assert(W.unlock(w));P.open(s);opened=true;if(trace)rows.push({spent:v.paid,open:true});continue;
  }
  z=(Math.imul(z,1664525)+1013904223)>>>0;
  const x=w.t<4?[0,3,4,7][w.t]:arm==='random'?z>>>(32-s.net.width):arm==='sequence'?w.t%(1<<s.net.width):q.x;
  if(w.t===4)first=+((x&1)!==(x>>1&1));
  const r=P.report(s,x),y=W.ask(w,x),old=s.resets;
  P.learn(s,x,y,{locked:arm==='locked'});
  if(trace)rows.push({spent:v.paid,x,y,p:r.p,width:s.net.width,reset:s.resets!==old,suspect:!!s.suspect});
 }
 assert(flipped&&Number.isFinite(early));return {early,pre,after,final:risk(w,s),first,opened:+opened,resets:s.resets,...(trace?{rows}:{})};
}
if(!A.plan('retest',['retest.cjs','check_inquiry.js','inquiry_world.js','scientist.js','../neuro/circuit.js'],plan))process.exit(0);
const rows=[],summary={},examples={};
for(const k of plan.kinds){
 const group=[];for(let seed=plan.seeds[0];seed<=plan.seeds[1];seed++)group.push({seed,kind:k,...Object.fromEntries(plan.arms.map(arm=>[arm,run(seed,k,arm)]))});
 rows.push(...group);summary[k]=Object.fromEntries(plan.arms.map(arm=>[arm,Object.fromEntries(Object.keys(group[0][arm]).map(key=>[key,A.mean(group.map(r=>r[arm][key]))]))]));examples[k]=run(26001,k,'active',true);
}
const h=summary.hidden;const gates={random:h.active.pre<h.random.pre,sequence:h.active.pre<h.sequence.pre,sensor:h.active.pre<h.blind.pre,revision:plan.kinds.slice(0,3).every(k=>summary[k].active.final<summary[k].locked.final),noise:summary.noise.active.final<.03,avoidUselessSensor:summary.noise.active.opened<.5};
A.save('retest',{summary,gates,examples,rows});console.table(plan.kinds.map(k=>({k,...summary[k].active,rand:summary[k].random.pre,seq:summary[k].sequence.pre,blind:summary[k].blind.pre,locked:summary[k].locked.final})));console.log(gates);
