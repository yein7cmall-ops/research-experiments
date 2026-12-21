'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const {create,sparse}=require('./learner.cjs'),{paired}=require('../experiment/run.cjs');
const price=.07;
const seed32=(seed,str)=>crypto.createHash('sha256').update('joint-1/'+seed+'/'+str).digest().readUInt32BE(0);
function rng(s){return ()=>{s=(s+0x6d2b79f5)>>>0;let t=Math.imul(s^(s>>>15),s|1);t^=t+Math.imul(t^(t>>>7),t|61);return ((t^(t>>>14))>>>0)/2**32;};}
const coin=r=>r()<.5?-1:1;
function generate(seed,id){
  const r=rng(seed32(seed,'target'));
  const sizes=id==='extra'?[3,2,5,4,3]:[2,4,3,2];
  const masks=sizes.map(size=>{
    const indices=Array.from({length:8},(_,i)=>i);let mask=0;
    for(let j=0;j<size;j++){
      const i=Math.floor(r()*indices.length);mask|=1<<(2*indices.splice(i,1)[0]+ +(r()<.5));
    }
    return mask;
  });
  if(id!=='novel')masks[masks.length-1]=masks[0];
  else if(masks[masks.length-1]===masks[0])masks[masks.length-1]=((masks[0]&0x5555)<<1)|((masks[0]&0xaaaa)>>1);
  if(id==='stable')masks.fill(masks[0]);
  const durations=sizes.map(()=>id==='short'?40+Math.floor(r()*25):160+Math.floor(r()*65));
  const num=durations.reduce((s,x)=>s+x,0);
  const world=rng(seed32(seed,'input')),feedback=rng(seed32(seed,'feedback'));
  const noise=id==='clean'?0:id==='noisy'?.05:.01;
  const rows=[];let t=0;
  for(let phase=0;phase<masks.length;phase++){
    for(let i=0;i<durations[phase];i++){
      const x=[];let y=1;
      for(let j=0;j<8;j++){
        const u=coin(world),v=coin(world);
        x.push(u+v+.4*(world()-.5),u-v+.4*(world()-.5));
        const k=(masks[phase]>>(2*j))&3;
        if(k)y*=k===1?u:v;
      }
      rows.push({t:++t,i,phase,x,y,flip:feedback()<noise,mask:masks[phase]});
    }
  }
  return {num,masks,durations,rows};
}
const configs={joint:{},learned:{mode:'learned'},pair:{mode:'pair'},full:{mode:'full'},forget:{memory:false},freeze:{freeze:true},exact:{correct:false},instant:{instant:true}};
const methods=['zero',...Object.keys(configs)];
const total=()=>({n:0,miss:0,reads:0,learnReads:0,checkedReads:0,activeReads:0,return24:0,learnSteps:0,withdrawals:0,recalls:0,accepted:0});
const loss=a=>(a.miss+price*a.reads)/a.n;
function execute(p,w){
  let used=0,reads=0,done=false,actual;
  const read=j=>{assert(!done&&Number.isInteger(j)&&j>=0&&j<16&&!(used&(1<<j)));used|=1<<j;reads++;return w.x[j];};
  const attempt=s=>{assert(!done&&Math.abs(s)===1);done=true;actual=s;return (s===w.y)!==w.flip;};
  const step=p.step(Object.freeze({read,attempt}));
  assert(done&&actual===step.action);
  return {...step,reads,used,miss:+(actual!==w.y)};
}
function one(seed,id,trace){
  const {num,masks,durations,rows}=generate(seed,id);
  const record={seed,num,durations,masks,methods:{}};
  for(const m of methods){
    const p=m==='zero'?{step:({attempt})=>{attempt(1);return {state:'zero',action:1,active:null};},events:[]}:create(configs[m]);
    const z=record.methods[m]=total();z.delays=masks.map(()=>null);
    for(const w of rows){
      const step=execute(p,w);
      z.n++;z.miss+=step.miss;z.reads+=step.reads;
      if(step.state==='learning'){z.learnReads+=step.reads;z.learnSteps++;}
      if(step.state==='checking')z.checkedReads+=step.reads;
      if(step.state==='active')z.activeReads+=step.reads;
      if(w.phase===masks.length-1&&w.i<24)z.return24+=step.miss;
      if(step.active===w.mask&&z.delays[w.phase]===null)z.delays[w.phase]=w.i+1;
      if(trace&&m==='joint')trace.push({t:w.t,phase:w.phase+1,flip:w.flip,...step});
    }
    assert.equal(z.n,num);assert.equal(z.learnReads+z.checkedReads+z.activeReads,z.reads);
    z.withdrawals=p.events.filter(e=>e.kind==='drop').length;z.recalls=p.events.filter(e=>e.kind==='recall').length;
    z.accepted=p.events.filter(e=>!!e.expr).length;
    if(m==='joint')z.events=p.events;
    z.loss=loss(z);
  }
  const a=record.methods;
  assert(a.zero.reads===0&&a.full.reads===16*num);
  for(const k of ['pair','full']){
    for(const f of ['miss','learnSteps','recalls','withdrawals','return24','delays'])assert.deepEqual(a.joint[f],a[k][f]);
    assert(a.joint.reads<=a[k].reads);
  }
  return record;
}
const mean=a=>a.reduce((x,y)=>x+y,0)/a.length;
function summarize(rows){
  const scores={},comparisons={};
  for(const m of methods){
    const z=rows.map(r=>r.methods[m]);
    const t=scores[m]={};
    for(const k of Object.keys(total()))t[k]=z.reduce((s,v)=>s+v[k],0);
    t.error=mean(z.map(v=>v.miss/v.n));t.avgReads=mean(z.map(v=>v.reads/v.n));t.loss=mean(z.map(v=>v.loss));
    t.last24=mean(z.map(v=>v.return24));t.allStages=z.filter(v=>v.delays.every(n=>n!==null)).length;
    if(m!=='joint')comparisons['joint-'+m]=paired(rows.map(r=>r.methods.joint.loss-r.methods[m].loss));
  }
  for(const m of ['zero','pair'])comparisons['learned-'+m]=paired(rows.map(r=>r.methods.learned.loss-r.methods[m].loss));
  return {seeds:rows.length,scores,comparisons};
}
function run(dev){
  const trace=[],summary={},data={};
  for(const id of dev?['main','noisy','short']:['main','clean','noisy','stable','short','novel','extra']){
    const start=dev?2501:id==='extra'?3401:3001;
    const rows=Array.from({length:dev?16:128},(_,i)=>one(start+i,id,i===0&&id==='main'?trace:null));
    data[id]=rows;summary[id]=summarize(rows);
    console.table(Object.fromEntries(methods.map(k=>{const z=summary[id].scores[k];return [id+'/'+k,{loss:z.loss,error:z.error,reads:z.avgReads,all:z.allStages,return24:z.last24}]})));
    console.log(summary[id].comparisons['joint-zero']);
  }
  if(!dev)for(const [name,val] of Object.entries({summary,data,trace})){
    fs.writeFileSync(path.join(__dirname,name+'.json'),JSON.stringify(val)+'\n');
  }
}
if(require.main===module)run(process.argv.includes('--dev'));
module.exports={one,generate,execute,configs,summarize};
