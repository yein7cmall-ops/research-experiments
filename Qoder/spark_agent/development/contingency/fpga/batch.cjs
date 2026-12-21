'use strict';
const H=require('./host.cjs'),A=require('../../archive.cjs'),fs=require('fs'),assert=require('node:assert/strict'),Z=require('zlib');
const study=require('../study_results.json'),plan=require('../study_plan.json');
for(const x of [plan,require('../controller_lock.json')])for(const [k,v] of Object.entries(x.pins))assert.equal(A.digest(k),v);
const mode=process.argv[2];assert(['prepare','verify'].includes(mode));
const list=[];
for(const [group,start] of plan.first.entries()){
 const rows=mode==='verify'?JSON.parse(Z.gunzipSync(fs.readFileSync('../records_'+start+'.json.gz'))):null;
 for(let seed=start;seed<start+plan.n;seed++){
  const sch=H.schedule(seed),payload=H.prepare(sch);assert.equal(payload.length,94*561);
  if(mode==='prepare'){list.push(payload);continue;}
  const actual=fs.readFileSync(`physical/${seed}.bin`);assert.equal(actual.length,12032*6);
  const expected=H.reference(sch);if(!actual.equals(expected)){let i=actual.findIndex((x,j)=>expected[j]!==x);throw Error(`seed ${seed} step ${Math.floor(i/6)} offset ${i%6}`);}
  const row=rows[seed-start];assert.equal(row.seed,seed);
  // Recompute all measured fields; hidden model Brier scores and state digests are CPU-only.
  const rebuilt=H.reconstruct(sch,actual,structuredClone(row));assert.deepEqual(rebuilt,row);rows[seed-start]=rebuilt;
  if((seed-start+1)%32===0)console.log('verified',start,seed-start+1);
 }
 if(rows){const summary=require('../score.cjs').score(rows);assert.deepEqual(summary,study.summaries[group]);
 const counts=summary.stages.map(x=>({stage:x.label,tail:x.tail.mean,flat:x.flat.mean,delta:x.difference.mean,noGoal:x.withoutGoal.mean,goalCoverage:x.real.coverage,plans:x.real.total,hits:x.real.first,masked:x.real.masked,flipped:x.real.flipped,auto:x.auto.total,automaticHits:x.auto.first,history:x.history?.mean}));
 list.push({start,n:rows.length,counts,replay:summary.replay});}
}
if(mode==='prepare'){
 const buf=Buffer.concat(list);if(fs.existsSync('stimuli.bin'))assert(fs.readFileSync('stimuli.bin').equals(buf));else fs.writeFileSync('stimuli.bin',buf,{flag:'wx'}); console.log('environment only',buf.length,A.hash(buf));
}else {const out={scope:'FPGA returned port, action, attempt, sensed byte, mask, bits, gain, flipped action. CPU supplies world and randomness and scores. Hidden state and predictive errors not directly measured.',steps:256*12032,main:256*2048,branches:10,differences:0,groups:list};console.log(JSON.stringify(out));A.retain('contingency/fpga/physical/measured.json',out);}
