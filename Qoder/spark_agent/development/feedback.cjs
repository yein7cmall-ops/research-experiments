'use strict';
const A=require('./archive.cjs'),S=require('./student'),T=require('./school'),assert=require('node:assert/strict');
const design={seeds:[21001,21256],prehistory:[1,0,-1],branches:['neutral','mark','contrast','extra','cut','negative','yoked'],freeSteps:192,
 target:'First independent fair guess on one English article. Retain all cases, report guessed-right separately. Copy after identical true feedback. Social signal is an arbitrary percept paired in the past with positive, neutral or negative resource contingencies. Test no longer gives social rewards. Physical cue swapped on alternate seeds, task placement and decks randomized.',
 estimands:'Per-seed mark - neutral on freely chosen article visits steps 1..24 and 97..192. Mark has no direct access to sensory word weights. Contrast gives one labeled opposite example, extra gives one other same-label example. Neither is natural language explanation. Yoked control uses neutral action sequence under mark. Full test Brier, lower better; no exam words seen in training. Repeat within the same fixed small vocabulary, not population inference.',
 gate:'Immediate contingent preference: positive early difference under positive history, zero under uninformative, negative under reversed. No effect when signal cut or cue IDs permuted; no immediate test improvement allowed in mark. Persistence requires positive mean late and more positive than negative pairs. Benefit requires lower final Brier and more improved than worsened seeds. Both latter gates in correct-guess positive-history only.'};
if(!A.plan('feedback',['../neuro/circuit.js','school.js','student.js','english.js','feedback.cjs'],design))process.exit(0);
const records=[],firstExamples={};
for(let seed=design.seeds[0];seed<=design.seeds[1];seed++){
 for(const history of design.prehistory){
  const q=T.create(seed,history,!!(seed%2)),control=T.run(q,'neutral',{trace:true});
  const forced=control.rows.map(r=>r.j),arms={neutral:control.metrics};
  for(const branch of design.branches.slice(1))arms[branch]=branch==='yoked'?T.run(q,'mark',{yoked:forced}).metrics:T.run(q,branch).metrics;
  assert.deepEqual(arms.cut,arms.neutral);assert.deepEqual(arms.yoked,arms.neutral);assert.equal(arms.mark.immediate,arms.neutral.immediate);
  assert.deepEqual(arms.mark,T.run(T.create(seed,history,!q.swap),'mark').metrics);
  if(history===0)assert.deepEqual(arms.mark,arms.neutral);
  records.push({seed,history,first:q.first,target:q.target,arms});
  if(history===1&&q.first.correct){for(const [name,match] of Object.entries({first:true,better:arms.mark.final<arms.neutral.final-1e-12,worse:arms.mark.final>arms.neutral.final+1e-12}))if(match&&!firstExamples[name])firstExamples[name]=seed;}
 }
}
function summary(rows){
 const delta=(a,b,k)=>A.paired(rows.map(r=>r.arms[a][k]-r.arms[b][k]));
 const means=Object.fromEntries(design.branches.map(k=>[k,Object.fromEntries(Object.keys(rows[0].arms[k]).map(m=>[m,A.mean(rows.map(r=>r.arms[k][m]))]))]));
 return {n:rows.length,means,early:delta('mark','neutral','first'),late:delta('mark','neutral','late'),final:delta('mark','neutral','final'),short:delta('mark','neutral','short'),contrast:delta('contrast','extra','final')};
}
const groups=[];for(const history of design.prehistory)for(const correct of [true,false])groups.push({history,correct,...summary(records.filter(r=>r.history===history&&r.first.correct===correct))});
const [yes,,zero,,no]=groups;
const gates={contingent:yes.early.mean>0&&zero.early.mean===0&&no.early.mean<0,persistent:yes.late.mean>0&&yes.late.up>yes.late.down,benefit:yes.final.mean<0&&yes.final.down>yes.final.up};
A.save('feedback',{groups,gates,firstExamples,records});console.log(gates,firstExamples);
console.table(groups.map(g=>({history:g.history,correct:g.correct,n:g.n,early:g.early.mean,late:g.late.mean,shortBrier:g.short.mean,finalBrier:g.final.mean,better:g.final.down,worse:g.final.up,equal:g.final.equal})));
