'use strict';
const B=require('./agent.cjs'),W=require('./bench.cjs'),second=require('./second.cjs'),effects=require('./effects.cjs');
const assert=require('node:assert/strict'), {hash}=require('../archive.cjs');
const freeze=s=>hash(JSON.stringify(s));
const N=512,late=128;
function stationStats(){return {plans:0,first:0,alternative:0,masked:0,flipped:0,retry:0,changed:0,met:0,abandon:0,feasible:0,impossible:0};}
function stage(s,w,live,seed,options={}){
  const {mode='',trace=false,length=N,disconnect=false}=options;
  const start=freeze(s),real=stationStats(),ghost=stationStats(),records=Buffer.alloc(length*10),targets=[];
  let count=0,early=0,mid=0,free=0,eligible=0;
  for(let step=0;step<length;step++){
    const q=W.sources(seed,s.t),e=B.choose(s,q.ports,q.random,mode),actual=disconnect?-1:live;
    const target=e.id===live,g=e.goal,p=s.panels[e.id],z=target?real:ghost;
    if(step<32)early+=+target;
    if(step<128)mid+=+target;
    if(step>=length-late){count+=+target;if(!q.random.roam){free+=+target;eligible++;}}
    const y=W.emit(w,actual,e,q);
    // The only executed observation below is y. All alternatives are read by
    // the external evaluator after committing the chosen move and goal.
    let alternative=0,masked=0,flipped=0;
    if(g&&!g.tries){
      assert.equal(s.t,g.born);
      assert(!p.seen.some((known,x)=>known&&B.satisfied(g,x)),'not a new combination');
      for(let i=0;i<8;i++)if(g.mask>>i&1)assert(p.seen.some((known,x)=>known&&((x^g.bits)>>i&1)===0));
      const alt=m=>+B.satisfied(g,W.emit(w,actual,{...e,move:m},q));
      const twin={...g,bits:g.bits^(g.mask&-g.mask)};
      const otherMotor=B.pursue(p,twin,q.random.offset,mode);
      alternative=W.array(16,alt).reduce((a,b)=>a+b,0);
      masked=alt(q.random.motor);flipped=alt(otherMotor);
      z.plans++;z.first+=+B.satisfied(g,y);z.alternative+=alternative/16;z.masked+=masked;z.flipped+=flipped;
      z.feasible+=+(alternative>0);z.impossible+=+(alternative===0);
    }
    if(g&&g.tries){z.retry++;z.changed+=+(!(g.used>>e.move&1));}
    const state=B.observe(s,y,mode);
    if(g){
      if(state==='met')z.met++;
      if(state==='abandon')z.abandon++;
      if(state!=='retry')assert.equal(p.goal,null);
      if(trace)targets.push({t:e.t,id:e.id,live:target,mask:g.mask,bits:g.bits,born:g.born,attempt:g.tries+1,move:e.move,y,state});
    }
    const k=10*step;
    records[k]=e.id|(e.move<<2)|(+q.random.roam<<6);records[k+1]=y;records[k+2]=g?.mask||0;records[k+3]=g?.bits||0;
    records[k+4]=g?g.tries+1:0;records[k+5]=alternative;records[k+6]=masked|(flipped<<1);records[k+7]=p.gain+48;
    records[k+8]=q.ghost|(q.flicker<<4);records[k+9]=q.random.motor;
  }
  const end=freeze(s),model=effects(s,w,live);assert.equal(end,freeze(s));
  const o={start,end,live,early:early/32,initial:mid/128,tail:count/late,free:eligible?free/eligible:null,real,ghost,model};
  if(trace){o.raw=records.toString('base64');o.targets=targets;}
  return o;
}
// Compare the original and replay worlds from the same checkpoint. First, verify
// observational equivalence. Then change the motor random stream, never the feedback
// by hand: a replaying port ignores actual moves and acts on the original motor tape.
function replay(s,w,seed){
  const history=structuredClone(s),backup=structuredClone(s),live=w.original;
  const old=[];
  for(let i=0;i<256;i++){
    const q=W.sources(seed,history.t),a=B.choose(history,q.ports,q.random),y=W.emit(w,live,a,q);
    const b=B.choose(backup,q.ports,q.random);assert.deepEqual(b,a);
    B.observe(history,y);B.observe(backup,y);old.push(a.move);
  }
  assert.equal(freeze(history),freeze(backup));
  const real=structuredClone(s),tape=structuredClone(s);let on=0,off=0,diff=0;
  for(let i=0;i<256;i++){
    const q=W.sources(seed,real.t);
    const random={...q.random,motor:q.probe};
    const a=B.choose(real,q.ports,random),b=B.choose(tape,q.ports,random);
    const ya=W.emit(w,live,a,q),yb=W.emit(w,live,{...b,move:old[i]},q);
    if(a.id===b.id&&a.move===b.move&&ya!==yb)diff++;
    B.observe(real,ya);B.observe(tape,yb);
    if(i>=128){on+=+(a.id===live);off+=+(b.id===live);}
  }
  return {equivalent:freeze(history)===freeze(backup),on:on/128,off:off/128,changedObservations:diff};
}
function life(seed,example=false){
  const worlds=[W.build(seed),W.build(seed+300000,second)],s=B.birth(),flat=B.birth(),noGoal=B.birth();
  const out={seed,stages:[],examples:[]};
  for(const [k,w] of worlds.entries()){
    const alt=structuredClone(s),cold=B.birth();cold.t=s.t;
    const before=freeze(s);
    if(k===1){out.zero=effects(s,w,w.original);out.fresh=stage(cold,w,w.original,seed);}
    const fork=stage(alt,w,w.other,seed);
    assert.equal(before,freeze(s));
    for(const [side,live] of [w.original,w.other].entries()){
      const first=side===0;
      if(!first){
        const otherHistory=stage(alt,w,w.other,seed,{length:128});
        if(k===0)out.playback=replay(s,w,seed);
        out.stages.at(-1).altHistory=otherHistory.early;
      }
      const observed=stage(s,w,live,seed,{trace:true});
      if(first)assert.equal(fork.start,observed.start);
      if(out.stages.length)assert.equal(out.stages.at(-1).end,observed.start,'gap in main life');
      const blocked=stage(flat,w,live,seed,{mode:'flat'}),without=stage(noGoal,w,live,seed,{mode:'noGoal'});
      if(example)out.examples.push(observed.targets);
      delete observed.targets;
      out.stages.push({...observed,flat:blocked.tail,flatFree:blocked.free,noGoal:without.tail,flatEnd:blocked.end});
    }
  }
  assert.equal(s.t,2048);
  return out;
}
module.exports={life,stage};
