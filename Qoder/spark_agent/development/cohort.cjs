'use strict';
// node cohort.cjs demo | new NAME SEED | run NAME UNTIL | live NAME | branch PARENT STEP CHILD OP | show NAME [STEP] | verify NAME
const fs=require('node:fs'),assert=require('node:assert/strict'),path=require('node:path');
const A=require('./archive.cjs'),V=require('./vault'),H=require('./habitat'),W=require('./inquiry_world');
const files=['cohort.cjs','archive.cjs','vault.js','habitat.js','agency.js','credit.js','student.js','school.js','english.js','inquiry_world.js','scientist.js','check_inquiry.js','retention.js','plastic.js','transfer.js','../neuro/circuit.js'];
const pins=Object.fromEntries(files.map(f=>[f,A.digest(f)]));
const stamp=v=>A.hash(JSON.stringify(v,(_,a)=>a&&typeof a==='object'&&!Array.isArray(a)?Object.fromEntries(Object.keys(a).sort().map(k=>[k,a[k]])):a));
function dir(id){if(!/^[a-z][a-z0-9_]{0,30}$/.test(id))throw Error('name');return A.file('life_'+id);}
function number(n){if(!Number.isSafeInteger(n)||n<0||n>1e10)throw RangeError('step');return n;}
function open(id){
 const d=dir(id),identity=A.json(path.join(d,'identity.json')).identity;
 assert.equal(identity.name,id);assert.deepEqual(identity.pins,pins);
 const opts={};if(identity.teacher){assert.equal(A.digest('teacher_output.json'),identity.teacher);const table=A.json('teacher_output.json').prob_an;
  opts.provider=word=>Number.isFinite(table[word])?+(table[word]>=.5):null;}
 if(identity.readCut)opts.cutSocial=true;
 return {d,identity,db:V.open(d,identity),opts};
}
function inspect(q){return {step:q.t,locked:q.locked,balance:q.world.balance,subjects:q.world.subjects,visits:q.brain.motor.map(x=>x.use),traces:q.brain.motor.map(x=>+x.social.toFixed(5)),opened:q.brain.opened,revised:q.brain.revisions,methodUpdates:q.brain.method.round,advice:q.brain.advice.map(a=>[a.seen,a.agree,a.adopt]),digest:stamp(q)};}
function initial(seed,history,phase){
 const q=H.birth(seed);if(history!==null){H.condition(q,history);H.lock(q,phase);}return q;
}
function initialize(id,seed,history=null,phase=0){
 const q=initial(seed,history,phase),identity={name:id,version:3,seed,history,phase,pins,teacher:null,readCut:false,from:0,parent:null};
 const db=V.open(dir(id),identity);db.save(0,q);return inspect(q);
}
function advance(q,until,opts){number(until);if(q.t>until)throw Error('rewind by making a new branch');while(q.t<until)H.step(q,opts);return q;}
function at(h,t){
 number(t);const boundaries=h.db.steps();if(t>boundaries.at(-1)||t<boundaries[0])throw RangeError('no recorded history at step '+t);
 const i=boundaries.findLast(k=>k<=t);return advance(h.db.read(i),t,h.opts);
}
function apply(q,op){
 if(q.locked){H.deliver(q,op);return;}
 switch(op){
 case 'same':return;
 case 'forget':for(const m of q.brain.motor)m.social=0;break;
 case 'reverse':if(!q.world.puzzle.world.mask)throw Error('cannot reverse pure noise');W.reverse(q.world.puzzle.world);break;
 case 'removeReading':case 'teacher':case 'offline':break;
 case 'eraseLastWord':{
  const word=q.log.findLast(r=>r.event.kind==='word');if(!word)throw Error('no recent word');
  const j=word.choice.glyph;const keys=require('./student').features(word.event.word);
  for(const k of keys)delete q.brain.language.sites[j].w[k];break;}
 default:throw Error('unknown intervention');
 }
 q.events.push({at:q.t,op});
}
function branch(parent,from,id,op){
 if(parent===id)throw Error('distinct names required');const h=open(parent),q=at(h,from),origin=stamp(q);
 const m=h.identity;apply(q,op);
 const teacher=op==='teacher'?A.digest('teacher_output.json'):op==='offline'?null:m.teacher;
 const identity={name:id,version:3,pins,seed:m.seed,parent,from,op,origin,teacher,readCut:op==='removeReading'||m.readCut};
 const db=V.open(dir(id),identity);db.save(from,q);assert.equal(stamp(at(h,from)),origin);return inspect(q);
}
function run(id,until,verbose=false){
 const h=open(id),q=h.db.latest();number(until);if(q.t>until)throw Error('would rewind history');
 while(q.t<until&&!fs.existsSync(path.join(h.d,'STOP'))){
  const next=Math.min(until,q.t+4096);advance(q,next,h.opts);h.db.save(q.t,q);assert.deepEqual(h.db.read(q.t),q);
  if(verbose)console.log(JSON.stringify(inspect(q)));
 }
 return inspect(q);
}
function verify(id){
 const h=open(id),m=h.identity,steps=h.db.steps();assert.equal(steps[0],m.from);
 const q=m.parent?at(open(m.parent),m.from):initial(m.seed,m.history,m.phase);
 if(m.parent){assert.equal(stamp(q),m.origin);apply(q,m.op);}
 for(const step of steps){advance(q,step,h.opts);assert.deepEqual(q,h.db.read(step));}
 return {id,boundaries:steps.length,from:m.from,until:q.t,verified:stamp(q)};
}
function demo(){
 initialize('answer',43001,'positive',1);const result={};
 for(const arm of ['neutral','signal','explain','inverse']){
  branch('answer',0,arm,arm);result[arm]=run(arm,65536);
 }
 branch('signal',192,'without_trace','removeReading');run('without_trace',65536);
 branch('signal',1719,'identical','same');run('identical',65536);assert.deepEqual(open('identical').db.latest(),open('signal').db.latest());
 branch('neutral',0,'external','teacher');result.external=run('external',65536);
 initialize('newborn',43002);result.newborn=run('newborn',65536);
 for(const id of ['answer','neutral','signal','explain','inverse','without_trace','identical','external','newborn'])console.log(verify(id));
 return result;
}
function live(id){
 const h=open(id);if(h.db.latest().locked)throw Error('supply feedback before running');
 let stop=false;process.once('SIGINT',()=>{stop=true;});
 const tick=()=>{
  if(stop||fs.existsSync(path.join(h.d,'STOP')))return;
  const stats=run(id,h.db.steps().at(-1)+4096);console.log(JSON.stringify(stats));
  if(!stop)setTimeout(tick,30000);
 };
 console.log('4096 steps per checkpoint, then 30 s rest. Ctrl+C or create',path.join(h.d,'STOP'),'to stop.');tick();
}
if(require.main===module){const [cmd,id,n,child,op]=process.argv.slice(2);let output;
 switch(cmd){case 'demo':output=demo();break;case 'new':output=initialize(id,Number(n));break;case 'run':output=run(id,Number(n),true);break;
 case 'live':live(id);break;case 'branch':output=branch(id,Number(n),child,op);break;case 'show':{const h=open(id);output=inspect(n===undefined?h.db.latest():at(h,Number(n)));break;}
 case 'verify':output=verify(id);break;default:throw Error('use demo, new, run, live, branch, show or verify');}
 if(output)console.log(JSON.stringify(output));
}
module.exports={open,initialize,run,branch,at,verify,inspect};
