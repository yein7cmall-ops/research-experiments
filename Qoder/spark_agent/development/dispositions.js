// Acquired, slow context-to-action synapses. Neither feedback identity nor a desired
// preference is given to the learner. Energy, teacher and evaluation live outside it.
const Dispositions=((C)=>{
 'use strict';
 const ms=C.times(true),clip=(x,a,b)=>Math.max(a,Math.min(b,x));
 function create(){return {t:0,last:2,history:[0,1,2].map(()=>({w:[0,0,0,0],n:0,load:0,age:0})),pending:[]};}
 function choose(s,stimulus,opts={}){
  if(!Array.isArray(stimulus)||stimulus.length!==3||stimulus.some(i=>!Number.isInteger(i)||i<0||i>3))throw Error('sensory feature');
  const current=s.history.map((r,j)=>clip(Math.round(13+Math.min(15,r.age*1.5)-r.load+(opts.disconnect?0:9*r.w[stimulus[j]])),4,36));
  const times=current.map(v=>ms[v]);return {current,times,j:C.argFirst(times,(s.last+1)%3)};
 }
 function act(s,stimulus,receive,opts={}){
  const motor=choose(s,stimulus,opts),j=motor.j;
  // An observable consequence may be absent (no teaching) or zero (extinction).
  const consequence=receive(j);
  if(consequence!==null&&![0,1,-1].includes(consequence))throw RangeError('invalid consequence');
  const paid=s.pending[0]?.at===s.t?s.pending.shift():null;
  if(consequence!==null)s.pending.push({at:s.t+3,j,id:stimulus[j],outcome:consequence});
  if(paid&&!opts.freeze){
    const a=s.history[paid.j];a.w[paid.id]+=.15*(paid.outcome-a.w[paid.id]);
  }
  s.history.forEach((r,k)=>{r.age=k===j?0:Math.min(24,r.age+1);r.n+=+(k===j);r.load=.66*r.load+5*(k===j);});
  s.last=j;s.t++;return {motor,paid};
 }
 return {create,choose,act};
})(typeof module==='undefined'?Circuit:require('../neuro/circuit.js'));
if(typeof module!=='undefined')module.exports=Dispositions;
