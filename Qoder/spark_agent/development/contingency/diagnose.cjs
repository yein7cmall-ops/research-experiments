'use strict';
// Post-hoc, paired fault isolation only. Never changes the archived main states.
const A=require('../archive.cjs'), W=require('./bench.cjs'),B=require('./agent.cjs'),{stage}=require('./trial.cjs');
const second=require('./second.cjs'),assert=require('node:assert/strict'),Z=require('node:zlib');
const base='contingency/',result=A.json(base+'study_results.json');
assert.deepEqual(A.json(base+'controller_lock.json'),require('./lock.cjs')());
assert.equal(A.digest(base+'study_plan.json'),result.plan);
const rows=[];
for(const shard of result.shards){
  const bytes=Z.gunzipSync(A.read(shard.file));assert.equal(A.hash(bytes),shard.rawSHA);
  for(const r of JSON.parse(bytes)){
    const w=W.build(r.seed),x=W.build(r.seed+300000,second),s=B.birth();
    for(const live of [w.original,w.other])stage(s,w,live,r.seed);
    assert.equal(A.hash(JSON.stringify(s)),r.stages[2].start);
    const p=s.panels[x.original];let possible=0;
    for(let i=0;i<8;i++)for(let j=0;j<i;j++){
      const mask=(1<<i)|(1<<j);
      for(const bits of new Set(x.outcomes.flat().map(y=>y&mask)))if(!p.seen.some((v,y)=>v&&(y&mask)===bits))possible++;
    }
    const out={seed:r.seed,possible,full:p.rows.slice(0,16).every(o=>o.n>0),normal:r.stages[2].real.plans,fresh:r.fresh.real.plans};
    for(const change of ['recentOnly','forgetJoint','forgetModel','forgetBoth']){
      const q=structuredClone(s);
      for(const panel of Object.values(q.panels)){
        if(['recentOnly','forgetBoth'].includes(change))panel.seen.fill(0);
        if(change!=='recentOnly')for(const row of panel.rows.slice(0,change==='forgetJoint'?16:25)){row.n=0;row.w.fill(0);}
      }
      // After an artificial seen-list deletion its own novelty checks are NOT evidence.
      // Keep an independent, unedited lifetime ledger, including new observations.
      const ledger=p.seen.slice();let n=0,first=0,novel=0;
      for(let step=0;step<512;step++){
        const dice=W.sources(r.seed,q.t),e=B.choose(q,dice.ports,dice.random);
        const y=W.emit(x,x.original,e,dice);
        if(e.id===x.original){
          const g=e.goal;
          if(g&&!g.tries){
            n++;first+=+B.satisfied(g,y);
            const known=[...Array(8).keys()].filter(i=>g.mask>>i&1).every(i=>ledger.some((v,z)=>v&&((z^g.bits)>>i&1)===0));
            novel+=+(known&&!ledger.some((v,z)=>v&&B.satisfied(g,z)));
          }
          ledger[y]=1;
        }
        B.observe(q,y);
      }
      out[change]={n,first,new:novel,model:require('./effects.cjs')(q,x,x.original).improve};
    }
    rows.push(out);
  }
}
const summary={n:rows.length,reachable:rows.filter(r=>r.possible).length,total:rows.reduce((s,r)=>s+r.possible,0),full:rows.filter(r=>r.full).length,
  normal:rows.filter(x=>x.normal).length,fresh:rows.filter(x=>x.fresh).length};
for(const key of ['recentOnly','forgetJoint','forgetModel','forgetBoth']){
  summary[key]={coverage:rows.filter(x=>x[key].n).length,novel:rows.filter(x=>x[key].new).length,
    plans:rows.reduce((s,r)=>s+r[key].n,0),first:rows.reduce((s,r)=>s+r[key].first,0),meanImprovement:A.mean(rows.map(x=>x[key].model))};
}
console.log(summary);
console.log(A.retain(base+'diagnosis.json',{scope:'Exploratory destructive edits on clones at device change, not a controller improvement. Recent-only clears the seen list, not predictive memories. Only novel counts pairs absent in entire prior life on this port.',parent:A.digest(base+'study_results.json'),script:A.digest(base+'diagnose.cjs'),summary,rows}));
