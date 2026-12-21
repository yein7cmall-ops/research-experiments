'use strict';
const R=require('./recursive'),A=require('./archive.cjs'),assert=require('node:assert/strict');
const plan={seeds:[31001,31128],steps:24,checkpoints:[0,6,12,24],arms:['static','fixedProposal','adaptiveProposal'],
 mechanism:'Candidate numeric rules update neural weights, eligibility gain, mismatch sensitivity or decay. The adaptive proposal distribution itself changes using past trials. Exactly one candidate tested at a time. No code generation, no voting. Acceptance tests unchanged, read-only. Parent and candidate see the same 24 fresh development episodes per step. Retain candidate only if mean pre-update Brier decreases by >0.002 and no development regime worsens by >0.015. Equal proposal and sample budgets for both searches.',
 scoring:'After all proposals, separate holdout seeds, 48 new episodes per regime, no release of scores to optimizer. Each 16 samples; stable one-channel, mid-episode reversal, 1/8 noise and novel XOR-2. First three regimes used for proposal acceptance; last unseen regime for harm. Gate: adaptive beats static by >.01 and fixedProposal by >.005 with >64 paired wins, no regime loss vs static >.01, late gain over 6 proposals >.002. This is a bounded recursive search experiment, not open-ended self-improvement.'};
function rand(seed){let z=seed>>>0;return ()=>{z^=z<<13;z^=z>>>17;z^=z<<5;return (z>>>0)/4294967296;};}
function make(seed,evalOnly){
 const rnd=rand(seed),m=evalOnly?4:3;
 return Array.from({length:m},(_,kind)=>Array.from({length:evalOnly?48:8},()=>{
   const j=Math.floor(rnd()*6),k=(j+1+Math.floor(5*rnd()))%6,a=rnd()<.5?1:-1;
   return Array.from({length:16},(_,i)=>{const x=Array.from({length:6},()=>rnd()<.5?1:-1);const y=Number((kind===3?x[j]*x[k]:x[j])*a*(kind===1&&i>=8?-1:1)*(kind===2&&rnd()<.125?-1:1)>0);return {x,y};});
 }));
}
function test(rule,data){
 return data.map(tasks=>A.mean(tasks.map(tasks=>{
  const s=R.trial();let sum=0;for(const {x,y} of tasks){const p=R.learn(rule,s,x,y);sum+=(p-y)**2;}return sum/tasks.length;
 })));
}
function optimize(seed,adaptive){
 const rnd=rand(seed*81871),generations=[],log=[];let g=R.initial();
 for(let i=0;i<=plan.steps;i++){
  if(plan.checkpoints.includes(i))generations.push(structuredClone(g));if(i===plan.steps)break;
  const candidate=R.propose(g,rnd,adaptive);const set=make(1+(seed-31001)*32+i,false);
  const old=test(g,set),current=test(candidate.q,set);
  const gain=A.mean(old)-A.mean(current),pass=gain>.002&&current.every((v,k)=>v-old[k]<=.015);
  const next=R.accept(g,candidate,pass,adaptive);if(!pass)assert.deepEqual(next.rule,g.rule);
  log.push({i,index:candidate.idx,gain,pass});g=next;
 }
 return {generations,log};
}
function one(seed){
 const a=optimize(seed,true),f=optimize(seed,false);
 const testCases=make(seed+98000,true);const score=g=>{const by=test(g,testCases);return {by,mean:A.mean(by)};};
 return {seed,baseline:score(R.initial()),fixed:f.generations.map(score),adapt:a.generations.map(score),accepted:a.generations.at(-1).generation,trace:seed===31001?{a,f}:null};
}
if(!A.plan('recursive_test',['recursive_test.cjs','recursive.js','../neuro/circuit.js'],plan))process.exit(0);
const rows=Array.from({length:128},(_,i)=>one(31001+i));
const curve=plan.checkpoints.map((n,k)=>({n,adaptive:A.mean(rows.map(r=>r.adapt[k].mean)),fixed:A.mean(rows.map(r=>r.fixed[k].mean))}));
const gain=A.paired(rows.map(r=>r.baseline.mean-r.adapt[3].mean));
const recursive=A.paired(rows.map(r=>r.fixed[3].mean-r.adapt[3].mean));
const late=A.paired(rows.map(r=>r.adapt[1].mean-r.adapt[3].mean));
const by=[0,1,2,3].map(i=>A.mean(rows.map(r=>r.baseline.by[i]-r.adapt[3].by[i])));
const gates={vsStatic:gain.mean>.01&&gain.up>64,vsFixed:recursive.mean>.005&&recursive.up>64,noHarm:by.every(v=>v>=-.01),late:late.mean>.002};
A.save('recursive_test',{curve,gain,recursive,late,by,gates,rows});console.table(curve);console.log({gain,recursive,late,by,gates});
