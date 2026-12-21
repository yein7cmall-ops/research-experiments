// Local event-driven neural agent. No world, law, seed, intervention or answer tables here.
const Organism = ((C) => {
  'use strict';
  const cells=[0,1,2], times=C.times(true);
  const clip=(x,a,b)=>Math.min(b,Math.max(a,x));
  const codes=Array.from({length:8},(_,k)=>({a:k>>2,b:k>>1&1,c:k&1}));
  // Nonlinear dendrites: coincident AB, AC and BC events must all survive.
  // A complete conjunction owns one signed plastic synapse onto an opposed soma pair.
  function branch(x,delay=[4,2,0]){
    const pre=C.encode(x,true,delay);
    const i=pre.slice(6,10).findIndex(t=>t>=0), j=pre.slice(10,14).findIndex(t=>t>=0),k=pre.slice(14).findIndex(t=>t>=0);
    return i>=0&&j>=0&&k>=0 && pre[6+i]===pre[10+j]&&pre[6+i]===pre[14+k] ? i*2+(j&1):-1;
  }
  const initial=()=>({w:Array(8).fill(0),coherence:0,support:0,conflict:0,age:0,load:0,trace:0,visits:0,revisions:0});
  const create=()=>({t:0,next:0,sites:cells.map(initial)});
  const copy=s=>JSON.parse(JSON.stringify(s));
  function race(s,energy,opts={}){
    if(!Number.isInteger(energy)||energy<0||energy>32)throw RangeError('energy');
    // Tonic drive, fatigue and a prior on effort are engineered. Only error trace is experience-dependent.
    const pressure=opts.noEnergy?0:Math.max(0,14-energy);
    const drive=s.sites.map((r,j)=>clip(Math.round(10+Math.min(28,2*r.age)+r.trace/16-r.load/16+pressure*[0,1,-1][j]*.44),4,40));
    const latency=drive.map((v,j)=>opts.blockMotor&(1<<j)?C.quiet:times[v]);
    const winner=C.argFirst(latency,s.next);
    let j=winner;
    if(opts.forced!==undefined){if(!cells.includes(opts.forced)||latency[opts.forced]===C.quiet)throw Error('bad clamp');j=opts.forced;}
    return {j,drive,latency,winner,pressure};
  }
  function read(r,id,opts={}){
    const w=id<0||opts.cutRead?0:r.w[id];
    // Shared confidence gate from repeated pre/post agreement. It cannot encode output sign.
    const gate=opts.noGate?1:clip((r.coherence-1)/Math.max(5,r.support*.8),0,1);
    const delta=Math.round(Math.sign(w)*Math.min(12,Math.abs(w)*6)*gate);
    const drive=[14-delta,14+delta];
    const latency=drive.map((v,i)=>opts.blockReadout&(1<<i)?C.quiet:times[v]);
    return {w,gate,drive,latency,p:C.decode(latency)};
  }
  function probe(s,j,opts={}){return codes.map((_,i)=>read(s.sites[j],i,opts).p);}
  function observe(s,energy,sense,answer,opts={}){
    const motor=race(s,energy,opts),j=motor.j;
    if(j===null)return {idle:true,at:s.t,motor,j};
    const x=sense(j),id=opts.cutInput?-1:branch(x,opts.delay),r=s.sites[j];
    const out=read(r,id,opts),p=out.p;
    const y=answer(j,p);
    if(y!==0&&y!==1)throw Error('bad feedback');
    const error=y-p, before=id<0?0:r.w[id];
    let revised=false;
    if(!opts.freeze && id>=0 && out.latency.some(v=>v<C.quiet)){
      const sign=Math.sign(error);
      const contradiction=before*sign<0;
      // Unsigned plasticity gate compares independent visits, not accuracy on the present label after updating.
      if(before!==0){
        r.support=Math.min(32,r.support+1);
        r.coherence=clip(r.coherence+(contradiction?-1:1),-6,r.support);
      }
      r.conflict=Math.max(0,r.conflict-1);
      if(contradiction&&Math.abs(error)>.72){
        if(r.conflict>0&&!opts.noRevision){
          // Depress old synapses on this site only after repeated high-confidence contradictions.
          r.w.fill(0);r.revisions++;r.conflict=0;r.coherence=0;r.support=0;revised=true;
        } else r.conflict=6;
      }
      // Bipolar event update; stronger error reverses a contradictory active synapse quickly.
      const v=r.w[id];
      r.w[id]=clip(v+(Math.abs(error)>.72&&!opts.noRevision?Math.abs(v)+1:1)*sign,-6,6);
    }
    for(const k of cells){const a=s.sites[k];a.age=k===j?0:Math.min(32,a.age+1);a.load=Math.round(a.load*7/8)+(k===j?48:0);a.trace=Math.floor(a.trace*3/4);}
    if(!opts.cutReturn)r.trace=Math.min(224,r.trace+Math.round(196*Math.max(0,Math.abs(error)-.46)));
    r.visits++;s.next=(j+1)%3;
    return {at:s.t++,j,x,id,p,y,motor,out,before,after:id<0?0:r.w[id],trace:r.trace,revised};
  }
  return {create,copy,branch,read,probe,race,observe,codes};
})(typeof module==='undefined'?Circuit:require('../neuro/circuit.js'));
if(typeof module!=='undefined')module.exports=Organism;
