'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),A=require('./archive.cjs'),S=require('./student'),C=require('./credit');
const eq=assert.deepStrictEqual;
test('No valuation before the actual three-step delay, and mirror sign follows the history',()=>{
 for(const reward of [1,-1]){
  const c=C.create(),e={action:1,observed:1,cue:0,reward};C.clock(c,e);C.clock(c);C.clock(c);
  eq(c.w,Array(7).fill(0));C.clock(c);eq(c.pending,[]);eq(Math.sign(C.value(c,C.encode(1,1,0)).v),reward);
 }
});
test('For the same word both bets have zero advance information; intervention cannot directly teach a word',()=>{
 const c=C.create(),s=S.create();for(let i=0;i<20;i++)C.clock(c,{action:0,observed:i%2,cue:0,reward:i%2?-1:1});
 const a=S.copy(s),b=S.copy(s),x=C.answer(a,2,'hour',1),y=C.answer(b,2,'hour',0);eq([x.p,y.p],[.5,.5]);eq(x.latency,y.latency);
 C.receive(a,c,2,'hour',x,1,0);C.receive(b,c,2,'hour',y,1,0);eq(a.sites[2].w,b.sites[2].w);assert.notEqual(a.sites[2].v,b.sites[2].v);
});
test('2x2 cross-check from raw branch measurements including failures',()=>{
 const r=A.json('credit_test_results.json');eq(r.rows.length,768);
 for(const key of ['reliable','irrelevant','reversed']){
  const rows=r.rows.filter(x=>x.history===key);eq(rows.length,256);
  for(const v of rows){eq(v.correct.locked.choice,v.y);eq(v.incorrect.locked.choice,1-v.y);}
  for(const k of ['early','late','visits','loss']){
   const d=x=>x.cue[k]-x.noCue[k];eq(A.paired(rows.map(v=>d(v.correct)-d(v.incorrect))),r.summary[key][k]);
   for(const v of rows){eq(v.correct.cut[k],v.incorrect.cut[k]);for(const w of [v.correct,v.incorrect])eq(w.noCue[k],w.yoked[k]);}
  }
 }
});
