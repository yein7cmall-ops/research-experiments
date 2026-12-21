'use strict';
// Domain-level replication: the learned signed value trace is routed from
// the language value synapse into the activity race, with a cut control.
const A=require('./archive.cjs'),C=require('./credit'),R=require('./resident'),S=require('./student'),H=require('./school'),assert=require('node:assert/strict');
const plan={seeds:[39001,39128],duration:1536,conditions:['absent','signal','contrast','cut'],
 design:'Replication of integrated.cjs with two-timescale learned value routed into the domain activity race. No language model. Every seed uses the same word in both phases of a tied neural readout. Payoff history consists of 96 non-English trials, with delayed contingent or reversed valence; exercise both mappings. All English word and answer weights begin zero. Immediate signal/absence and one opposite-labeled example are separate branches. Students may choose to leave English at any moment. 1536 global opportunities, cost and delayed rewards proceed in every arm. Holdout readout never affects behavior.',
 gate:'Require reliable interaction in article visits by 96 global steps >1, reversed <-1, no guessing effect if value cut. Persistent article preference requires reliable interaction still >1 during global steps 1025..1536 and positive for >64 seeds. Long-run skill requires lower mean Brier in the right/signal arm vs right/absent and >64 wins. Keep negative results and compare 192 and 1536. Does not demonstrate human emotion.'};
function prepare(seed,direction){
 const s=R.birth(seed,0);s.brain.language=S.create();const circuit=C.create();
 const schedule=H.permute(Array.from({length:96},(_,i)=>i),H.rand(73*seed+11));
 for(const t of schedule){const action=(t>>2)&1,observed=t&1?action:1-action,cue=t&2?s.world.cue:null;
  C.clock(circuit,{action,observed,cue,reward:cue===null?0:direction*(action===observed?1:-1)});
 }
 for(let n=0;n<3;n++)C.clock(circuit);s.brain.credit=circuit;return s;
}
function run(seed,direction){const birth=prepare(seed,direction);const {target:j,first,cue,contrast}=birth.world;
 const res={seed,direction,word:first.event.word},traces=[];
 for(const phase of [0,1]){
  const answer=C.answer(birth.brain.language,j,first.event.word,phase);assert.equal(answer.p,.5);
  const right=answer.choice===first.event.y,condition=right?'right':'wrong';res[condition]={};
  for(const arm of plan.conditions){
    const state=structuredClone(birth),b=state.brain;
    state.world.first={event:first.event,guess:answer.choice,correct:right,p:answer.p};
    C.receive(b.language,b.credit,j,first.event.word,answer,first.event.y,['signal','cut'].includes(arm)?cue:null,{cut:arm==='cut'});
    if(arm==='contrast')S.update(b.language,j,contrast.word,contrast.y);
    const score=()=>H.score(b.language,j,0).loss;
    const m={initial:score(),early:0,late:0,focus:0,language:0,experiments:0,method:0};
    for(let t=1;t<=1536;t++){
      const row=R.step(state),topic=Number(row.item.topic===0);m.focus+=topic;m.language+=+(row.race.j===0);m.experiments+=+(row.race.j===1);m.method+=+(row.race.j===2);
      if(t<=96)m.early+=topic;if(t>1024)m.late+=topic;if(t===192)m.short=score();
    }
    m.final=score();assert.equal(m.language+m.method+m.experiments,1536);res[condition][arm]=m;
    if(arm==='cut')traces.push(b);
  }
  assert.equal(res[condition].absent.initial,res[condition].signal.initial);
 }
 assert.deepEqual(traces[0],traces[1]);assert.deepEqual(res.right.cut,res.wrong.cut);return res;
}
if(!A.plan('integrated_domain',['integrated_domain.cjs','resident.js','credit.js','student.js','school.js','english.js','inquiry_world.js','scientist.js','check_inquiry.js','plastic.js','transfer.js','../neuro/circuit.js'],plan))process.exit(0);
const rows=[],summary=[];for(const sign of [1,-1]){
 const samples=Array.from({length:128},(_,i)=>run(39001+i,sign));rows.push(...samples);
 const effect=(x,k)=>x.signal[k]-x.absent[k];
 const by=Object.fromEntries(['early','late','focus','language','short','final'].map(k=>[k,{right:A.paired(samples.map(v=>effect(v.right,k))),wrong:A.paired(samples.map(v=>effect(v.wrong,k))),interaction:A.paired(samples.map(v=>effect(v.right,k)-effect(v.wrong,k)))}]));
 summary.push({sign,...by});
}
const [yes,no]=summary,gates={early:yes.early.interaction.mean>1&&no.early.interaction.mean< -1,persistent:yes.late.interaction.mean>1&&yes.late.interaction.up>64,skill:yes.final.right.mean<0&&yes.final.right.down>64};
A.save('integrated_domain',{gates,summary,rows});console.log(JSON.stringify({gates,early:yes.early,opposite:no.early,late:yes.late,skill:yes.final.right,short:yes.short.right}));
