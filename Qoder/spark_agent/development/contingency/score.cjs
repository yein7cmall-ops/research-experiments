'use strict';
const assert=require('node:assert/strict');
function avg(x){return x.reduce((p,q)=>p+q,0)/x.length;}
function interval(x){
  assert(x.length>1&&x.every(Number.isFinite));
  const n=x.length,mean=avg(x),half=1.96*Math.sqrt(avg(x.map(z=>(z-mean)**2))/(n-1));
  return {n,mean,lo:mean-half,hi:mean+half};
}
function goals(rows){
  const sum=k=>rows.reduce((v,r)=>v+r[k],0);
  // No survivor selection. Individuals with zero proposals contribute zero
  // to the paired effects. Pooled fractions below are descriptive only.
  const vs=k=>interval(rows.map(x=>x.plans?(x.first-x[k])/x.plans:0));
  const total=sum('plans'),coverage=rows.filter(x=>x.plans).length;
  return {coverage,total,first:sum('first'),uniformExpected:sum('alternative'),masked:sum('masked'),flipped:sum('flipped'),
    impossible:sum('impossible'),retries:sum('retry'),different:sum('changed'),met:sum('met'),abandon:sum('abandon'),
    advantage:vs('alternative'),maskedEffect:vs('masked'),flipEffect:vs('flipped'),
    supported:coverage>=rows.length/2&&vs('alternative').lo>.10&&vs('masked').lo>.10};
}
function score(rows){
  const by=f=>interval(rows.map(f));
  const stages=Array.from({length:4},(_,i)=>{
    const a=rows.map(x=>x.stages[i]),m=f=>interval(a.map(f));
    const real=goals(a.map(x=>x.real)),auto=goals(a.map(x=>x.ghost));
    const improve=m(x=>x.model.improve),combo=m(x=>x.model.combo),spurious=m(x=>x.model.spurious);
    const tail=m(x=>x.tail),flat=m(x=>x.flat),difference=m(x=>x.tail-x.flat);
    const freeVsFlat=m(x=>x.free-x.flatFree);
    const history=i%2?by(r=>r.stages[i-1].altHistory-r.stages[i].early):null;
    return {label:['switches','rewired','crossed','crossedRewired'][i],real,auto,improve,combo,spurious,
      tail,flat,difference,freeVsFlat,history,withoutGoal:m(x=>x.noGoal),hit:m(x=>x.model.hit),
      effect:improve.lo>.04&&combo.lo>.02&&spurious.mean<.25,
      choice:difference.lo>.1&&freeVsFlat.lo>.1&&(!history||history.lo>.05)};
  });
  const gates={effect:stages.every(x=>x.effect),choice:stages.every(x=>x.choice),
    unseenPair:stages[0].real.supported&&stages[2].real.supported};
  return {n:rows.length,stages,gates,complete:Object.values(gates).every(Boolean),
    replay:{identical:rows.filter(x=>x.playback.equivalent).length,
      live:by(x=>x.playback.on),replay:by(x=>x.playback.off),gap:by(x=>x.playback.on-x.playback.off),
      divergence:rows.filter(x=>x.playback.changedObservations>0).length},
    transfer:{zero:by(x=>x.zero.improve),learnt:by(x=>x.stages[2].model.improve),
      advantageVsFresh:by(x=>x.stages[2].model.improve-x.fresh.model.improve),
      firstVisitsVsFresh:by(x=>x.stages[2].initial-x.fresh.initial),goalsFresh:goals(rows.map(x=>x.fresh.real))}};
}
function display(summary){
  const round=o=>+o.mean.toFixed(4);
  console.table(summary.stages.map(x=>({stage:x.label,forecast:round(x.improve),joint:round(x.combo),auto:round(x.spurious),
    live:round(x.tail),flat:round(x.flat),delta:round(x.difference),past:x.history?round(x.history):null,
    goals:x.real.coverage,first:x.real.first,total:x.real.total,vsRandom:round(x.real.advantage),vsMask:round(x.real.maskedEffect),
    effect:x.effect,preference:x.choice,newGoal:x.real.supported})));
  console.log('gates',summary.gates,'replay gap',round(summary.replay.gap),'vs cold start on crossed',round(summary.transfer.advantageVsFresh));
}
module.exports={score,display};
