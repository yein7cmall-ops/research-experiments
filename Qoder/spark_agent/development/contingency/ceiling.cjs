'use strict';
// Counterexample to indefinite goal invention, specific to the frozen controller.
// For an unobserved conjunction A&B, a+b<=n on each action row. Show that
// the halving step preserves this invariant and prob() never makes both literals
// confident (>=10/16 for a one, <=6/16 for a zero). New observations add at
// most one to a+b as long as the conjunction has not actually been observed.
const assert=require('node:assert/strict');
const A=require('../archive.cjs'),B=require('./agent.cjs');
const prefix='contingency/';
assert.deepEqual(A.json(prefix+'controller_lock.json'),require('./lock.cjs')());
const confident=(n,w,b)=>b?B.prob({n,w:[w]},0)>=10:B.prob({n,w:[w]},0)<=6;
let tested=0,aged=0;
for(let n=1;n<=31;n++)for(let i=0;i<=n;i++)for(let j=0;j<=n;j++)for(let x=0;x<2;x++)for(let y=0;y<2;y++){
  const a=x?i:n-i,b=y?j:n-j;
  if(a+b>n)continue;
  tested++;assert(!(confident(n,i,x)&&confident(n,j,y)));
  if(n===31){assert((x?i>>1:15-(i>>1))+(y?j>>1:15-(j>>1))<=15);aged++;}
}
const diagnosis=A.json(prefix+'diagnosis.json');
const z={tested,aged,violations:0,fullContactCoverage:diagnosis.summary.full,
  limit:'After all 16 action rows at a port are nonempty, both high-confidence literals on one row imply past co-occurrence. A new pair is therefore forbidden by the same policy. This concerns proposal, not the execution of any previously held goal.',
  controller:A.digest(prefix+'agent.cjs'),check:A.digest(prefix+'ceiling.cjs')};
console.log(z,A.retain(prefix+'ceiling.json',z));
