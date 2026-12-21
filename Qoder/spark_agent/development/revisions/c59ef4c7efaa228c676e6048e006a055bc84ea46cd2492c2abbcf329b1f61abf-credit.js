// A separate learning circuit for predicting delayed consequences of an outcome + optional social cue.
// The teacher cannot set the sign of the cue. The reward history trains the coupling.
const Credit=((C,S)=>{
 'use strict';
 const ms=C.times(true),clip=v=>Math.max(-2,Math.min(2,v));
 function create(){return {w:Array(7).fill(0),pending:[],t:0};}
 function encode(answer,observed,token){
  if(![0,1].includes(answer)||![0,1].includes(observed)||![null,0,1].includes(token))throw Error('invalid social observation');
  const right=answer===observed;
  return [1,right?1:0,right?0:1,token===0?1:0,token===1?1:0,token===0&&right?1:0,token===1&&right?1:0];
 }
 function value(c,features){
  const d=Math.max(-11,Math.min(11,Math.round(5*features.reduce((z,f,i)=>z+f*c.w[i],0))));
  const latency=[ms[14-d],ms[14+d]];return {v:2*C.decode(latency)-1,latency};
 }
 function clock(c,experience=null){
  if(c.pending[0]?.at===c.t){const {features,reward}=c.pending.shift();const err=reward-value(c,features).v;
    c.w=c.w.map((v,i)=>clip(v+.22*features[i]*err));}
  if(experience){const {action,observed,cue,reward}=experience;
   if(![-1,0,1].includes(reward))throw Error('outcome');
   c.pending.push({at:c.t+3,features:encode(action,observed,cue),reward});}
  c.t++;
 }
 // Only the initial phase of a tie differs between the two siblings. No answer enters this call.
 function answer(s,j,word,phase){
   if(![0,1].includes(phase))throw Error('binary phase');
   const read=S.predict(s,j,word),[a,b]=read.latency;
   return {p:read.p,latency:read.latency,choice:a===b?phase:Number(b<a)};
 }
 function receive(s,c,j,word,locked,y,cue,opts={}){
   const pre=answer(s,j,word,locked.choice);
   if(locked.choice!==pre.choice||locked.p!==pre.p||pre.latency.join()!==locked.latency.join())throw Error('changed answer');
   const pulse=value(c,encode(locked.choice,y,cue));
   S.update(s,j,word,y);
   if(!opts.cut)s.sites[j].v=clip(s.sites[j].v+pulse.v);
   return pulse;
 }
 return {create,clock,value,encode,answer,receive};
})(typeof module==='undefined'?Circuit:require('../neuro/circuit'),typeof module==='undefined'?Student:require('./student'));
if(typeof module!=='undefined')module.exports=Credit;
