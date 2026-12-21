'use strict';
// One shared plasticity rule. Only delayed prequential errors train its reliability signal.
// No knowledge of the source channel, regime, task difficulty, test labels or episode number.
const M=require('./shared_plasticity'),C=require('../neuro/circuit');
const ms=C.times(true),clip=(x,a,b)=>Math.max(a,Math.min(b,x));
const init=()=>({rule:M.create(),link:[0,0,0,0],learned:0});
const fresh=()=>({cell:M.fresh(),recent:0,errors:0});
function read(g,s,x,ablate=false){
 const {cell:m}=s;
 const raw=m.w.reduce((z,w,j)=>z+w*x[j],0);
 const n=m.n;
 const evidence=n?m.s.reduce((t,v)=>Math.max(t,Math.abs(v)),0)/n:0;
 const inputs=[1,evidence,Math.min(n,8)/8,s.recent];
 const gain=ablate?1:2/(1+Math.exp(-inputs.reduce((v,a,i)=>v+a*g.link[i],0)));
 const z=clip(Math.round(gain*raw),-12,12),latency=[ms[14-z],ms[14+z]];
 return {inputs,raw,gain,latency,p:C.decode(latency)};
}
function update(g,s,x,y,train=false,ablate=false){
 const f=read(g,s,x,ablate),err=y-f.p;
 M.teach(g.rule,s.cell,x,y,train);
 if(train&&!ablate){
  const step=.08*err*clip(f.raw,-5,5)*f.gain*(1-.5*f.gain);
  g.link=g.link.map((w,j)=>clip(w+step*f.inputs[j],-8,8));g.learned++;
 }
 s.recent=.5*s.recent+.5*Math.abs(err);s.errors+=err*err;
 return f;
}
module.exports={init,fresh,read,update};
