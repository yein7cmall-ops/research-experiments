'use strict';
// Test learning to use the sensor and to revise while ALL other activities compete.
const A=require('./archive.cjs'),B=require('./agency'),H=require('./habitat'),W=require('./inquiry_world'),Q=require('./check_inquiry'),assert=require('node:assert/strict');
const spec={seeds:[44001,44128],warm:64,test:32,conditions:['own','always','never','noRevision','static','teacher'],
 design:'Free actions, no social conditioning, changing positions/costs and delayed resource returns, no imposed first English question. Snapshot after 64 independently completed inquiry tasks. Continue the SAME lifetime in each arm until 32 more inquiries end and 64 new 16-example learning-method episodes finish. Cost = final sensor risk over 16 cases plus 0.06 per purchase; grade never enters learner. Log single/pair/triple reversals, hidden and noise separately. Method comparison: equal paired learning episode IDs and pre-feedback prediction errors; no return fed to the meta-learner except the actual exercise labels. Measure elapsed decisions and price as outcomes, not held fixed. Local teacher is the pinned offline model cache; only observations without test labels queried.',
 gates:'Count seeds, not episodes. On hidden and noise combined, learned cost beats both always and never by >.005 and majority wins; buys >70% helpful and <30% noise pooled. Under reversals, improve final risk by >.05 vs noRevision. Adaptive vs static: lower mean Brier by >.01 with majority wins, no loss >.01 in first four episodes of a channel change. Teacher: report asked, verified, adopted and Brier without requiring benefit. No assertion of open-ended reasoning.'};
const sources=['field_trial.cjs','teacher_output.json','agency.js','habitat.js','credit.js','student.js','school.js','english.js','inquiry_world.js','scientist.js','check_inquiry.js','retention.js','plastic.js','transfer.js','../neuro/circuit.js'];
const table=A.json('teacher_output.json').prob_an;
function one(seed){
 const root=H.birth(seed);while(root.world.puzzle.index<spec.warm){H.step(root);assert(root.t<50000);}
 const start=Math.ceil(root.world.round/16),end=(start+64)*16,firstCount=root.world.counts[root.world.subjects.indexOf(0)],row={seed,t:root.t,start};
 let key='';
 for(const arm of spec.conditions){
  const q=structuredClone(root),opt={};if(arm==='always'||arm==='never')opt.sensor=+(arm==='always');
  if(arm==='noRevision')opt.noRevision=true;
  if(arm==='static')opt.method='static';
  if(arm==='teacher')opt.provider=word=>Number.isFinite(table[word])?+(table[word]>=.5):null;
  const results=[],methods=[],after=[],words=[];let purchases=0;
  while(results.length<spec.test||q.world.round<end||words.length<128){
   const w=q.world,a=w.puzzle,i=w.round;assert(q.t-root.t<50000);
   // Final observation: keep a private copy of pre-answer state for scoring. The production clock clears a completed puzzle.
   let last=null;
   if(results.length<spec.test&&a.world.remaining===1){
    const visible=H.visible(w,q.t),motor=B.action(q.brain,visible,w.balance);
    if(motor.glyph===3)last=structuredClone(q.brain.inquiry);
   }
   const {event,choice}=H.step(q,opt);
   if(event.kind==='sensor')purchases++;
   if(event.kind==='word'&&w.subjects[choice.glyph]===0&&words.length<128)words.push((event.p-event.y)**2);
   if(event.kind==='method'&&i>=16*start&&i<end){
     const e=(event.p-event.y)**2;methods.push(e);if(Math.floor(i/16)%32<4)after.push(e);
   }
   if(last){
    assert.equal(event.kind,'probe');Q.learn(last,event.x,event.y,{locked:!!opt.noRevision});
    assert.equal(a.world.remaining,0);
    const opened=+(a.world.visible===4);
    const risk=A.mean(Array.from({length:16},(_,v)=>(Q.report(last,v%(1<<a.world.visible)).p-W.grade(a.world,v))**2));
    results.push({risk,kind:a.kind,opened});
   }
  }
  assert.equal(methods.length,1024);assert.equal(after.length,128);assert.equal(results.length,32);
  const ids=results.map(r=>r.kind).join();if(key)assert.equal(ids,key);key=ids;
  const hidden=results.filter(r=>r.kind==='hidden'),noise=results.filter(r=>r.kind==='noise'),volatile=results.filter(r=>r.kind==='hidden'||r.kind==='noise'),flip=results.filter(r=>!volatile.includes(r));
  assert(volatile.length&&flip.length);
  const trust=q.brain.advice[root.world.subjects.indexOf(0)];
  row[arm]={steps:q.t-root.t,sensorCost:A.mean(volatile.map(r=>r.risk+.06*r.opened)),recovery:A.mean(flip.map(r=>r.risk)),
    helpful:host(hidden),noise:host(noise),changed: A.mean(after),method:A.mean(methods),words:A.mean(words),startAt:firstCount,purchases,trust};
 }
 return row;
}
function host(a){return [a.reduce((s,r)=>s+r.opened,0),a.length];}
if(!A.plan('field_trial',sources,spec))process.exit(0);
const rows=[];for(let seed=spec.seeds[0];seed<=spec.seeds[1];seed++)rows.push(one(seed));
const paired=(arm,k)=>A.paired(rows.map(r=>r[arm][k]-r.own[k]));
const rate=k=>{const a=rows.map(r=>r.own[k]);return A.mean(a.map(r=>r[0]))/A.mean(a.map(r=>r[1]));};
const metrics={always:paired('always','sensorCost'),never:paired('never','sensorCost'),recovery:paired('noRevision','recovery'),method:paired('static','method'),changed:paired('static','changed'),teacher:paired('teacher','words'),helpful:rate('helpful'),noise:rate('noise')};
const summary=Object.fromEntries(spec.conditions.map(arm=>[arm,{...Object.fromEntries(['steps','sensorCost','recovery','method','changed','words'].map(k=>[k,A.mean(rows.map(r=>r[arm][k]))])),trust:Object.fromEntries(['seen','agree','adopt'].map(k=>[k,A.mean(rows.map(x=>x[arm].trust[k]))]))}]));
const gates={sensor:[metrics.always,metrics.never].every(x=>x.mean>.005&&x.up>64)&&metrics.helpful>.7&&metrics.noise<.3,revise:metrics.recovery.mean>.05,method:metrics.method.mean>.01&&metrics.method.up>64&&metrics.changed.mean>=-.01};
A.save('field_trial',{metrics,summary,gates,rows});console.log(metrics,gates,summary.own,summary.teacher);
