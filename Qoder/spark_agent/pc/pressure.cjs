'use strict';
// A stress test prompted by the weak exposure of the first study. Never replace the first gate.
const L=require('./life'),O=require('./organism'),fs=require('node:fs'),p=require('node:path'),assert=require('node:assert/strict'),hash=require('node:crypto');
const digest=n=>hash.createHash('sha256').update(fs.readFileSync(p.resolve(__dirname,n))).digest('hex');
const plan={seeds:[14001,14128],arms:['normal','normalOff','scarce','scarceOff','scarceReverse','reverseOff'],ticks:1536,conditions:'Independent stress study. Context B then XOR. During scarcity subtract one from balance after settlement every second tick. Reversal exchanges costs 0 and 2? No: exchange the cheapest site 1 with site 2, using costs [2,3,1] instead of [2,1,3], preserving cues and reward. Off disconnects energy from the motor race. Observe steps 385..1536. Lower empty fractions (post-settlement zero) and increased selection of the actual cheap site required versus Off under BOTH prices to claim adaptive allocation. The network has no direct price feed. No revision of study.cjs.',pins:Object.fromEntries(['field.js','organism.js','life.js','pressure.cjs','../neuro/circuit.js','../growth/exam.js'].map(k=>[k,digest(k)]))};
const path=n=>p.join(__dirname,n+'.json');
function save(name,x){const body=JSON.stringify(x,null,2)+'\n';if(fs.existsSync(path(name)))assert.equal(fs.readFileSync(path(name),'utf8'),body);else fs.writeFileSync(path(name),body,{flag:'wx'});}
function run(seed,arm){
 const scarce=!arm.startsWith('normal'),reverse=arm==='scarceReverse'||arm==='reverseOff';
 const prices=reverse?[2,3,1]:[2,1,3];const off=arm.endsWith('Off');const q=L.create(seed);
 const stats={low:0,empty:0,energy:0,cheap:0,actualCost:0,choicesDueToEnergy:0};
 for(let t=0;t<plan.ticks;t++){
  const e=q.world.energy,baseline=O.race(q.brain,e,{noEnergy:true}).j;
  const row=L.step(q,1,L.domains[0],{noEnergy:off});const r=row.reward;
  const unbounded=e+1-prices[row.j]+r.due+r.event;
  q.world.energy=Math.max(0,Math.min(32,unbounded)-Number(scarce&&t%2===1));
  if(!scarce)assert.equal(q.world.energy,r.energy);
  if(t>=384){stats.low+=+(e<14);stats.empty+=+(q.world.energy===0);stats.energy+=q.world.energy;stats.cheap+=+(prices[row.j]===1);stats.actualCost+=prices[row.j];stats.choicesDueToEnergy+=+(baseline!==row.j);}
 }
 return Object.fromEntries(Object.entries(stats).map(([k,v])=>[k,v/(plan.ticks-384)]));
}
if(process.argv[2]==='lock')save('pressure_plan',plan);
else {
 assert.deepEqual(require('./pressure_plan.json'),plan);
 const rows=Array.from({length:128},(_,i)=>({seed:14001+i,...Object.fromEntries(plan.arms.map(arm=>[arm,run(14001+i,arm)]))}));
 const avg=Object.fromEntries(plan.arms.map(arm=>[arm,Object.fromEntries(Object.keys(rows[0][arm]).map(k=>[k,rows.reduce((n,row)=>n+row[arm][k],0)/rows.length]))]));
 const adaptive=[['scarce','scarceOff'],['scarceReverse','reverseOff']].every(([on,off])=>avg[on].empty<avg[off].empty&&avg[on].cheap>avg[off].cheap);
 save('pressure_results',{plan:digest('pressure_plan.json'),avg,adaptive,rows});console.table(avg);console.log({adaptive});
}
