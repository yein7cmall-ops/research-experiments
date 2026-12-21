'use strict';
const R=require('./resident'),Vault=require('./vault'),A=require('./archive.cjs'),assert=require('node:assert/strict'),fs=require('node:fs');
const names=['resident.js','vault.js','student.js','school.js','english.js','scientist.js','check_inquiry.js','inquiry_world.js','plastic.js','transfer.js','../neuro/circuit.js'];
function run(id,until,opts={}){
 const {seed=21001,history=1,signal='none',from=0,teacher=false,parent=null}=opts;
 const dir=n=>{if(!/^[a-z][a-z0-9_]{0,40}$/.test(n))throw Error('invalid run name');return A.file('state_'+n);};
 if(!Number.isSafeInteger(until)||until<0||until>10000000||!Number.isSafeInteger(from)||from<0||from>until)throw RangeError('range');
 const pins=Object.fromEntries(names.map(n=>[n,A.digest(n)]));
 const options=teacher?{provider:word=>{const p=advice[word];return Number.isFinite(p)?Number(p>=.5):null;}}:{};
 const advice=teacher?A.json('teacher_output.json').prob_an:null;
 if(teacher)pins['teacher_output.json']=A.digest('teacher_output.json');
 const manifest={v:1,pins,seed,history,signal,parent,from};
 let original=null;
 if(parent){assert.notEqual(id,parent);const parentPath=dir(parent);const m=A.json(parentPath+'/identity.json').identity;
  assert.deepEqual(m.pins,pins);assert.equal(m.seed,seed);assert.equal(m.history,history);
  original=Vault.open(parentPath,m).read(from);assert.equal(original.t,from);
 }
 const db=Vault.open(dir(id),manifest);let q=db.latest();
 if(!q){q=original||R.birth(seed,history);if(signal!=='none')R.feedbackEvent(q,signal);db.save(q.t,q);}
 if(q.t>until)throw Error('use a new branch rather than overwrite');
 const initial=q.t;
 let digest=db.save(q.t,q);
 while(q.t<until){
   const next=Math.min(until,q.t+4096);const prev=structuredClone(q);
   while(q.t<next)R.step(q,options);
   const stats=R.stats(q);assert.equal(stats.visits.reduce((a,b)=>a+b),q.t);assert.equal(q.world.pending.length,Math.min(q.t,3));
   digest=db.save(q.t,q);assert.deepEqual(q,db.read(q.t));
   if(next===until||initial===prev.t){while(prev.t<next)R.step(prev,options);assert.deepEqual(q,prev);}
   if(fs.existsSync(dir(id)+'/STOP'))break;
 }
 const out={id,initial,until:q.t,digest,stats:R.stats(q)};console.log(JSON.stringify(out));return out;
}
if(require.main===module){const [id='subject',t='32768',action='none',parent,from='0',teacher='off']=process.argv.slice(2);run(id,Number(t),{signal:action,from:Number(from),parent:parent==='-'?null:parent,teacher:teacher==='on'});}
module.exports={run};
