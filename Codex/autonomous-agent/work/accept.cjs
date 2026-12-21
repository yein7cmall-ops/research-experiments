'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {trial,collect,act,world}=require('./experiment/run.cjs');
const {policy,learn}=require('./experiment/policy.cjs');
const {solve,output,agent}=require('./transfer/growth.cjs');
const old=require('./legacy/legacy.js');
const read=f=>JSON.parse(fs.readFileSync(path.join(__dirname,f+'.json'),'utf8'));
const close=(x,y)=>assert(Math.abs(x-y)<1e-10);
const mean=a=>a.reduce((x,y)=>x+y,0)/a.length;
const trace=read('experiment/trace'),seeds=read('experiment/seeds');
// 变更未读取数据，并在另一条世界轨迹提前切换。相同观测前缀必须得到相同决策。
const seed=201,data=Array.from({length:1000},(_,i)=>collect(seed,i));
const rule=learn(data.slice(0,600),data.slice(600));
const blind=policy(rule,'verify',.07),branch=policy(rule,'verify',.07);
const {t1,end}=seeds[0].cases.main;
let distinct=0;
for(const [i,ref] of trace.entries()){
  const w=world(seed,i,i>=t1&&i<end?'independent':'shared');
  const masked={read:j=>ref.order.includes(j)?w.read(j):99999,attempt:w.attempt};
  const o=act(blind,masked);
  for(const f of ['shot','bad','order','values','reads','third','paused','eligible'])assert.deepEqual(o[f],ref[f]);
  const p=act(branch,world(seed,i,i>=t1-10&&i<end?'independent':'shared'));
  if(i<t1-10)assert.deepEqual(o,p);else distinct+=+(p.shot!==o.shot);
}
assert(distinct>0);
let trainMiss=0;
for(const r of seeds)for(let i=0;i<1000;i++){
  const w=old.makeWorld(r.seed,i);trainMiss+=+!w.attempt(w.randomShot);
}
assert.equal(trainMiss,63921);
const t=read('experiment/timing');
for(const v of t.rows){
  assert.equal(v.directedSafe.reads,v.randomSafe.reads);
  assert.equal(v.directedSafe.miss,v.optional.miss);
  assert.equal(v.directedSafe.third,120);
}
const r=read('experiment/robust');
for(const m of Object.keys(r.summary.loss))close(mean(r.records.map(x=>(x[m].miss+.07*x[m].reads)/960)),r.summary.loss[m]);
// 对全部 65536 个十六位真值掩码进行回代。另查无解、欠定与零式。
const basis=Array.from({length:16},(_,i)=>1<<i);
for(let m=0;m<65536;m++)assert.equal(solve(basis.map(v=>[v,output(v,m)]),65535).mask,m);
assert(solve([[1,1],[1,-1]],3).contradiction);
assert.equal(solve([[1,1]],3).mask,undefined);
for(const file of ['growth','noise1','noise5']){
  const {rows,summary}=read('transfer/'+file);
  for(const c of ['same','flip'])for(const m of Object.keys(rows[0][c].scores)){
    const list=rows.map(a=>a[c].scores[m]);
    const miss=list.reduce((s,a)=>s+a.phases.reduce((v,p)=>v+p.miss,0),0);
    const n=rows.reduce((s,a)=>s+a.lengths.reduce((x,y)=>x+y,0),0);
    close(miss/n,summary[c][m].error);
    for(const v of list)for(const event of v.events)if(event.expr){
      assert.equal(event.expr.split(' × ').length,event.terms);assert(event.turn>=9);
    }
  }
}
const blindData=read('transfer/blind');
for(const c of ['same','one','both'])for(const m of ['reuse','scratch','frozen','covariance']){
  close(mean(blindData.records.map(x=>x[c][m].miss)),blindData.summary[c][m].meanMiss);
}
const patience=read('transfer/patience');
for(const {summary,data} of Object.values(patience))for(const c of ['same','flip']){
  for(const m of ['fast','patient','fullPatient']){
    close(mean(data.map(r=>r[c][m].miss/r.n)),summary[c][m].error);
    assert.equal(data.filter(r=>r[c][m].recover!==null).length,summary[c][m].resolved);
  }
}
const result={trainMiss,meanTrainMiss:trainMiss/128,meanTrainingCost:350+trainMiss/128,maskedSteps:trace.length,
  matchedBeforeScheduleChange:t1-10,distinctAfterChange:distinct,solvedMasks:65536,timingPairs:t.rows.length,
  schedulePairs:r.records.length,growthTables:36,patienceTables:18};
fs.writeFileSync(path.join(__dirname,'accept.json'),JSON.stringify(result,null,2)+'\n');
console.log(result);
