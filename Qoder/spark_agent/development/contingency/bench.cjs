'use strict';
// Device internals stay in the evaluator. A contact consists of two strokes,
// then a single observation. The apparatus returns to rest between contacts.
function rng(seed){let v=seed>>>0;return n=>{v=(v+0x6d2b79f5)>>>0;let k=v;k=Math.imul(k^k>>>15,k|1);k^=k+Math.imul(k^k>>>7,k|61);return Math.floor(((k^k>>>14)>>>0)*n/4294967296);};}
const array=(n,f)=>Array.from({length:n},(_,i)=>f(i));
function shuffle(r,n){const a=array(n,i=>i);for(let i=n-1;i;i--){const j=r(i+1);[a[i],a[j]]=[a[j],a[i]];}return a;}
function table(r){
  // spring switches: 3 first-stroke channels, 3 second-stroke ones, a
  // two-key latch, and an independent flicker. Never send this table to agent.
  const a=shuffle(r,4),b=shuffle(r,4),pins=shuffle(r,8),flip=r(256);
  const outcomes=array(16,m=>{
    const x=a[m>>2],y=b[m&3];
    return array(2,f=>[x===1,x===2,x===3,y===1,y===2,y===3,x===1&&y===3,f]
      .reduce((z,k,i)=>z^(+k<<pins[i]),flip));
  });
  return {outcomes,pins};
}
function build(seed,make=table){
  const r=rng(seed*43+5),w=make(r),order=shuffle(r,3);
  return {...w,original:order[0],other:order[1],auto:order[2]};
}
function sources(seed,t){
  // Independent random tapes for desire/exploration, external events and the
  // position of a port. They never advance conditionally on an earlier choice.
  const r=rng((Math.imul(seed,0x7feb352d)+t)>>>0);
  const e=rng((Math.imul(seed,0x4b73ce29)+Math.imul(t,79)+29)>>>0);
  return {ports:shuffle(r,3),random:{slot:r(3),tie:r(3),roam:r(4)===0,jitter:array(3,()=>r(7)-3),offset:r(16),motor:r(16)},
    flicker:e(2),ghost:e(16),probe:e(16)};
}
// A decoupled panel uses a hidden random motor trace. Its sensory distribution
// is the same as the live panel under uniform actions, not under a learned policy.
function emit(w,live,event,tape){
  const motor=event.id===live?event.move:tape.ghost;
  return w.outcomes[motor][tape.flicker];
}
module.exports={build,table,rng,array,shuffle,sources,emit};
