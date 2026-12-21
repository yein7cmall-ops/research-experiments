'use strict';
const assert=require('node:assert/strict'),test=require('node:test'),A=require('./archive.cjs'),P=require('./plastic'),T=require('./transfer'),Q=require('./check_inquiry'),W=require('./inquiry_world'),R=require('./resident'),S=require('./student'),H=require('./school'),E=require('./english'),D=require('./dispositions');
const eq=assert.deepStrictEqual;
test('Answer intervention cannot alter immediate prediction, and transient marker is not an answer synapse',()=>{
 const q=H.create(21001,1),before=structuredClone(q),a=H.intervene(q,'neutral'),b=H.intervene(q,'mark'),c=H.intervene(q,'cut');
 eq(a,c);eq(a.s.sites.map(r=>r.w),b.s.sites.map(r=>r.w));eq(q,before);
 for(let j=0;j<3;j++)for(const x of E.tasks[q.sites[j]].test)eq(S.predict(a.s,j,x.word),S.predict(b.s,j,x.word));
 const x=S.create();eq(S.step(x,assert.fail,assert.fail,{block:7}),{idle:true});eq(x,S.create());
});
test('Transferred method remains immutable on held-out episodes; initial rule unchanged on rejection',()=>{
 const state=P.init(),local=T.fresh();state.gain[1]=3;const old=structuredClone(state);
 for(let i=0;i<12;i++)T.update(state,local,[1,1,-1,1,1,-1],+(i<5));
 eq(state,old);assert(local.failed&&!local.active);assert(local.work>12);
 const opt=require('./recursive'),g=opt.initial();const proposal=opt.propose(g,()=>.72);const h=opt.accept(g,proposal,false);eq(g.rule,h.rule);eq(g,opt.initial());
});
test('Before a distinguishing input the learner remains uncertain, then acts without an answer feed',()=>{
 for(const y of [0,1]){const s=Q.create();for(const x of [0,3,4,7])Q.learn(s,x,(x&1)^y);
 const query=Q.choose(s,{visible:3,remaining:28,paid:4});assert.equal(query.x&1,1-((query.x>>1)&1));
 eq(Q.report(s,query.x).p,.5);Q.learn(s,query.x,(query.x&1)^y);assert(Q.report(s,query.x).p!==.5);
 const before=structuredClone(s);for(let i=0;i<8;i++)Q.report(s,i);eq(s,before);}
});
test('No hidden D at query time; no failed experiment modifies measurement budget',()=>{
 const world=W.create(21001,'hidden'),old=structuredClone(world);
 assert.throws(()=>W.ask(world,9));eq(world,old);eq(Object.keys(W.publicView(world)),['visible','remaining','paid']);
});
test('Teacher outputs never replace ground truth. No device, internet or large model needed for learning',()=>{
 const a=R.birth(21001,1),b=structuredClone(a);let queries=0;
 for(let t=0;t<16384;t++){
  const r=R.step(a),s=R.step(b,{provider:word=>{assert.equal(typeof word,'string');queries++;return null;}});eq(r,s);
 }eq(a,b);assert(queries>0);assert(a.brain.cognition.every(v=>v.n>0));
});
test('Delayed consequence is credited only after three ticks and only at the activated synapse',()=>{
 const s=D.create();const a=D.act(s,[1,2,0],()=>1);for(let t=0;t<2;t++)D.act(s,[2,1,0],()=>null);
 assert(s.history.every(r=>r.w.every(v=>v===0)));D.act(s,[0,2,1],()=>null);
 assert.equal(s.history[a.motor.j].w[1],.15);assert.equal(s.history.flatMap(r=>r.w).filter(Boolean).length,1);
});
test('Frozen single graphic exposure: conditional effect, no late persistence, no change in yoked visits',()=>{
 const r=A.json('feedback_results.json');eq(r.records.length,256*3);
 for(const x of r.records){eq(x.arms.yoked,x.arms.neutral);eq(x.arms.cut,x.arms.neutral);eq(x.arms.mark.immediate,x.arms.neutral.immediate);}
 eq(r.gates,{contingent:true,persistent:false,benefit:true});
});
