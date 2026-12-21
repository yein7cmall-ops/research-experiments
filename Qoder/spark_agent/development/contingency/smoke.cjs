'use strict';
const B=require('./agent.cjs'), W=require('./bench.cjs'),assert=require('node:assert/strict');
const start=Date.now();const counts=[0,0,0],plans=[0,0],hits=[0,0],random=[0,0];
let paired=0;
for(let seed=800001;seed<=800016;seed++){
  const s=B.birth(),w=W.build(seed);
  for(let t=0;t<1024;t++){
    const ref=t<512?w.original:w.other;
    const q=W.sources(seed,t),e=B.choose(s,q.ports,q.random);
    assert.throws(()=>B.choose(s,q.ports,q.random));
    if(t%512>=384)counts[ref===e.id?0:e.id===w.auto?2:1]++;
    const y=W.emit(w,ref,e,q);
    if(e.goal&&!e.goal.tries){
      const p=s.panels[e.id],i=+(ref!==e.id);
      assert(!p.seen.some((v,x)=>v&&B.satisfied(e.goal,x)));
      plans[i]++;hits[i]+=+B.satisfied(e.goal,y);
      random[i]+=+B.satisfied(e.goal,W.emit(w,ref,{...e,move:q.probe},q));
    }
    if(t===511){
      const clone=structuredClone(s);B.observe(clone,y);B.observe(s,y);assert.deepEqual(s,clone);paired++;
    }else B.observe(s,y);
  }
}
console.log({source:'CPU calibration only, old and new panel wiring; no rewards',pairs:paired,lateVisits:counts,goalsLiveAndGhost:plans,firstHit:hits,otherActionHit:random,elapsed:Date.now()-start});
