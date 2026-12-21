'use strict';
const S=require('./student'),H=require('./school'),C=require('./credit'),A=require('./archive.cjs'),assert=require('node:assert/strict');
const spec={seeds:[38001,38256],histories:['reliable','reversed','irrelevant'],branches:['noCue','cue','cut','yoked'],
 intent:'Paired complete 2x2 counterfactual for first guessing. Same exact English word and label and user-free future. Only tie phase 0 vs 1 at a zero-weight first answer; test truth is not passed until the prediction is recorded. Report both outcomes per seed, not as independent people. Correctness and cue go into neural credit circuit, never into explicit interest rules. Both siblings receive the same word correction. Confirm no immediate lexical weight difference.',
 conditioning:'Before the first English word, train credit circuit on 96 balanced abstract choices with a 3-step delay. Within cue trials, reward corresponds to a match in the reliable history and a mismatch under reverse, absent trials give zero. Uninformative history balanced independently. No lexical tokens in calibration. Swap cue color by seed, all counts and outcome marginals balanced. History is designed, not a measurement of human praise. Condition selects a causal contingency by design; effect magnitude is learned.',
 scoring:'Per seed, difference-in-differences (cue - neutral if right) - (cue - neutral if wrong). Early voluntary visits first 24, late visits 97..192, after 192 practice events full unseen-article Brier. Additional controls: disconnect value from motor, clamp choice sequence to neutral (no learning opportunity effect). No feedback answer pre-exposed. Held-out words reused across seeds. Require mean early interaction >1 under reliable, <-1 reversed and absolute <1 under irrelevant; zero residual visit/skill change when disconnected or yoked. Only claim long-term skill if reliable Brier DID <0 and majority improve; late preference requires >1 and majority increased.'};
function calibrate(seed,history,cue){
 const c=C.create(),rng=H.rand(seed*73+11);
 const deck=H.permute(Array.from({length:96},(_,i)=>({answer:(i>>2)&1,match:!!(i&1),marked:!!(i&2),unrelated:(i&8)?1:-1})),rng);
 const payouts=[];
 for(const z of deck){
   const observed=z.match?z.answer:1-z.answer;
   const reward=!z.marked?0:history==='irrelevant'?z.unrelated:(history==='reliable'?1:-1)*(z.match?1:-1);
   payouts.push(reward);C.clock(c,{action:z.answer,observed,cue:z.marked?cue:null,reward});
 }
 for(let i=0;i<3;i++)C.clock(c);
 assert(c.pending.length===0&&payouts.filter(v=>v===1).length===24&&payouts.filter(v=>v===-1).length===24);
 return c;
}
function one(seed,history){
 const q=H.create(seed,0,!!(seed%2)),j=q.target,{word,y}=q.first.event;
 // Deliberately discard School's post-answer state; only use its matched training decks and target position.
 const s=S.create(),c=calibrate(seed,history,q.cue),snapshot={s,c};
 const output={seed,history,target:j,word,y};let identical=null;
 for(const phase of [0,1]){
   const locked=C.answer(snapshot.s,j,word,phase);assert.equal(locked.p,.5);assert.equal(locked.choice,phase);
   const right=locked.choice===y;const values={locked};let schedule;
   for(const branch of spec.branches){
    const current=structuredClone(snapshot);const pulse=C.receive(current.s,current.c,j,word,locked,y,branch==='noCue'?null:q.cue,{cut:branch==='cut'});
    const lexical=current.s.sites.map(r=>r.w);if(!identical)identical=structuredClone(lexical);else assert.deepEqual(lexical,identical);
    const rows=[];for(let t=0;t<192;t++)rows.push(H.practice(q,current.s,branch==='yoked'?{force:schedule[t]}:{}));
    if(branch==='noCue')schedule=rows.map(r=>r.j);
    const early=rows.slice(0,24).filter(x=>x.focus).length,late=rows.slice(96).filter(x=>x.focus).length;
    values[branch]={pulse:pulse.v,early,late,visits:rows.filter(x=>x.focus).length,loss:H.score(current.s,j,0).loss};
    if(branch==='yoked'){assert.deepEqual(rows.map(r=>r.j),schedule);assert.equal(values[branch].loss,values.noCue.loss);}
   }
   output[right?'correct':'incorrect']=values;
 }
 for(const key of ['early','late','loss','visits'])assert.equal(output.correct.cut[key],output.incorrect.cut[key]);
 return output;
}
if(!A.plan('credit_test',['credit_test.cjs','credit.js','english.js','student.js','school.js','../neuro/circuit.js'],spec))process.exit(0);
const rows=[],summary={};
for(const history of spec.histories){const group=Array.from({length:256},(_,i)=>one(38001+i,history));rows.push(...group);
 const diff=(x,k)=>x.cue[k]-x.noCue[k];
 summary[history]=Object.fromEntries(['early','late','loss','visits'].map(field=>[field,A.paired(group.map(v=>diff(v.correct,field)-diff(v.incorrect,field)))]));
 summary[history].right=A.mean(group.map(v=>diff(v.correct,'early')));summary[history].wrong=A.mean(group.map(v=>diff(v.incorrect,'early')));
}
const m=summary.reliable;const gates={contingency:m.early.mean>1&&summary.reversed.early.mean< -1&&Math.abs(summary.irrelevant.early.mean)<1,skill:m.loss.mean<0&&m.loss.down>128,persistence:m.late.mean>1&&m.late.up>128};
A.save('credit_test',{summary,gates,rows});console.log(JSON.stringify(summary),gates);
