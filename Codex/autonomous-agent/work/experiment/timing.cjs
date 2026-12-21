'use strict';
// 固定八车一张第三读额度。独立比较选车时机，读数及正式动作预算逐块一致。
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const crypto=require('node:crypto');
const {act,collect,world,paired}=require('./run.cjs'),{learn}=require('./policy.cjs');
function draw(seed,item){return crypto.createHash('sha256').update('timing/'+seed+'/'+item).digest().readUInt32BE(0)/2**32;}
function agent(rule,key,random){
  let t=0,used=false;
  const vote=(p,x)=>p.sign*(x-p.mid)>=0?1:2;
  const inside=(p,x)=>x>=p.inner[0]&&x<=p.inner[1];
  const {a,b,c,pair,op}=rule;
  return ({read,attempt})=>{
    const x=read(a.code),y=read(b.code),z=op==='-'?x-y:op==='+'?x+y:x*y;
    const eligible=inside(a,x)&&inside(b,y)&&z>Math.min(...pair.max)&&z<Math.max(...pair.min);
    const pos=t%8,block=Math.floor(t/8);if(pos===0)used=false;
    const third=key.startsWith('directed')?!used&&(eligible||pos===7):key.startsWith('random')?random[block]===pos:
      key==='optional'?!used&&eligible:false;
    const before=vote(pair,z),candidate=third?vote(c,read(c.code)):before;
    const shot=key.endsWith('Safe')&&!eligible?before:candidate;
    if(third)used=true;
    ++t;
    const bad=!attempt(shot);
    return {before,shot,bad,third,eligible,saved:before!==shot&&!bad,harmed:before!==shot&&bad};
  };
}
const rows=[];
for(let seed=1501;seed<=1628;seed++){
  const train=Array.from({length:1000},(_,i)=>collect(seed,i)),rule=learn(train.slice(0,600),train.slice(600));
  const begin=180+Math.floor(draw(seed,'start')*121),end=begin+360+Math.floor(draw(seed,'duration')*201);
  const positions=Array.from({length:120},(_,i)=>Math.floor(draw(seed,'coupon'+i)*8));
  const row={seed,begin,end};
  for(const method of ['none','directed','random','directedSafe','randomSafe','optional']){
    const policy=agent(rule,method,positions);
    const m=row[method]={miss:0,reads:0,third:0,eligibleUsed:0,saved:0,harmed:0};
    for(let t=0;t<960;t++){
      const w=world(seed,t,t>=begin&&t<end?'independent':'shared');
      const o=act(policy,w);m.miss+=+o.bad;m.reads+=o.reads;m.third+=+o.third;
      m.eligibleUsed+=+(o.third&&o.eligible);m.saved+=+o.saved;m.harmed+=+o.harmed;
      if(t%8===7&&method!=='optional')assert.equal(m.third,method==='none'?0:(t+1)/8);
    }
    m.loss=(m.miss+.07*m.reads)/960;
    assert.equal(row.none.miss-m.miss,m.saved-m.harmed);
  }
  assert.equal(row.directed.reads,row.random.reads);
  assert.equal(row.directedSafe.reads,row.randomSafe.reads);
  assert.equal(row.optional.miss,row.directedSafe.miss);
  rows.push(row);
}
const summary={};
for(const name of ['none','directed','random','directedSafe','randomSafe','optional']){
  const m=summary[name]={};
  for(const k of ['miss','reads','third','eligibleUsed','saved','harmed'])m[k]=rows.reduce((s,r)=>s+r[name][k],0);
  m.loss=(m.miss+.07*m.reads)/(960*rows.length);
}
for(const b of ['none','random'])summary['directed-'+b]=paired(rows.map(r=>r.directed.loss-r[b].loss));
for(const b of ['none','randomSafe'])summary['directedSafe-'+b]=paired(rows.map(r=>r.directedSafe.loss-r[b].loss));
summary['optional-none']=paired(rows.map(r=>r.optional.loss-r.none.loss));
fs.writeFileSync(path.join(__dirname,'timing.json'),JSON.stringify({summary,rows})+'\n');
console.log(summary);
