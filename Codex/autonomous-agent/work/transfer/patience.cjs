'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {scenario}=require('./growth.cjs'),{paired}=require('../experiment/run.cjs');
const base={source:true,memory:true,expand:true};
const variants={fast:base,patient:{...base,patient:true},fullPatient:{memory:true,patient:true}};
const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
const results={};
for(const price of [0,.01,.05]){
  const raw=Array.from({length:128},(_,i)=>scenario(2201+i,price,variants));
  const data=raw.map(x=>{
    const row={seed:x.seed,n:x.lengths.reduce((s,v)=>s+v,0)};
    for(const id of ['same','flip']){
      const dst=row[id]={};
      for(const m of Object.keys(variants)){
        const z=x[id].scores[m];
        assert.equal(z.reads,row.n*16);
        dst[m]={miss:z.miss,reject:z.events.filter(e=>e.kind==='reject').length,first24:z.phases[3].first24,
          recover:z.phases[2].delay,expansions:z.expansions};
      }
    }
    return row;
  });
  const summary={};
  for(const id of ['same','flip']){
    const z=summary[id]={};
    for(const m of Object.keys(variants)){
      const list=data.map(r=>r[id][m]);
      z[m]={n:data.reduce((s,r)=>s+r.n,0),miss:list.reduce((s,r)=>s+r.miss,0),
        error:mean(data.map(r=>r[id][m].miss/r.n)),reject:mean(list.map(b=>b.reject)),
        resolved:list.filter(b=>b.recover!==null).length,return24:mean(list.map(b=>b.first24))};
    }
    for(const b of ['fast','fullPatient'])z['patient-'+b]=paired(data.map(r=>(r[id].patient.miss-r[id][b].miss)/r.n));
  }
  results[price]={summary,data};console.log(price,summary.flip);
}
fs.writeFileSync(path.join(__dirname,'patience.json'),JSON.stringify(results)+'\n');
