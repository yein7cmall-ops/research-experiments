'use strict';
// A single synaptic rule shared across afferents. No channel identities in the learned state.
// Only a 4-scalar learning rule transfers between episodes; labels/addresses do not.
const C=require('../neuro/circuit'),ms=C.times(true),clip=(x,lo,hi)=>Math.max(lo,Math.min(hi,x));
function create(){return {coeff:[1,0,0,0],times:0};}
function fresh(){return {n:0,s:Array(6).fill(0),recent:Array(6).fill(0),w:Array(6).fill(0)};}
function check(x){if(x.length!==6||x.some(v=>v!==1&&v!==-1))throw Error('expected bipolar input');}
function pre(m,x){check(x);const z=m.w.reduce((s,w,j)=>s+x[j]*w,0),d=clip(Math.round(z),-12,12);
 const latency=[ms[14-d],ms[14+d]];return {p:C.decode(latency),latency};}
function basis(s,i){
 if(!s.n)return [0,0,0,0];
 const v=s.s[i]/Math.sqrt(s.n),ratio=s.s[i]/s.n,local=s.recent[i];
 return [v,v*ratio**2,v*ratio**6,local];
}
function teach(rule,s,x,y,plastic=true){
 if(![0,1].includes(y))throw Error('invalid label');
 const locked=pre(s,x),delta=y-locked.p;
 // A delayed error modulates the previous local eligibility, never the new observation.
 if(plastic&&s.n){
  const grad=[0,0,0,0];
  for(let j=0;j<x.length;j++){
   const old=basis(s,j);for(let i=0;i<4;i++)grad[i]+=x[j]*old[i];
  }
  const scale=.16/(1+.1*grad.reduce((a,g)=>a+g*g,0));
  for(let i=0;i<4;i++)rule.coeff[i]=clip(rule.coeff[i]+scale*delta*grad[i],-6,6);
  rule.times++;
 }
 s.n++;
 for(let j=0;j<x.length;j++){
  const v=x[j]*(2*y-1);s.s[j]+=v;s.recent[j]=.6*s.recent[j]+v;
  const f=basis(s,j);s.w[j]=clip(f.reduce((z,g,k)=>z+g*rule.coeff[k],0),-12,12);
 }
 return locked;
}
module.exports={create,fresh,pre,teach};
