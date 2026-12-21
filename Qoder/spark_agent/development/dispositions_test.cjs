'use strict';
const A=require('./archive.cjs'),D=require('./dispositions'),assert=require('node:assert/strict');
const plan={seeds:[33001,33128],prelude:48,experience:96,pause:384,test:512,
 design:'Three otherwise identical motor cells. A seed chooses the physical locations of two potential activities in the experiment, not in the brain. Common initial choices. During experience one activity more often returns a resource and the other more often costs one; histories swapped in the twin. Third activity remains balanced. Only the consequence of chosen activity is experienced, after 3 ticks. Flush pending, then spend 384 choices in another context. Test in familiar context with all feedback omitted, ordinary zero feedback (explicit extinction), randomized relocation, unseen context, or reversed contingencies. 512 choices, final share over last 256. No clock knowledge by the circuit.',
 controls:'After pause reset ALL fast variables including pointer to the same values before testing the effect of copying only long-term weights. Independently disconnect and freeze; unmanipulated comparison keeps all variables. Relocation swaps positions of the previously rewarded stimuli so physical habits are separated from following the stimulus. Novel uses the never-trained feature 3 on all sites. Neural activity-specific connections do not share weights across locations.',
 gate:'Familiar-context bias requires paired target share gain >.05 and >64 wins for both unmodified and slow-only tests with zero sham and disconnected differences. Cross-setting preference separately requires relocated gain >.05 and majority wins. Extinction and reversal reveal changeability. No human-personality interpretation.'};
function random(seed){let x=seed>>>0;return ()=>{x^=x<<13;x^=x>>>17;x^=x<<5;return (x>>>0)/4294967296;};}
const weights=s=>s.history.map(r=>r.w.slice());
function one(seed){
 const rand=random(seed*49037),j=Math.floor(rand()*3),k=(j+1+Math.floor(rand()*2))%3;
 const base=D.create(),known=[0,1,2],away=[1,2,0];
 for(let t=0;t<48;t++)D.act(base,known,()=>null);
 const hits=Array.from({length:96},()=>[rand(),rand(),rand()]);
 function grow(side,freeze=false){
   const q=structuredClone(base);
   for(let n=0;n<96;n++)D.act(q,known,i=>hits[n][i]<(i===j?.5+side*.32:i===k?.5-side*.32:.5)?1:-1,{freeze});
   for(let n=0;n<384;n++)D.act(q,away,()=>null,{freeze});
   assert(!q.pending.length);return q;
 }
 const a=grow(1),b=grow(-1),fa=grow(1,true),fb=grow(-1,true);
 assert.deepEqual(fa,fb);
 function test(q,kind){
   const s=structuredClone(q);if(kind!=='natural'){
    const z=D.create();z.history.forEach((r,i)=>r.w=s.history[i].w.slice());Object.assign(s,z);
   }
   const inputs=known.slice();let target=j;
   if(kind==='relocated'){[inputs[j],inputs[k]]=[inputs[k],inputs[j]];target=k;}
   if(kind==='novel')inputs.fill(3);
   const seq=[];for(let n=0;n<512;n++){
    const r=D.act(s,inputs,i=>kind==='extinction'?0:kind==='reversal'?(i===j?-1:i===k?1:0):null,{disconnect:kind==='cut'});
    seq.push(r.motor.j);
   }
   return {share:seq.slice(256).filter(x=>x===target).length/256,early:seq.slice(0,32).filter(x=>x===target).length/32,seq};
 }
 const out={seed,j,k,wa:weights(a),wb:weights(b)};
 for(const mode of ['natural','slowOnly','cut','novel','relocated','extinction','reversal','sham']){
  const x=test(mode==='sham'?fa:a,mode),y=test(mode==='sham'?fb:b,mode);
  if(['cut','novel','sham'].includes(mode))assert.deepEqual(x.seq,y.seq);
  out[mode]={a:x.share,b:y.share,early:x.early-y.early,diff:x.share-y.share};
 }
 return out;
}
if(!A.plan('dispositions_test',['dispositions_test.cjs','dispositions.js','../neuro/circuit.js'],plan))process.exit(0);
const rows=Array.from({length:128},(_,i)=>one(33001+i));
const summary=Object.fromEntries(['natural','slowOnly','cut','novel','relocated','extinction','reversal','sham'].map(k=>[k,{...A.paired(rows.map(x=>x[k].diff)),early:A.mean(rows.map(x=>x[k].early))}]));
const ok=m=>m.mean>.05&&m.up>64;
const gates={familiar:ok(summary.natural)&&ok(summary.slowOnly)&&summary.cut.equal===128&&summary.sham.equal===128,relocated:ok(summary.relocated)};
A.save('dispositions_test',{summary,gates,rows});console.table(summary);console.log(gates);
