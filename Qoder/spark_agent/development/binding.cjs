'use strict';
// Test what becomes portable when the learner cannot know if the outcome follows
// the place or the stimulus. Both are inputs to one action cell. Only chosen outcomes teach.
const A=require('./archive.cjs'),C=require('../neuro/circuit'),assert=require('node:assert/strict');
const spec={seeds:[34001,34128],train:96,delay:384,eval:512,creditDelay:3,
 environments:['stimulus','location'],exposure:['rotating','stationary'],
 arms:['intact','cutFeature','cutPlace','cutBoth','extinguish'],
 setup:'Two complementary exposure histories share the same initial state. Valence depends on a randomly chosen activity ID or on its physical place. Physically exchange preferred and disfavored positions at test. Neither position nor feature is designated as useful in the brain. The two sets of synapses use the SAME prediction error from delayed consequences and start at zero. Interpose 384 neutral choices with no teaching. Reset transient activity before testing to isolate learned synapses. No new reward, except explicit zeros in extinction. Measure test choices 257..512.',
 gates:'In rotating exposure require advantage >0.05 in shares, majority wins and loss of advantage after cutting relevant connections for BOTH worlds, and zero difference if both cut. Contrast stationary exposure where ID vs place was not identifiable. Demand signal follows only the causally useful feature, including after exchanging positions. A demonstration of transfer of learned valuations, NOT human personality.'};
const ms=C.times(true);function rng(seed){let z=seed;return n=>{z^=z<<13;z^=z>>>17;z^=z<<5;return Math.floor((z>>>0)*n/4294967296);};}
const blank=()=>({fw:[0,0,0],pw:[0,0,0],age:[0,0,0],load:[0,0,0],pending:[],next:0,t:0});
function act(s,ids,env,arm){
 const value=ids.map((f,k)=>(arm==='cutFeature'||arm==='cutBoth'?0:s.fw[f])+(arm==='cutPlace'||arm==='cutBoth'?0:s.pw[k]));
 const drive=value.map((v,k)=>Math.max(4,Math.min(40,Math.round(13+8*v+1.5*s.age[k]-s.load[k]))));
 const lat=drive.map(v=>ms[v]),j=C.argFirst(lat,s.next);assert(j!==null);
 const f=ids[j],out=env(j,f);
 if(out!==null)s.pending.push({at:s.t+3,f,j,out,expect:value[j]});
 if(s.pending[0]?.at===s.t){
  const r=s.pending.shift(),error=r.out-r.expect;
  s.fw[r.f]+=.095*error;s.pw[r.j]+=.095*error;
 }
 for(let k=0;k<3;k++){s.age[k]=j===k?0:Math.min(12,1+s.age[k]);s.load[k]=.66*s.load[k]+5*(j===k);}
 s.next=(j+1)%3;s.t++;return {j,f};
}
function group(seed,location,rotating){
 const rnd=rng(seed*61987),pos=rnd(3),alt=(pos+1+rnd(2))%3;
 const hist=Array.from({length:96},()=>{const offset=rnd(3),step=1+rnd(2);return {map:[0,1,2].map(i=>rotating?(offset+i*step)%3:i),out:[rnd(1000),rnd(1000),rnd(1000)]};});
 const finalMap=[0,1,2];[finalMap[pos],finalMap[alt]]=[finalMap[alt],finalMap[pos]];
 function grow(side){
   const s=blank();for(const {map,out} of hist)act(s,map,(j,f)=>{const id=location?j:f; const p=id===pos?500+350*side:id===alt?500-350*side:500;return out[id]<p?1:-1;});
   for(let i=0;i<384;i++)act(s,[1,2,0],()=>null);
   const z=blank();z.fw=s.fw.slice();z.pw=s.pw.slice();return z;
 }
 const a=grow(1),b=grow(-1);
 function measure(z,arm){const s=structuredClone(z);let chosen=0;for(let i=0;i<512;i++){const r=act(s,finalMap,()=>arm==='extinguish'?0:null,arm);if(i>=256)chosen+=Number((location?r.j:r.f)===pos);}return chosen/256;}
 const deltas=Object.fromEntries(spec.arms.map(arm=>[arm,measure(a,arm)-measure(b,arm)]));assert.equal(deltas.cutBoth,0);
 if(!rotating){assert.deepEqual(a.fw,a.pw);assert.deepEqual(b.fw,b.pw);}
 return {seed,pos,alt,...deltas};
}
if(!A.plan('binding',['binding.cjs','../neuro/circuit.js'],spec))process.exit(0);
const rows=[],summary=[];
for(const environment of spec.environments)for(const exposure of spec.exposure){
 const samples=Array.from({length:128},(_,i)=>group(34001+i,environment==='location',exposure==='rotating'));rows.push({environment,exposure,samples});
 const m=Object.fromEntries(spec.arms.map(k=>[k,A.paired(samples.map(v=>v[k]))]));
 summary.push({environment,exposure,...m});
}
const gates=summary.filter(r=>r.exposure==='rotating').map(r=>r.intact.mean>.05&&r.intact.up>64&&r.cutBoth.equal===128&&r[r.environment==='location'?'cutPlace':'cutFeature'].mean<.05);
A.save('binding',{summary,gates,rows});console.table(summary.map(r=>({env:r.environment,history:r.exposure,difference:r.intact.mean,wins:r.intact.up,removeIdentity:r.cutFeature.mean,removePlace:r.cutPlace.mean,extinction:r.extinguish.mean})));console.log(gates);
