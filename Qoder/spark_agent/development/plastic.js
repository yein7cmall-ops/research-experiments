// Bounded meta-plasticity, NOT self-modifying code. Three time scales:
// feature -> prediction weights, learned update gain, optional step-size for updating gains.
const Plastic=((C)=>{
 'use strict';
 const clip=(v,a,b)=>Math.max(a,Math.min(b,v));
 const ms=C.times(true);
 function init(){return {gain:Array(6).fill(1),meta:.035,previous:Array(6).fill(0),round:0};}
 function fresh(){return {w:Array(6).fill(0),elig:Array(6).fill(0),n:0};}
 function report(m,x){
  if(x.length!==6||x.some(v=>Math.abs(v)!==1))throw RangeError('six bipolar observations required');
  const z=clip(Math.round(x.reduce((v,u,i)=>v+u*m.w[i],0)),-12,12);
  const latency=[ms[14-z],ms[14+z]];return {latency,p:C.decode(latency)};
 }
 function update(meta,m,x,y,arm='nested'){
  if(![0,1].includes(y))throw Error('binary feedback');
  const {p}=report(m,x),err=y-p;
  // A feature should learn faster when its previous changes predict future errors in the right direction.
  const grad=m.elig.map((v,k)=>clip(err*x[k]*v,-1,1));
  const sign=grad.reduce((v,a,i)=>v+a*meta.previous[i],0)/6;
  for(let i=0;i<6;i++){
   const d=err*x[i];m.w[i]=clip(m.w[i]+d*meta.gain[i],-9,9);
   m.elig[i]=.8*m.elig[i]+d;
   if(arm==='nested'||arm==='adaptive')meta.gain[i]=clip(meta.gain[i]+meta.meta*grad[i],.05,4);
   meta.previous[i]=grad[i];
  }
  if(arm==='nested')meta.meta=clip(meta.meta*Math.exp(.15*sign),.005,.15);
  meta.round++;m.n++;return p;
 }
 return {init,fresh,report,update};
})(typeof module==='undefined'?Circuit:require('../neuro/circuit.js'));
if(typeof module!=='undefined')module.exports=Plastic;
