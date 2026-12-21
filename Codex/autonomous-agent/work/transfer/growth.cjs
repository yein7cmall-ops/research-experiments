'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const {paired}=require('../experiment/run.cjs');
const seed32=(seed,label)=>crypto.createHash('sha256').update('grow/'+seed+'/'+label).digest().readUInt32LE(0);
function rng(s){return ()=>{s=(s+0x6d2b79f5)>>>0;let t=Math.imul(s^(s>>>15),s|1);t^=t+Math.imul(t^(t>>>7),t|61);return ((t^(t>>>14))>>>0)/2**32;};}
const sign=x=>x<0?-1:1,coin=r=>r()<.5?-1:1;
function axle(r){
  const u=coin(r),v=coin(r);
  return {latent:[u,v],inputs:[u+v+.4*(r()-.5),u-v+.4*(r()-.5)]};
}
function encode(x){
  let bits=0;
  for(let i=0;i<16;i+=2){
    if(x[i]+x[i+1]<0)bits|=1<<i;
    if(x[i]-x[i+1]<0)bits|=1<<(i+1);
  }
  return bits;
}
function output(bits,mask){
  let n=bits&mask,y=1;while(n){y=-y;n&=n-1;}return y;
}
function expr(mask){
  return Array.from({length:16},(_,j)=>mask&(1<<j)?'sgn(x'+(j&~1)+(j%2?'-':'+')+'x'+(j|1)+')':'').filter(Boolean).join(' × ')||'1';
}
function trainSource(type,r){
  let miss=0;
  const op=type.map(k=>{
    const loss=[0,0];
    for(let i=0;i<32;i++){
      const {inputs:[a,b],latent}=axle(r),action=coin(r),ok=action===latent[k],target=ok?action:-action;
      miss+=+!ok;loss[0]+=+(sign(a+b)!==target);loss[1]+=+(sign(a-b)!==target);
    }
    return +(loss[1]<loss[0]);
  });
  return {op,miss,reads:512};
}
// 每一条反馈只增加一条约束。高位消元，低位回代。无须生成候选子集清单。
function solve(rows,space){
  const basis=Array(16).fill(null);let rank=0;
  for(const [bits,y] of rows){
    let v=bits&space,t=+(y<0);
    while(v){
      const j=31-Math.clz32(v);
      if(!basis[j]){basis[j]=[v,t];rank++;break;}
      v^=basis[j][0];t^=basis[j][1];
    }
    if(!v&&t)return {contradiction:true};
  }
  if(rank!==pop(space))return {};
  let mask=0;
  for(let i=0;i<16;i++)if(basis[i]){
    const [v,t]=basis[i];if(+(output(v,mask)<0)!==t)mask|=1<<i;
  }
  return {mask};
}
function pop(n){let v=0;while(n){n&=n-1;v++;}return v;}
function maskFor(op){return op.reduce((m,t,i)=>m|(1<<(2*i+t)),0);}
const config={
  full:{},fullRecall:{memory:true},source:{source:true},cache:{source:true,memory:true},
  grow:{source:true,memory:true,expand:true},freeze:{source:true,freeze:true}
};
function agent(options,parents){
  const basic=options.source?maskFor(parents):65535;
  let space=basic,deployed=null,pending=null,verified=0,history=[],rows=[],events=[],turn=0,expansions=0,suspicion=0;
  function propose(){
    if(options.memory){
      const hit=history.find(m=>rows.every(([v,y])=>output(v,m)===y));
      if(hit!==undefined){pending={mask:hit,from:'recall'};verified=0;return;}
    }
    let s=solve(rows,space);
    if(s.contradiction){
      if(options.expand&&space!==65535){
        space=65535;expansions++;events.push({turn,kind:'expand'});
        s=solve(rows,space);
      }
      if(s.contradiction){rows=rows.slice(-1);return;}
    }
    if(s.mask!==undefined){pending={mask:s.mask,from:'solve'};verified=0;}
  }
  return {step({read,attempt}){
    turn++;
    const x=Array.from({length:16},(_,i)=>read(i)),bits=encode(x);
    const predMask=deployed??pending?.mask??0;
    const action=output(bits,predMask),ok=attempt(action),label=ok?action:-action;
    if(deployed!==null){
      suspicion=Math.max(0,suspicion+(ok?-1:3));
      if(!ok&&!options.freeze&&(!options.patient||suspicion>=7)){
        suspicion=0;
        events.push({turn,kind:'reject',mask:deployed});deployed=null;space=basic;rows=[];pending=null;
      } else return {miss:+!ok,active:deployed};
    }
    rows.push([bits,label]);
    if(pending){
      if(ok){
        if(++verified===8){
          deployed=pending.mask;
          events.push({turn,kind:pending.from,mask:deployed,terms:pop(deployed),expr:expr(deployed)});
          if(options.memory)history=[deployed,...history.filter(m=>m!==deployed)];
          rows=[];pending=null;
        }
        return {miss:+!ok,active:deployed};
      }
      pending=null;
    }
    propose();
    return {miss:+!ok,active:deployed};
  },report:()=>({events,expansions})};
}
function scenario(seed,noise=0,variants=config){
  const r=rng(seed32(seed,'source')),type=Array.from({length:8},()=>+(r()<.5));
  const src=trainSource(type,r),rd=rng(seed32(seed,'tasks'));
  const targets=[2,4,3].map(n=>{
    const indices=Array.from({length:8},(_,i)=>i);
    for(let j=7;j>0;j--){const k=Math.floor(rd()*(j+1));[indices[j],indices[k]]=[indices[k],indices[j]];}
    return indices.slice(0,n).map(i=>2*i+type[i]);
  });
  targets.push(targets[0].slice());
  const lengths=Array.from({length:4},()=>128+Math.floor(rd()*65));
  const result={seed,src,lengths};
  for(const id of ['same','flip']){
    const rt=rng(seed32(seed,'world')),feedback=rng(seed32(seed,'noise')),sets=targets.map(g=>g.slice());
    if(id==='flip')sets[2][0]^=1;
    const methods=Object.fromEntries(Object.entries(variants).map(([k,v])=>[k,agent(v,src.op)]));
    const scores=Object.fromEntries(Object.keys(variants).map(k=>[k,{miss:0,reads:0,phases:[]}]));
    for(let phase=0;phase<4;phase++){
      const truth=sets[phase].reduce((m,j)=>m|(1<<j),0);
      for(const z of Object.values(scores))z.phases.push({miss:0,first24:0,delay:null,wrongAccepted:0});
      for(let i=0;i<lengths[phase];i++){
        const ax=Array.from({length:8},()=>axle(rt)),x=ax.flatMap(a=>a.inputs),latent=ax.flatMap(a=>a.latent);
        const target=sets[phase].reduce((s,j)=>s*latent[j],1);
        assert.equal(output(encode(x),truth),target);
        const toggle=feedback()<noise;
        for(const [k,a] of Object.entries(methods)){
          let paid=0,committed=false,actualMiss;
          const o=a.step({read:j=>{assert(!committed&&j===paid&&paid<16);paid++;return x[j];},
            attempt:y=>{assert(!committed&&paid===16&&Math.abs(y)===1);committed=true;actualMiss=+(y!==target);return (y===target)!==toggle;}});
          assert(committed);
          assert.equal(o.miss,actualMiss^(+toggle));
          const z=scores[k],b=z.phases[phase];z.miss+=actualMiss;z.reads+=paid;b.miss+=actualMiss;
          if(i<24)b.first24+=actualMiss;
          if(o.active===truth&&b.delay===null)b.delay=i+1;
          if(o.active!==null&&o.active!==truth)b.wrongAccepted++;
        }
      }
    }
    for(const [k,a] of Object.entries(methods))Object.assign(scores[k],a.report());
    result[id]={sets,scores};
  }
  return result;
}
function report(noise){
const rows=Array.from({length:128},(_,i)=>scenario(2001+i,noise));
const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
const summary={n:rows.reduce((n,x)=>n+x.lengths.reduce((s,v)=>s+v,0),0),sourceMiss:mean(rows.map(r=>r.src.miss))};
for(const id of ['same','flip']){
  const tab=summary[id]={};
  for(const k of Object.keys(config)){
    const a=rows.map(r=>r[id].scores[k]);
    const phase=j=>a.map(z=>z.phases[j]);
    const total=a.reduce((s,z)=>s+z.miss,0);
    assert(a.every((s,i)=>s.reads===rows[i].lengths.reduce((x,y)=>x+y,0)*16));
    tab[k]={total,error:total/summary.n,meanMiss:mean(a.map(z=>z.miss)),return24:mean(phase(3).map(b=>b.first24)),
      thirdMiss:mean(phase(2).map(b=>b.miss)),resolved:phase(2).filter(b=>b.delay!==null).length,
      expansions:a.reduce((s,z)=>s+z.expansions,0),recalls:a.reduce((s,z)=>s+z.events.filter(e=>e.kind==='recall').length,0),
      wrongSteps:a.reduce((s,z)=>s+z.phases.reduce((v,p)=>v+p.wrongAccepted,0),0)};
  }
  for(const [a,b] of [['grow','cache'],['grow','fullRecall'],['cache','source'],['source','full']]){
    const diff=rows.map(r=>r[id].scores[a].miss-r[id].scores[b].miss);
    tab[a+'-'+b]=paired(diff);
  }
  tab.returnDiff=paired(rows.map(r=>r[id].scores.cache.phases[3].first24-r[id].scores.source.phases[3].first24));
}
fs.writeFileSync(path.join(__dirname,noise?'noise'+Math.round(noise*100)+'.json':'growth.json'),JSON.stringify({summary,rows})+'\n');
console.log('Feedback flip',noise,summary.flip.grow,summary.flip.fullRecall);
}
if(require.main===module)for(const noise of [0,.01,.05])report(noise);
module.exports={agent,solve,encode,output,expr,scenario};
