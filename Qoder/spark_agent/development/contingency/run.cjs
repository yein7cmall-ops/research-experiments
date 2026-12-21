'use strict';
const fs=require('node:fs'),Z=require('node:zlib'),assert=require('node:assert/strict');
const A=require('../archive.cjs'),design=require('./lock.cjs')(),{life}=require('./trial.cjs'),{score,display}=require('./score.cjs');
const mode=process.argv[2],prefix='contingency/';
assert(['lock','run','verify'].includes(mode),'node run.cjs lock | run | verify');
assert.deepEqual(A.json(prefix+'controller_lock.json'),design);
const files=['controller_lock.json','second.cjs','trial.cjs','effects.cjs','score.cjs','run.cjs'];
const spec={first:design.first,n:design.n,controller:A.digest(prefix+'controller_lock.json'),
  method:'Two independent replications of a 2048-contact life, switches then crossed stage, each rewired once. Side histories, alternative actions and cold starts never rejoin the main state. The actions are two-stroke macros; the apparatus resets after each choice. Never label success or send any reward.',
  ablations:'flat removes access to prediction-gain current, not random exploration or goal persistence. noGoal suppresses all candidate generation in the side history. mask inside a specific first attempt replaces pursuit with the previously drawn independent exploratory action on the same port. Alternative goal bit is changed with identical tie phase. This is a pre-given novelty drive, not a learned system of human values.',
  limits:'A sensor pair is novel with respect to the same port. Not guaranteed globally novel, possible, or retained across devices. At most three attempts; goal deletion and generation rules are supplied. Automatic ports respond to hidden uniform motor traces. The selector always has an exploration floor. History effect uses the first 32 contacts after rewire vs a twin already exposed to that wiring.',
  decision:'Freeze before either formal cohort. Additional conservative requirement: raw and free-only (excluding exploration floor) lower limits on choice difference must both exceed 0.10. Each batch scored separately. No optional stopping. Secondary effects descriptive.',
  raw:'Per contact: id+4*move+64*forcedRandom, observedByte, goalMask, goalBits, attempt (0 for no goal), successes over 16 actions, maskedHit+2*flipHit, 48+gain, ghostMove+16*flicker, exploratoryMotor. base64, 512 contacts per main stage. Example: first seed in each cohort.'};
if(!A.plan(prefix+'study',files.map(k=>prefix+k),spec))process.exit(0);
const started=Date.now(),summaries=[],shards=[];
for(const start of design.first){
  const all=[];
  for(let i=0;i<design.n;i++){
    const r=life(start+i,i===0);all.push(r);
    if((i+1)%16===0)console.log(mode,'cohort',start,'seeds',i+1,'/',design.n,'main contacts',all.length*2048,'elapsed',((Date.now()-started)/1000).toFixed(1)+'s');
  }
  const summary=score(all);summaries.push(summary);display(summary);
  const file=prefix+'records_'+start+'.json.gz';const bytes=Buffer.from(JSON.stringify(all));
  if(mode==='run'&&!fs.existsSync(A.file(file)))fs.writeFileSync(A.file(file),Z.gzipSync(bytes),{flag:'wx'});
  assert.equal(A.hash(Z.gunzipSync(A.read(file))),A.hash(bytes),'different raw events');
  shards.push({file,rawSHA:A.hash(bytes),compressedSHA:A.digest(file)});
}
assert.deepEqual(A.json(prefix+'controller_lock.json'),require('./lock.cjs')());
const payload={source:'controlled CPU experiment only / not board',shards,summaries,
  replicated:Object.fromEntries(Object.keys(summaries[0].gates).map(k=>[k,summaries.every(x=>x.gates[k])])),
  all:summaries.every(x=>x.complete)};
if(mode==='verify')assert.deepEqual(A.json(prefix+'study_results.json'),{plan:A.digest(prefix+'study_plan.json'),...payload});
else A.save(prefix+'study',payload);
console.log(mode,'records consistent',payload.replicated,'all',payload.all);
