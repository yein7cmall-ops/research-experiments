'use strict';
const A=require('./archive.cjs'),T=require('./school'),S=require('./student'),E=require('./english'),R=require('./references'),assert=require('node:assert/strict');
const spec={seeds:[22001,22128],data:'Training words only, excluding the four prompt examples. Holdout never supplied to the advisor and not used for online trust. No model voting. One frozen 340M model read through local FLA with 24 additional attn.D tensors verified zero and not used; no claim of exact upstream equivalence.',
 decision:'Each student first studies 12 words of a shuffled deck. A threshold on the learner’s own HH probability requests advice on later cases only for uncertainty (p in [0.35,0.65]); disabled when >=4 consultations and past success < 0.45. The decision to ask precedes any access to advice. One word keyed response cache across trials, not a measure of wall time. Each request costs one query; label checked after both predictions. Advice is a hypothesis, not a weight update. High confidence never delegated. No counterfactual access to truth.',
 sources:'GPU baseline and text-derived initial-vowel approximation evaluated separately, no merge. Always delegate versus never versus selective. Only allow adopting a proposed label after >=4 previously checked replies and >0.6 verified fraction. Policy and prompts fixed before measurement. The same teacher may have seen these words in pretraining. Learner not language-general.',
 gate:'Improvement only if lower average online classification mistake rate than never and always, using fewer questions than always. A tie from the student counts as 0.5. If teacher not useful, report that. The student only learns from checked answers, so compared runs must have identical unaided final scores.'};
function play(seed,provider,questionSet,words){
 const q=T.permute(words,T.rand(seed)),s=S.create();let asked=0,confirmed=0,adopted=0,wrong=0,own=0,always=0,seen=0,rejected=0,firstFailure=null;
 for(let i=0;i<q.length;i++){
  const {word}=q[i],p=S.predict(s,0,word).p;
  const need=Math.abs(p-.5)<=.15&&(asked<4||confirmed/asked>=.45);
  const ownPrediction=p===.5?.5:Number(p>.5);
  if(i>=12){
   seen++;let reply=null,guess=ownPrediction;
   if(need){
    questionSet.add(word);
    // No reference means a request log only; the benchmark response file is prepared separately.
    if(provider){reply=provider(word);assert(reply===1||reply===0);if(asked>=4&&confirmed/asked>.6){guess=reply;adopted++;}else rejected++;}
   }
   const y=q[i].y; // reveal only after the ask decision and final answer
   if(reply!==null){asked++;confirmed+=+(reply===y);if(!firstFailure&&reply!==y)firstFailure={word,reply,truth:y,before:p};}
   own+=Math.abs(ownPrediction-y);wrong+=Math.abs(guess-y);
  }
  S.update(s,0,word,q[i].y);
 }
 return {seed,asked,confirmed,adopted,rejected,firstFailure,own:own/seen,selective:wrong/seen,holdout:T.score(s,0,0).loss};
}
const parts=['consult.cjs','student.js','school.js','english.js','teacher.py','references.js','../neuro/circuit.js'];
if(!A.plan('consult',parts,spec))process.exit(0);
const words=E.tasks[0].train.filter(v=>!['dog','apple','book','egg'].includes(v.word));
const seeds=Array.from({length:128},(_,i)=>22001+i),qs=new Set();const baseline=seeds.map(seed=>play(seed,null,qs,words));
// Always-arm input schedules are evaluated separately; the decision network has no access to this pool.
for(const seed of seeds)for(const {word} of T.permute(words,T.rand(seed)).slice(12))qs.add(word);
A.retain('questions.json',[...qs].sort());
if(process.argv[2]==='questions'){console.log('offline request count incl. always arm',qs.size);process.exit(0);}
const model=A.json('teacher_output.json');assert.deepEqual(Object.keys(model.prob_an).sort(),[...qs].sort());
const sources={local:word=>{const p=model.prob_an[word];assert(Number.isFinite(p)&&p>=0&&p<=1);return +(p>=.5);},spelling:word=>R.advice(R.example,word)};
const summary={},records={};
for(const [source,provider] of Object.entries(sources)){
 const askedSet=new Set();records[source]=seeds.map((seed,i)=>{
  const record=play(seed,provider,askedSet,words);
  const always=T.permute(words,T.rand(seed)).slice(12);record.always=A.mean(always.map(r=>Number(provider(r.word)!==r.y)));
  assert.equal(record.holdout,baseline[i].holdout);return record;
 });
 const m=Object.fromEntries(['asked','confirmed','adopted','rejected','own','selective','always','holdout'].map(k=>[k,A.mean(records[source].map(v=>v[k]))]));
 summary[source]={...m,adviceAccuracy:m.confirmed/m.asked,responses:words.length-12,pass:m.asked<words.length-12&&m.selective<m.own&&m.selective<m.always};
}
A.save('consult',{modelHash:A.digest('teacher_output.json'),summary,records});console.table(summary);
