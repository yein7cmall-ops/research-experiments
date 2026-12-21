'use strict';
const fs=require('node:fs'),p=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const {isMainThread,Worker,workerData,parentPort}=require('node:worker_threads');
const L=require('./life'),F=require('./field'),O=require('./organism'),C=require('../neuro/circuit'),B=require('../growth/brain'),E=require('../growth/exam');
const digest=x=>crypto.createHash('sha256').update(x).digest('hex');
const pins=Object.fromEntries(['study.cjs','field.js','organism.js','life.js','../growth/brain.js','../neuro/circuit.js','../growth/exam.js'].map(n=>[n,digest(fs.readFileSync(p.resolve(__dirname,n)))]));
const arms=['active','noGate','noRevision','even','noEnergy','cutReturn','frozen','priorNeural','priorTable','evenNoGate','evenPriorNeural'];
const spec={version:1,pins,arms,seeds:[13101,13228],domains:L.domains,steps:384,prefix:72,sharedAgain:192,interventions:[73,366],
 primary:'Site 0 pre-update all-eight-state mean Brier during 193..288, same field seeds, both histories then 4 contexts averaged per seed; lower better. Stable task site 1 and excess over 0.25 at noise site 2 in 289..384. Each arm runs alone. CPU; no LLM. Energy is a soft cost signal, not survival. Legacy agents do not use energy. Round-robin arms see identical trajectories of actions, inputs, feedback and rewards.',
 gate:'Do not call the new system a general improvement unless all 128-seed mean risks on primary and noise beat both priorNeural and priorTable, primary beats even, stable damage vs priorNeural <=0.01. Report each failure. No win claims from the diagnostic tests.',
 causal:'First 32 seeds, first context, B only. Full 73..366 inclusive. For each event: both feedback alternatives, exchange only signed weights in both recipient backgrounds. No new writes; require identical action sequences up to natural revisit within 12 steps, tick/site/observation/target equal. Then no new action feedback in next six steps. Count increased prediction in both and changed action within each pair. Cut feedback on revisit only too: within-pair action effect must disappear while prediction stays. Report timing ties separately; windows dependent.',
 intervention:'First context, first visit to site 0 on or after step 73, regardless of result. Replay full normal future versus one feedback flipped. Distinct from isolated weight exchange. Score natural twins on common site/input, paired differences vs non-intervened prefix control. No cherry picking.',
 limits:'Shared synthetic rule family, no claim of personality, consciousness, self-created goals, broad transfer or FPGA evidence. Branch-specific resource balance is an additional causal path. Fixed cost prior, not cost discovery.'};
