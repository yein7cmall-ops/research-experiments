// Follow-up to the failed first inquiry trial. Disentangle changing a belief from opening a sensor.
const Probe=((I,C)=>{
 'use strict';
 const times=C.times(true);
 const create=()=>({net:I.create(),seen:[],mismatch:0,rebuilds:0,trip:false,alarm:false,episodes:[]});
 function read(s,code){
  if(s.alarm||s.trip)return {p:.5,latency:[times[14],times[14]],confident:false};
  const n=s.net,idx=n.w.findIndex((v,i)=>i>0&&Math.abs(v)===n.n);
  if(n.n<n.width+1||idx<0)return {p:.5,latency:[times[14],times[14]],confident:false};
  const r=I.predict(n,code);return r.confident?r:{p:.5,latency:[times[14],times[14]],confident:false};
 }
 function observe(s,x,y,opts={}){
  const p=read(s,x).p,n=s.net;
  const contradicted=n.last[x]>=0&&n.last[x]!==y;
  if(Math.abs(p-y)>.85&&!opts.noRevision){
    s.episodes.push({width:n.width,weights:n.w.slice(),n:n.n});if(s.episodes.length>8)s.episodes.shift();
    const temp=I.create();if(n.width===4)I.senseMore(temp);temp.all=n.all;s.net=temp;s.seen=[];s.rebuilds++;s.mismatch=0;
  }else if(contradicted){s.mismatch++;if(n.width===3)s.trip=true;else s.alarm=true;}
  I.learn(s.net,x,y,{noRevise:true});s.seen.push(x);
  // When no candidate can explain all observations, deliberately repeat a measurement.
  if(s.net.width===3&&s.net.n>=4&&!s.net.w.slice(1,8).some(v=>Math.abs(v)===s.net.n))s.trip=true;
  return p;
 }
 function extend(s){if(s.net.width!==3)throw RangeError('already visible');I.senseMore(s.net);s.seen=[];s.alarm=false;s.trip=false;s.mismatch=0;}
 function choose(s,view,opts={}){
  const n=s.net,size=1<<n.width;
  if(n.width!==view.visible||view.remaining<1)throw RangeError('bad decision context');
  const eligible=n.w.map((v,i)=>i>0&&i<size&&Math.abs(v)===n.n?i:0).filter(Boolean);
  const levels=Array.from({length:size},(_,x)=>{
   // Test a new direction that separates equally consistent dendritic features.
   let current=0;
   for(const i of eligible)current+=Math.sign(n.w[i])*I.feature(x,i);
   const gain=n.n?eligible.length-Math.abs(current):0;
   const novelty=+!n.visits[x];
   const conflictProbe=+(n.n>=4&&!eligible.length&&s.seen.includes(x));
   return Math.max(4,10+novelty*5+Math.min(10,2*gain)+conflictProbe*8-Math.min(6,n.visits[x]));
  });
  if(n.width===3&&!opts.blind&&view.remaining>=4)levels.push(s.trip?38:3);
  const latency=levels.map(v=>times[v]);let winner=0;
  for(let k=1;k<latency.length;k++)if(latency[k]<latency[winner])winner=k;
  return {sensor:winner===size,x:winner===size?null:winner,levels,latency};
 }
 return {create,read,observe,choose,extend};
})(typeof module==='undefined'?Scientist:require('./scientist'),typeof module==='undefined'?Circuit:require('../neuro/circuit.js'));
if(typeof module!=='undefined')module.exports=Probe;
