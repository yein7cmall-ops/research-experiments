'use strict';
const A=require('./archive.cjs'),I=require('./scientist'),W=require('./inquiry_world'),assert=require('node:assert/strict');
const plan={seeds:[23001,23128],types:['single','pair','triple','hidden','noise'],arms:['active','denied','random','sequence','noRevision','counterOff','alwaysMore'],
 task:'32 cost units; experiment costs one; extra sensor costs three. First 4 measurements all have A=B. Concealed D varies independently in inaccessible trials. Reversal after spending 20 units (no signal to learner), even if an unlock would straddle it. Measure at equal spend, not equal queries. Random and sequence arms use the same learned sensor-purchase rule but replace motor choice of stimulus. No access to scores, kind, seed or reward schedule by the neural module.',
 gate:'Mean full-input Brier at expenditure 20 before reversal on hidden must beat denied and random; mean final loss on three visible deterministic families must beat noRevision. Noise excess must be <0.03. No generalization claim beyond programmable parity feature family. Report wasted unlocks on noise separately, and compare to simple sequence.',
 caveat:'This is a fixed compositional feature basis with an engineered conflict trigger. It does not invent a sensor. Inquiry, reversal and calibration measured separately. The 4th sensor is offered even when useless.'};
function risk(w,s){let loss=0;for(let i=0;i<16;i++){const p=I.predict(s,i&((1<<s.width)-1)).p;loss+=(p-W.grade(w,i))**2;}return loss/16;}
function run(seed,kind,arm,log=false){
 const w=W.create(seed,kind),s=I.create(),events=[];
 let z=seed^0x13c6f36f;function sample(){z=(Math.imul(z,22695477)+1)>>>0;return z>>> (32-s.width);}
 let opened=-1,pre,initial,post,delayed,flip=false,firstProbe=null;let n=0;
 while(w.remaining){
  const view=W.publicView(w);
  if(view.paid===20&&!flip){pre=risk(w,s);W.reverse(w);post=risk(w,s);flip=true;}
  if(view.paid===4)initial=risk(w,s);
  const q=I.decision(s,view,{blind:arm==='denied',noQuery:arm==='counterOff'});
  const sensor=(q.action==='sensor'||(arm==='alwaysMore'&&s.width===3))&&n>=4&&!(view.paid<20&&view.paid>17);
  if(sensor){assert(W.unlock(w));I.senseMore(s);opened=view.paid;if(log)events.push({spent:view.paid,open:true});continue;}
  const x=n<4?[0,3,4,7][n]:arm==='random'?sample():arm==='sequence'?n%(1<<s.width):q.x??s.next;
  if(n===4)firstProbe=Number((x&1)!==(x>>1&1));
  const before=I.predict(s,x);const y=W.ask(w,x);const old=s.epochs;
  const actual=I.learn(s,x,y,{noRevise:arm==='noRevision'});assert.equal(before.p,actual.p);
  if(log)events.push({spent:view.paid,x,y,p:before.p,latency:before.latency,width:s.width,reset:s.epochs!==old});
  n++;
 }
 assert(flip);const final=risk(w,s);
 return {initial,pre,post,final,opened:+(opened>=0),firstProbe,n,epochs:s.epochs,...(log?{events}: {})};
}
if(!A.plan('inquiry',['inquiry.cjs','scientist.js','inquiry_world.js','../neuro/circuit.js'],plan))process.exit(0);
const metrics=['initial','pre','post','final','opened','firstProbe','n','epochs'];const rows=[],avg={},examples={};
for(const type of plan.types){
 const group=[];
 for(let seed=plan.seeds[0];seed<=plan.seeds[1];seed++)group.push({seed,type,...Object.fromEntries(plan.arms.map(arm=>[arm,run(seed,type,arm)]))});
 rows.push(...group);avg[type]=Object.fromEntries(plan.arms.map(arm=>[arm,Object.fromEntries(metrics.map(k=>[k,A.mean(group.map(r=>r[arm][k]))]))]));examples[type]=run(plan.seeds[0],type,'active',true);
}
const h=avg.hidden;const gates={extraInformation:h.active.pre<h.denied.pre,query:h.active.pre<h.random.pre,revision:plan.types.slice(0,3).every(k=>avg[k].active.final<avg[k].noRevision.final),noise:avg.noise.active.final<.03};
A.save('inquiry',{avg,rows,gates,examples});console.table(plan.types.map(k=>{const r=avg[k];return {k,pre:r.active.pre,random:r.random.pre,denied:r.denied.pre,sequence:r.sequence.pre,open:r.active.opened,final:r.active.final,noRev:r.noRevision.final};}));console.log(gates);
