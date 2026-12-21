'use strict';
// A finite local background life. No listening port and no external supervisor required.
const fs=require('node:fs'),p=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const L=require('./life'),O=require('./organism');
const root=p.resolve(__dirname,process.argv[2]||'endurance');
if(p.dirname(root)!==__dirname)throw Error('output must be in the run directory');
const total=Number(process.argv[3]||1048576),chunk=4096;
assert(Number.isSafeInteger(total)&&total>0&&total<=10000000);
const name=n=>p.join(root,n),hash=x=>crypto.createHash('sha256').update(x).digest('hex');
const pins=Object.fromEntries(['long.cjs','organism.js','field.js','life.js','../neuro/circuit.js','../growth/exam.js'].map(k=>[k,hash(fs.readFileSync(p.resolve(__dirname,k)))]));
const save=(n,v)=>{fs.writeFileSync(name(n+'.tmp'),JSON.stringify(v)+'\n');fs.renameSync(name(n+'.tmp'),name(n));};
const resume=process.argv.includes('--resume');
let state=L.create(12201),completed=0,checkpoints=0;
if(!resume){fs.mkdirSync(root);save('plan.json',{seed:12201,chunk,total,pins,description:'Endurance only; fixed final context after tick 192. Count both learning and exhausted-resource states; do not treat steps as independent subjects.'});}
else {
 const plan=JSON.parse(fs.readFileSync(name('plan.json')));assert.deepEqual(plan.pins,pins);assert.equal(total,plan.total);
 const last=JSON.parse(fs.readFileSync(name('current.json')));state=last.state;completed=state.brain.t;checkpoints=last.checkpoints;assert.equal(last.digest,hash(JSON.stringify(state)));
}
const start=performance.now(),begin=completed;
while(completed<total){
 const prev=L.copy(state),stop=Math.min(total,completed+chunk);
 const counts=[0,0,0];let empty=0,shocks=0,flips=0,same=0,low=0,last=-1,revisions=0,nonTie=0;
 const recent=[];
 for(let i=completed;i<stop;i++){
   const r=L.step(state);assert.equal(r.at,i);assert(r.p>=0&&r.p<=1);assert(r.reward.energy>=0&&r.reward.energy<=32);
   counts[r.j]++;empty+=Number(r.reward.energy===0);low+=Number(r.energy<14);shocks+=Number(r.reward.event!==0);same+=Number(last===r.j);last=r.j;
   flips+=Number(r.before!==r.after);revisions+=Number(r.revised);nonTie+=Number(r.motor.latency.filter(v=>v===Math.min(...r.motor.latency)).length===1);
   if(i>=stop-24)recent.push(r);
 }
 const digest=hash(JSON.stringify(state));
 if(checkpoints%16===0||stop===total){for(let i=completed;i<stop;i++)L.step(prev);assert.equal(hash(JSON.stringify(prev)),digest);}
 checkpoints++;completed=stop;
 const status={time:new Date().toISOString(),step:completed,total,completed:completed===total,checkpoints,rate:Math.round(1000*(completed-begin)/(performance.now()-start)),digest,counts,empty,shocks,flips,same,low,revisions,nonTie,energy:state.world.energy,risks:[L.risk(state,0,'a^b'),L.risk(state,1,'b^c'),L.risk(state,2,'noise')]};
 save('current.json',{...status,state,recent});
 fs.appendFileSync(name('chunks.jsonl'),JSON.stringify(status)+'\n');
 if(completed===total||checkpoints%64===0||checkpoints===1)console.log(completed,total,status.rate,'steps/s',digest.slice(0,10));
 if(fs.existsSync(name('STOP')))break;
}
