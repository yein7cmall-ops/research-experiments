// 在包根目录运行 node audit/audit.cjs 。只需 Node.js 内置模块和包内原始模型。
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const modelPath = require.resolve('../legacy/legacy.js');
const M = require(modelPath);
const sha256 = createHash('sha256').update(fs.readFileSync(modelPath)).digest('hex');
assert.equal(sha256,'28601e1c42a4ec77b44c6a679d51fdc527d92885df5f80f800f52430ba3a9f1b');

// 从先前归档 stats-final.json 手录的整数，仅在回放完成后用于断言。
// 顺序分别是失败、实际付费读数、主动额外读数。
const previous = {
  start:[[10,9758,0],[10,9758,0],[1,10050,0],[10,9758,0],[10,9818,60]],
  shift:[[3202,19429,0],[2217,19429,0],[1731,20030,0],[2235,19429,0],[2293,20569,1140]],
  return:[[10,9719,0],[10,9719,0],[1,10013,0],[10,9719,0],[10,9719,0]],
  all:[[3222,38906,0],[2237,38906,0],[1733,40093,0],[2255,38906,0],[2313,40106,1200]]
};
const methods=['initial','robust','fixedGate','monitor','live'];
function counter() {
  return Object.fromEntries(methods.map(m=>[m,{actions:0,miss:0,probes:0,extra:0}]));
}
const totals=Object.fromEntries(Object.keys(previous).map(p=>[p,counter()]));
const seeds=[], seen=new Set(), draws=new Set();
let collidedDraws=0;
function note(seed,i) {
  let s=(seed*372701 + i*917573)>>>0;
  assert(!seen.has(s),'训练、验证或在线世界的初始状态重复');
  seen.add(s);
  // 每个世界固定消耗 13 次 Mulberry32 状态更新。
  for(let k=0;k<13;++k){
    s=(s+0x6d2b79f5)>>>0;
    if(draws.has(s)) ++collidedDraws;
    draws.add(s);
  }
}
// 独立实现动作推断，不复用原 decide、monitor 或汇总器。
function act(p,read) {
  const classify=(r,x)=>x<r.threshold?r.left:3-r.left;
  if (p.kind==='direct') return p.shot;
  const x=read(p.first);
  if(p.kind==='single'||Math.abs(x-p.firstRule.threshold)>p.band)
    return classify(p.firstRule,x);
  const y=read(p.second);
  assert(['−','+','×'].includes(p.op));
  return classify(p.secondRule,p.op==='−'?x-y:p.op==='+'?x+y:x*y);
}
// 参考实现只得到两个函数。每辆车在一次正式提交后关闭读数通道。
function meter(w) {
  const ids=[];
  let shot=null, miss=null;
  const api=Object.freeze({
    read(i) {
      assert.equal(shot,null);
      assert(Number.isInteger(i) && i>=0 && i<5 && !ids.includes(i));
      ids.push(i); return w.read(i);
    },
    attempt(a) {
      assert.equal(shot,null); assert(a===1||a===2); shot=a;
      miss=Number(!w.attempt(a)); return !miss;
    }
  });
  return {api,review() {assert.notEqual(shot,null); return {shot,miss,ids};}};
}
for(let seed=49;seed<=72;seed++) {
  for(let i=0;i<1000;i++) note(seed,i);
  const o=M.alternatives(seed,0.07), ref=M.liveComparison(o);
  const rivals=o.candidates.filter(p=>p!==o.initial&&p.kind==='pair'&&
    p.first===o.initial.first&&p.band===o.initial.band).map(p=>({p,score:0}));
  const windows={live:[],monitor:[]};
  const rules={...o,monitor:o.initial,live:o.initial};
  let alert=null, closed=null, index=0;
  const shift=counter();
  for(let t=1;t<=960;t++) {
    const phase=t<=240?'start':t<=720?'shift':'return';
    const regime=phase==='shift'?'independent':'shared';
    note(seed,2999+t);
    const w=M.makeWorld(seed,2999+t,regime);
    for(const m of methods) {
      const box=meter(w), cache=new Map();
      function read(id) {
        if(!cache.has(id)) cache.set(id,box.api.read(id));
        return cache.get(id);
      }
      const shot=act(rules[m],read), base=cache.size;
      let rival=null, other;
      if(m==='live'&&alert!==null&&closed===null&&base===2) {
        rival=rivals[index%rivals.length]; ++index;
        other=act(rival.p,read);
      }
      box.api.attempt(shot);
      const actual=box.review(), miss=actual.miss, probes=actual.ids.length, extra=probes-base;
      assert(extra===0||(m==='live'&&extra===1));
      if(m==='live') {
        // 同轨复制品只作逐步检查，正式统计不重复计入。
        const replica=meter(w), check=ref.step(replica.api);
        assert.deepEqual(replica.review(),actual);
        assert.deepEqual([+check.failure,check.probes,check.extra],[miss,probes,extra]);
      }
      if(m==='monitor'||(m==='live'&&alert===null)) {
        const win=windows[m];
        win.push(miss); if(win.length>24) win.shift();
        if(win.reduce((a,b)=>a+b,0)>=3) {
          if(m==='monitor') rules.monitor=o.robust;
          else if(rivals.length) alert=t;
        }
      } else if(rival) {
        if(other!==shot) rival.score+=miss?1:-1;
        if(index===rivals.length*12) {
          closed=t;
          const top=rivals.reduce((a,b)=>b.score>a.score?b:a);
          if(top.score>=2) rules.live=top.p;
        }
      }
      const buckets=[totals[phase][m],totals.all[m]];
      if(phase==='shift') buckets.push(shift[m]);
      for(const rec of buckets) {
        ++rec.actions; rec.miss+=miss; rec.probes+=probes; rec.extra+=extra;
      }
    }
  }
  const switched=rules.live!==o.initial, check=ref.report();
  assert.deepEqual([alert,closed,switched],[check.alert,check.finished,check.switched]);
  seeds.push({seed,shift,alert,closed,switched});
}
for(const [phase,rows] of Object.entries(totals)) {
  methods.forEach((m,j)=>{
    const r=rows[m];
    assert.equal(r.actions,24*({start:240,shift:480,return:240,all:960})[phase]);
    assert.deepEqual([r.miss,r.probes,r.extra],previous[phase][j]);
    r.error=r.miss/r.actions;
    r.loss=(100*r.miss+7*r.probes)/(100*r.actions);
  });
}
const switches=seeds.filter(s=>s.switched).length;
assert.equal(switches,15);
const report={sha256,source:'legacy/legacy.js',price:0.07,seedRange:[49,72],
  trainingAndValidationIndices:[0,999],streamIndices:[3000,3959],
  uniqueWorldInitialStates:seen.size,collidedWorldDrawStates:collidedDraws,
  actionsAcrossFivePolicies:methods.reduce((n,m)=>n+totals.all[m].actions,0),
  duplicateReferenceActionsExcluded:totals.all.live.actions,
  matchesArchivedIntegerCounts:true,switches,totals,seeds};
fs.writeFileSync(path.join(__dirname,'audit.json'),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({worlds:seen.size,collidedDraws,switches,shift:totals.shift,all:totals.all.live},null,2));
