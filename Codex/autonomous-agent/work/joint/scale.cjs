'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const {generate,execute}=require('./run.cjs'),{create}=require('./learner.cjs');
const {paired}=require('../experiment/run.cjs');
const choices=[.25,.5,1,2,4];
const code=(seed,name)=>crypto.createHash('sha256').update('axes/'+seed+'/'+name).digest().readUInt32LE(0);
const scale=(seed,name)=>choices[code(seed,name)%choices.length];
function spans(seed,id){
  const s=generate(seed,id==='short'?'short':'main');
  const factors=Array.from({length:8},(_,i)=>scale(seed,'track'+i));
  for(const row of s.rows){
    for(let i=0;i<8;i++){
      const g=id==='normal'?1:id==='drift'&&row.phase>=2?1/factors[i]:
         id==='random'?choices[(code(seed,'row'+row.t+'-'+i)%5)]:factors[i];
      row.x[2*i]*=g;row.x[2*i+1]*=g;
    }
  }
  return {...s,factors};
}
const methods={zero:null,pair:'pair',known:'short',old:'learned',reliable:'calibrated',half:'half'};
function trial(seed,id){
  const {rows,num,durations,factors}=spans(seed,id),r={seed,num,durations,factors};
  for(const [m,mode] of Object.entries(methods)){
    const a=m==='zero'?{step:({attempt})=>{attempt(1);return {action:1,state:'zero'};}}:create({mode});
    const z=r[m]={miss:0,reads:0,learn:0,driftMiss:0,driftReads:0};
    for(const row of rows){
      const o=execute(a,row);
      z.miss+=o.miss;z.reads+=o.reads;z.learn+=+(o.state==='learning');
      if(row.phase>=2){z.driftMiss+=o.miss;z.driftReads+=o.reads;}
    }
    z.loss=(z.miss+.07*z.reads)/num;
  }
  return r;
}
const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
function main(){
  const out={};
  for(const id of ['scaled','normal','drift','random','short']){
    const data=Array.from({length:128},(_,i)=>trial(3601+i,id)),scores={},differences={};
    for(const m of Object.keys(methods)){
      scores[m]={loss:mean(data.map(r=>r[m].loss)),error:mean(data.map(r=>r[m].miss/r.num)),
        reads:mean(data.map(r=>r[m].reads/r.num)),learn:mean(data.map(r=>r[m].learn))};
      if(m!=='reliable')differences['reliable-'+m]=paired(data.map(r=>r.reliable.loss-r[m].loss));
    }
    out[id]={scores,differences,data};console.log(id);console.table(scores);console.log(differences['reliable-half']);
  }
  fs.writeFileSync(path.join(__dirname,'scale.json'),JSON.stringify(out)+'\n');
}
if(require.main===module)main();
module.exports={spans,methods,trial};