const mean=a=>a.reduce((x,y)=>x+y,0)/a.length;
function episode(seed,side,domain,arm){
 const world=F.create(seed),old=arm==='priorTable',prior=arm==='priorNeural'||arm==='evenPriorNeural',even=arm.startsWith('even');
 const s=old?B.create():prior?C.init():O.create();
 const flags={noGate:arm==='noGate'||arm==='evenNoGate',noRevision:arm==='noRevision',noEnergy:arm==='noEnergy',cutReturn:arm==='cutReturn',freeze:arm==='frozen'};
 function grade(j){const target=[domain[1],'b^c','noise'][j];return E.grade(target,x=>old?B.predict(s,j,x):prior?C.response(s,j,x).p:O.read(s.sites[j],4*x.a+2*x.b+x.c,flags).p).excess;}
 const m={early:0,late:0,stable:0,noise:0,energy:0,empty:0,noiseVisits:0,spent:0,rewards:0,visits0:0};
 for(let t=0;t<384;t++){
  if(t>=192&&t<288)m.early+=grade(0)/96;
  if(t>=288){m.late+=grade(0)/96;m.stable+=grade(1)/96;m.noise+=grade(2)/96;}
  const sense=j=>F.sense(world,j),answer=j=>{const r=F.settle(world,j,L.law(j,t,side,domain));m.spent+=r.cost;m.rewards+=r.due;return r.y;};
  if(even)flags.forced=t%3;
  const r=old?B.runOne(s,'active',sense,answer):prior?C.observe(s,sense,answer,even?{blockMotor:7^(1<<(t%3))}:{}):O.observe(s,world.energy,sense,answer,flags);
  assert(world.t===t+1&&(!even||r.j===t%3));m.noiseVisits+=+(r.j===2);m.visits0+=+(r.j===0);m.empty+=+(world.energy===0);m.energy+=world.energy/384;
 }
 return m;
}
function combine(a){return Object.fromEntries(Object.keys(a[0]).map(k=>[k,mean(a.map(x=>x[k]))]));}
function fork(seed,doSwap){
 const a=L.create(seed),b=L.create(seed),domain=spec.domains[0];let edited=null,editAt=0,firstAction=null,swapSample=null,neg=null;
 const m={naturalChanges:0,matched:0,predictionDifferences:0,editChanges:0,editCommon:0,editPredictionDiff:0,energyInfluence:0};
 const c={tested:0,matched:0,shifted:0,effect:0,unique:0,immediate:0,leak:0};
 for(let i=0;i<384;i++){
  if(doSwap&&i>=72&&i<366){
   c.tested++;const v=L.transfer(b,domain);
   if(v.match){
    c.matched++;const cut=L.transfer(b,domain,true);
    assert(cut.match);assert.deepEqual(v.paths.map(x=>x.p),cut.paths.map(x=>x.p));
    c.leak+=+cut.diffs.some(n=>n>=0);c.shifted+=+v.shifted;c.effect+=+v.effect;c.unique+=+v.unique;c.immediate+=+(v.effect&&v.diffs.every(n=>n===0));
    if(!swapSample&&v.unique)swapSample={step:i+1};if(!neg&&v.shifted&&v.diffs.every(x=>x<0))neg={step:i+1};
   }
  }
  const j=O.race(b.brain,b.world.energy).j;
  if(!edited&&i>=72&&j===0){edited=L.copy(b);editAt=i+1;}
  m.energyInfluence+=+(O.race(b.brain,0).j!==O.race(b.brain,32).j);
  const u=L.step(a,0),v=L.step(b,1);
  if(i<72){assert.deepEqual(u,v);if(i===71)assert.deepEqual(a,b);}
  if(edited){const e=L.step(edited,1,domain,{},i+1===editAt);
   if(i+1===editAt){assert(e.p===v.p&&e.j===v.j&&e.y!==v.y);}
   else if(e.j!==v.j){m.editChanges++;if(firstAction===null)firstAction=i+1;}
   else if(e.id===v.id&&e.y===v.y){m.editCommon++;m.editPredictionDiff+=+(e.p!==v.p);}
  }
  if(i>=192){if(u.j!==v.j)m.naturalChanges++;else {assert(u.id===v.id&&u.y===v.y);m.matched++;m.predictionDifferences+=+(u.p!==v.p);}}
 }
 assert(edited&&editAt<=192);assert.equal(c.leak,0);
 return {m,c,editAt,firstAction,swapSample,neg};
}
function one(seed){
 const metrics={};for(const arm of arms){const cases=spec.domains.map(domain=>combine([0,1].map(side=>episode(seed,side,domain,arm))));metrics[arm]=combine(cases);}
 for(const k of ['spent','rewards','energy','noiseVisits'])assert(metrics.even[k]===metrics.evenNoGate[k]&&metrics.even[k]===metrics.evenPriorNeural[k]);
 return {seed,metrics,fork:fork(seed,seed<spec.seeds[0]+32)};
}
function summary(rows){
 const risks=Object.fromEntries(arms.map(k=>[k,combine(rows.map(s=>s.metrics[k]))]));
 const gain={};for(const k of arms.slice(1)){
  const delta=rows.map(r=>r.metrics[k].early-r.metrics.active.early);
  gain[k]={mean:mean(delta),wins:delta.filter(x=>x>0).length,losses:delta.filter(x=>x<0).length};
 }
 const causal=Object.fromEntries(Object.keys(rows[0].fork.c).map(k=>[k,rows.reduce((n,r)=>n+r.fork.c[k],0)]));
 for(const k of ['unique','effect'])causal[k+'Seeds']=rows.filter(r=>r.fork.c[k]>0).length;
 causal.seeds=rows.filter(r=>r.fork.c.tested>0).length;
 const cases=Object.fromEntries(Object.keys(rows[0].fork.m).map(k=>[k,rows.filter(r=>r.fork.m[k]>0).length]));
 const a=risks.active;const gates={vsNeural:a.early<risks.priorNeural.early,vsTable:a.early<risks.priorTable.early,noiseVsNeural:a.noise<risks.priorNeural.noise,noiseVsTable:a.noise<risks.priorTable.noise,vsEven:a.early<risks.even.early,stableSafe:a.stable-risks.priorNeural.stable<=.01};
 return {n:rows.length,risks,gain,causal,cases,gates,passed:Object.values(gates).every(Boolean)};
}
if(!isMainThread){for(const seed of workerData)parentPort.postMessage(one(seed));}
else{
 const dir=p.resolve(__dirname,process.argv[2]||'trial');assert.equal(p.dirname(dir),__dirname);
 const target=n=>p.join(dir,n),put=(n,o)=>fs.writeFileSync(target(n),JSON.stringify(o,null,2)+'\n',{flag:'wx'});
 if(process.argv[3]==='lock'){fs.mkdirSync(dir);put('plan.json',spec);console.log('locked',digest(fs.readFileSync(target('plan.json'))));}
 else {
 assert.deepEqual(JSON.parse(fs.readFileSync(target('plan.json'))),spec);assert(!fs.existsSync(target('results.json')));
 const seeds=Array.from({length:spec.seeds[1]-spec.seeds[0]+1},(_,i)=>i+spec.seeds[0]);const rows=[];
 for(const seed of seeds)if(fs.existsSync(target(seed+'.json'))){const r=JSON.parse(fs.readFileSync(target(seed+'.json')));assert.equal(r.seed,seed);rows.push(r);}
 const pending=seeds.filter(seed=>!rows.some(r=>r.seed===seed));
 const log=()=>{const out={at:new Date().toISOString(),seeds:rows.length,total:seeds.length,episodes:rows.length*arms.length*8,interventionPoints:rows.reduce((v,r)=>v+r.fork.c.tested,0)};fs.appendFileSync(target('progress.jsonl'),JSON.stringify(out)+'\n');if(rows.length%16===0)console.log(out);};
 const jobs=Array.from({length:Math.min(6,pending.length)},(_,k)=>new Promise((resolve,reject)=>{
   const w=new Worker(__filename,{workerData:pending.filter((_,i)=>i%6===k)});w.on('message',r=>{put(r.seed+'.json',r);rows.push(r);log();});w.on('error',reject);w.on('exit',code=>code?reject(Error('worker '+code)):resolve());
 }));
 Promise.all(jobs).then(()=>{rows.sort((x,y)=>x.seed-y.seed);assert.deepEqual(rows.map(r=>r.seed),seeds);const res=summary(rows);put('results.json',res);console.table(res.risks);console.log(res.causal,res.cases,res.gates,'passed',res.passed);});
 }
}
