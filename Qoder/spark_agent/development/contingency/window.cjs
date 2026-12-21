'use strict';
// Follow-up to the saturation counterexample. Not part of the original experiment.
// Keep lifetime novelty, motivation and predictions. Let proposal/planning alone
// consult a sliding population of motor samples. Never notify it of a change of world.
const B=require('./agent.cjs'), W=require('./bench.cjs'),effects=require('./effects.cjs');
const assert=require('node:assert/strict'),A=require('../archive.cjs');
const spec={seeds:[841001,851001],n:64,span:12,steps:512,
  purpose:'Exploratory matched intervention after baseline failure. Both conditions run from birth. No epoch cue, no erasure of lifetime seen states. Use last 12 observations per port for proposal and pursuit only. Predictive learning / interest use full motor memory. First test device is held constant, second is the crossed stage. Same original success thresholds on genuinely new goals, not counts alone.',
  outcome:'Evaluate real port on first 512 contacts after device replacement. Per life with no proposals score 0. Need at least 50% coverage and lower limits >0.10 against both uniform alternatives and no-goal action, separately for each batch. No claim of independently generated motivation or novel environments after development.'};
const prefix='contingency/',mode=process.argv[2];
assert.deepEqual(require('./lock.cjs')(),A.json(prefix+'controller_lock.json'));
assert(['lock','run','verify'].includes(mode));
if(!A.plan(prefix+'window',['window.cjs','agent.cjs','second.cjs','bench.cjs','effects.cjs','controller_lock.json','diagnosis.json','ceiling.json'].map(x=>prefix+x),spec))process.exit(0);
const array=W.array;
function short(){return {queue:[],rows:array(25,()=>({n:0,w:Array(8).fill(0)}))};}
function push(r,m,y){
  function add(m,y,v){for(const k of [m,16+(m>>2),20+(m&3),24]){
    const row=r.rows[k];row.n+=v;for(let i=0;i<8;i++)row.w[i]+=v*((y>>i)&1);
  }}
  add(m,y,1);r.queue.push([m,y]);if(r.queue.length>spec.span)add(...r.queue.shift(),-1);
}
function trial(seed,useWindow){
  const s=B.birth(),fast=array(3,short),past=array(3,()=>new Set()),out=[];
  for(const w of [W.build(seed),W.build(seed+300000,require('./second.cjs'))])for(const live of [w.original,w.other]){
    const firsts=[];let n=0,h=0,masked=0,uniform=0,unreachable=0,automatic=0,visits=0;
    for(let t=0;t<spec.steps;t++){
      const q=W.sources(seed,s.t),saved=[];
      if(useWindow)for(const [id,p] of Object.entries(s.panels)){saved[id]=p.rows;p.rows=fast[id].rows;}
      const e=B.choose(s,q.ports,q.random),g=e.goal,j=e.id,m=e.move;
      if(useWindow){
        for(const [id,p] of Object.entries(s.panels))if(saved[id])p.rows=saved[id];
        s.pending.pred=array(8,i=>B.forecast(s.panels[j],m,i));
      }
      if(j===live&&t>=384)visits++;
      if(g&&!g.tries){
        assert.equal(g.born,s.t);const ledger=[...past[j]];
        assert(!ledger.some(x=>B.satisfied(g,x)));
        for(let i=0;i<8;i++)if(g.mask>>i&1)assert(ledger.some(x=>((x^g.bits)>>i&1)===0));
        if(j===live){
          const alternatives=w.outcomes.map(v=>+B.satisfied(g,v[q.flicker]));
          const sum=alternatives.reduce((a,b)=>a+b,0);
          n++;h+=alternatives[m];masked+=alternatives[q.random.motor];uniform+=sum/16;
          unreachable+=+(!w.outcomes.flat().some(x=>B.satisfied(g,x)));
          firsts.push([s.t,j,g.mask,g.bits,m,q.flicker,q.random.motor,alternatives[m],sum,alternatives[q.random.motor]]);
        }else automatic++;
      }
      const y=W.emit(w,live,e,q);B.observe(s,y);past[j].add(y);push(fast[j],m,y);
    }
    out.push({n,h,masked,uniform,unreachable,automatic,visits,firsts,improve:effects(s,w,live).improve});
  }
  return out;
}
function limits(x){const m=A.mean(x),d=1.96*Math.sqrt(A.mean(x.map(v=>(v-m)**2))/(x.length-1));return [m,m-d,m+d];}
function summary(rows,index){
  const arr=rows.map(r=>r[index]),sum=k=>arr.reduce((s,r)=>s+r[k],0);
  const n=arr.filter(x=>x.n).length,random=limits(arr.map(x=>(x.h-x.uniform)/(x.n||1))),off=limits(arr.map(x=>(x.h-x.masked)/(x.n||1)));
  return {coverage:n,plans:sum('n'),hits:sum('h'),unreachable:sum('unreachable'),auto:sum('automatic'),random,off,pass:n>=arr.length/2&&random[1]>.10&&off[1]>.10};
}
const studies=spec.seeds.map(start=>{
  const rows=array(spec.n,i=>({seed:start+i,baseline:trial(start+i,false),window:trial(start+i,true)}));
  const first=summary(rows.map(x=>x.window),0),second=summary(rows.map(x=>x.window),2),baseline=summary(rows.map(x=>x.baseline),2);
  console.log(start,{first,baseline,second});return {start,first,baseline,second,rows};
});
const record={source:'Exploratory CPU test only',studies};
if(mode==='verify')assert.deepEqual(A.json(prefix+'window_results.json'),{plan:A.digest(prefix+'window_plan.json'),...record});
else A.save(prefix+'window',record);
