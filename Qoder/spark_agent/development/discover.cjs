'use strict';
const A=require('./archive.cjs'),P=require('./probe'),W=require('./inquiry_world'),assert=require('node:assert/strict');
const plan={seeds:[24001,24256],arms:['active','random','sequence','blind','noRevision','always'],kinds:['single','pair','triple','hidden','noise'],
 setup:'Follow-up, not original evidence. Four correlated A=B observations, 32 cost units per episode, 3 to expose D. Common switch after 20 paid, no purchase straddling switch, no switch notification. Compare full 16-state expected excess square loss before and 12 budget units after the switch. NoRevision includes no resetting through a sensor after switch by locking sensor purchases after spend 17 for ALL arms. Report cost spent on a useless sensor and locked-arm uncertainty separately.',
 gates:'Beat both sequence and random mean pre-switch excess on hidden, beat blind on hidden, exact revision must beat noRevision on each deterministic visible task. Post-switch noise excess <0.03. Report sensor costs on noise even if criteria met. A hand-designed parity basis and pre-existing fourth sensor, not arbitrary new cause discovery.'};
function risk(w,s){return A.mean(Array.from({length:16},(_,x)=>(P.read(s,x%(1<<s.net.width)).p-W.grade(w,x))**2));}
function run(seed,kind,arm,trace=false){
 const w=W.create(seed,kind),s=P.create();let r=seed^0x5f3179b;let opening=null,pre,after,changed=false,first=null,losses=[];const rows=[];
 while(w.remaining){
  const view=W.publicView(w);
  if(!changed&&view.paid===20){pre=risk(w,s);W.reverse(w);changed=true;after=risk(w,s);}
  const act=P.choose(s,view,{blind:arm==='blind'||view.paid>17});
  if(w.t>=4&&view.paid<=17&&(act.sensor||arm==='always'&&s.net.width===3)){
   assert(W.unlock(w));P.extend(s);opening=view.paid;if(trace)rows.push({spent:opening,sensor:true});continue;
  }
  r=(Math.imul(1664525,r)+1013904223)>>>0;
  const x=w.t<4?[0,3,4,7][w.t]:arm==='random'?r>>>(32-s.net.width):arm==='sequence'?w.t%(1<<s.net.width):act.x;
  if(w.t===4)first=+((x&1)!==(x>>1&1));
  const f=P.read(s,x),y=W.ask(w,x),rev=s.rebuilds;
  assert.equal(P.observe(s,x,y,{noRevision:arm==='noRevision'}),f.p);
  if(changed)losses.push(risk(w,s));
  if(trace)rows.push({spent:view.paid,x,y,p:f.p,latency:f.latency,revision:s.rebuilds>rev,width:s.net.width});
 }
 assert.equal(losses.length,12);
 return {pre,after,final:risk(w,s),relearning:A.mean(losses),first,opened:+(opening!==null),rebuilds:s.rebuilds,...(trace?{rows}:{})};
}
if(!A.plan('discover',['inquiry_world.js','scientist.js','probe.js','discover.cjs','../neuro/circuit.js'],plan))process.exit(0);
const rows=[],summary={},examples={};
for(const k of plan.kinds){
 const group=[];for(let seed=plan.seeds[0];seed<=plan.seeds[1];seed++)group.push({seed,kind:k,...Object.fromEntries(plan.arms.map(arm=>[arm,run(seed,k,arm)]))});
 rows.push(...group);summary[k]=Object.fromEntries(plan.arms.map(arm=>[arm,Object.fromEntries(Object.keys(group[0][arm]).map(key=>[key,A.mean(group.map(r=>r[arm][key]))]))]));examples[k]=run(24001,k,'active',true);
}
const h=summary.hidden;const gates={random:h.active.pre<h.random.pre,sequence:h.active.pre<h.sequence.pre,sensor:h.active.pre<h.blind.pre,revision:plan.kinds.slice(0,3).every(k=>summary[k].active.final<summary[k].noRevision.final),noise:summary.noise.active.final<.03};
A.save('discover',{summary,gates,examples,rows});console.table(plan.kinds.map(k=>({k,...summary[k].active,rand:summary[k].random.pre,seq:summary[k].sequence.pre,blind:summary[k].blind.pre,locked:summary[k].noRevision.final})));console.log(gates);
