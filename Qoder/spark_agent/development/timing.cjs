'use strict';
const R=require('./resident'),S=require('./student'),School=require('./school'),A=require('./archive.cjs'),assert=require('node:assert/strict');
const spec={seeds:[32001,32064],ages:[0,4096,32768],duration:2048,arms:['none','cue','other','contrast','cueWithYokedReturn'],
 purpose:'Repeat the integrated single-case age pattern on new seeds. Identical pre-event state. Apply one learned cue, opposite cue, extra contrasting example or nothing. No language teacher. Age means exposure to a repeated short vocabulary, not human age. Stop at the common horizon, never when the branches diverge.',
 isolation:'In cueWithYokedReturn, allow the English task choice and its learning to vary; transplant the neutral upper-loop energy, reward queue and cognitive controller after every step. This deliberately blocks ALL transmission through local error, rewards and expenses, not just reward. No upper-level difference is permitted. Assertions check the same top choices even when micro actions differ.',
 gate:'For each age compare top-level action divergence, simultaneous English topic difference, total focus visits, English test loss and reward differences. More than 32/64 seeds must change top-level choices to claim common transmission in that group. For sustained preference require positive paired mean and majority higher target share during final 512 decisions, not just different sequences.'};
function one(start){
 const q=spec.arms.map(()=>structuredClone(start));
 for(const [j,s] of q.entries())R.feedbackEvent(s,j===4?'cue':spec.arms[j]);
 const metrics=q.map(()=>({top:0,word:0,focus:0,late:0,practice:0,latePractice:0,paid:0,first:null}));
 for(let i=0;i<spec.duration;i++){
  const rows=q.map(s=>R.step(s));const a=rows[0];
  for(const [k,r] of rows.entries()){
    const m=metrics[k];m.top+=Number(a.race.j!==r.race.j);if(m.top&&!m.first)m.first=i+1;
    m.word+=Number(a.item.event==='word'&&r.item.event==='word'&&a.item.topic!==r.item.topic);
    m.focus+=Number(r.item.topic===0);m.late+=Number(i>=1536&&r.item.topic===0);
    m.practice+=Number(r.item.event==='word');m.latePractice+=Number(i>=1536&&r.item.event==='word');
    m.paid+=Number(a.scheduled!==r.scheduled);
  }
  assert.deepEqual(a.race,rows[4].race);
  q[4].world.energy=q[0].world.energy;q[4].world.pending=structuredClone(q[0].world.pending);q[4].brain.cognition=structuredClone(q[0].brain.cognition);
 }
 return Object.fromEntries(spec.arms.map((arm,k)=>[arm,{...metrics[k],loss:School.score(q[k].brain.language,q[k].world.target,0).loss,share:metrics[k].late/metrics[k].latePractice}]));
}
if(!A.plan('timing',['timing.cjs','resident.js','student.js','school.js','english.js','inquiry_world.js','scientist.js','check_inquiry.js','plastic.js','transfer.js','../neuro/circuit.js'],spec))process.exit(0);
const rows=[];
for(let seed=spec.seeds[0];seed<=spec.seeds[1];seed++){
 const q=R.birth(seed,1);
 for(const age of spec.ages){while(q.t<age)R.step(q);rows.push({seed,age,...one(q)});}
}
const summary=spec.ages.map(age=>{const group=rows.filter(r=>r.age===age),count=k=>group.filter(r=>r.cue[k]>0).length;
 const share=A.paired(group.map(r=>r.cue.share-r.none.share));const top=count('top');return {age,top,word:count('word'),paid:count('paid'),differentShare:share,loss:A.paired(group.map(r=>r.cue.loss-r.none.loss)),blocked:group.filter(r=>r.cueWithYokedReturn.top!==0).length,common:top>32,sustained:share.mean>0&&share.up>32};});
A.save('timing',{summary,rows});console.log(JSON.stringify(summary));
