// Closed, numeric update-rule language. Its data never become executable source.
// Every accepted generation uses its own proposal distribution for the next generation.
const Recursive=((C)=>{
 'use strict';
 const times=C.times(true),clip=(x,a,b)=>Math.min(b,Math.max(a,x));
 function initial(){return {rule:[1,0,0,0],step:[.6,.4,.4,.4],salience:[1,1,1,1],generation:0};}
 function trial(){return {w:[0,0,0,0,0,0],trace:[0,0,0,0,0,0],prev:0};}
 function read(s,x){const current=clip(Math.round(s.w.reduce((v,w,i)=>v+w*x[i],0)),-12,12);const latency=[times[14-current],times[14+current]];return {p:C.decode(latency),latency};}
 function learn(g,s,x,y){
   const p=read(s,x).p,error=y-p;
   const [base,elig,contradiction,retention]=g.rule;
   for(let i=0;i<6;i++){
    const pre=x[i],synapse=s.w[i];
    const opposing=+(synapse*pre*error<0);
    const rate=clip(base+elig*Math.abs(s.trace[i])+contradiction*opposing,.02,5);
    s.w[i]=clip(synapse*(1-clip(retention,0,.75))+rate*error*pre,-10,10);
    s.trace[i]=clip(.7*s.trace[i]+pre*error,-3,3);
   }
   s.prev=p;return p;
 }
 function propose(g,r,recursive=true){
   const a=recursive?g:initial();let v=r()*a.salience.reduce((x,y)=>x+y,0),idx=0;
   while(idx<3&&v>=a.salience[idx])v-=a.salience[idx++];
   const delta=(r()<.5?-1:1)*a.step[idx]*(.5+r());
   const q=structuredClone(g);q.rule[idx]=clip(q.rule[idx]+delta,idx===0?.05:idx===3?0:-2,idx===3?.75:4);
   return {q,idx};
 }
 function accept(g,c,improved,recursive=true){
   const h=improved?structuredClone(c.q):structuredClone(g);
   if(improved)h.generation++;
   if(recursive){
    h.step[c.idx]=clip(g.step[c.idx]*(improved?1.16:.85),.05,1.2);
    h.salience[c.idx]=clip(g.salience[c.idx]*(improved?1.3:.93),.25,3);
   }
   return h;
 }
 return {initial,trial,read,learn,propose,accept};
})(typeof module==='undefined'?Circuit:require('../neuro/circuit.js'));
if(typeof module!=='undefined')module.exports=Recursive;
