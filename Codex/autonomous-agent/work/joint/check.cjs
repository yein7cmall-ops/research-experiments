'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {generate,execute,configs}=require('./run.cjs');
const {create,sparse}=require('./learner.cjs');
const {encode}=require('../transfer/growth.cjs');
const read=name=>JSON.parse(fs.readFileSync(path.join(__dirname,name+'.json'),'utf8'));
const sum=a=>a.reduce((s,v)=>s+v,0),mean=a=>sum(a)/a.length;
const close=(a,b)=>assert(Math.abs(a-b)<1e-10,[a,b].join(' / '));
const loss=(m,r,n)=>(100*m+7*r)/(100*n);
const checks={};
// 每一位都与两个实数运算直接对照，同时用潜在 u、v 核对抖动及正比例变换。
let count=0;
for(const factor of [.25,.5,1,2,4])for(const u of [-1,1])for(const v of [-1,1])
for(const e of [-.2,-.1,0,.1,.2])for(const h of [-.2,-.1,0,.1,.2]){
  const a=factor*(u+v+e),b=factor*(u-v+h);
  const x=Array.from({length:16},(_,i)=>i%2?b:a),bits=encode(x);
  for(let j=0;j<16;j+=2){
    const packed=(bits>>j)&3,direct=((a<0)===(a+b<0))&&((a<0)===(a-b<0));
    assert.equal(packed===(a<0?3:0),direct);
    assert.equal(Math.sign(a+b),u);assert.equal(Math.sign(a-b),v);
    assert.equal(direct,u===v);
    for(const c of [0,1])assert.equal(sparse(i=>x[i],1<<(j+c),'short'),c?v:u);
    count++;
  }
}
checks.signCases=count;
const main=read('data'),report=read('summary'),trace=read('trace');
let stats=0,charges=0;
for(const [caseId,rows] of Object.entries(main)){
  assert.equal(rows.length,128);
  for(const k of Object.keys(report[caseId].scores)){
    const scores=rows.map(x=>x.methods[k]);
    for(const [i,z] of scores.entries()){
      assert.equal(z.n,rows[i].num);assert.equal(z.learnReads,z.learnSteps*16);
      assert.equal(z.reads,z.learnReads+z.checkedReads+z.activeReads);
      close(z.loss,loss(z.miss,z.reads,z.n));charges++;
    }
    const totals=report[caseId].scores[k];
    close(totals.loss,mean(scores.map(x=>loss(x.miss,x.reads,x.n))));
    close(totals.error,mean(scores.map(x=>x.miss/x.n)));close(totals.avgReads,mean(scores.map(x=>x.reads/x.n)));
    assert.equal(totals.allStages,scores.filter(z=>!z.delays.includes(null)).length);stats++;
  }
}
checks.jointTables=stats;checks.seedAccounts=charges;
// 不调用正式运行器的计费函数。每步用代理强制只读获准位置，记录提交时点。
let transitions=0;
for(const k of ['joint','pair','full','learned','forget','exact','instant']){
  const model=create(configs[k]),source=generate(3001,'main'),ref=main.main[0].methods[k];
  let reads=0,miss=0;
  for(const [i,w] of source.rows.entries()){
    let mask=0,guess=null;
    const allowed={read(j){
      assert(guess===null&&j>=0&&j<16&&Number.isInteger(j)&&!(mask&(1<<j)));
      if(k==='joint')assert(trace[i].used&(1<<j));
      mask|=1<<j;reads++;return w.x[j];
    },attempt(y){assert(guess===null&&[-1,1].includes(y));guess=y;return w.flip?y!==w.y:y===w.y;}};
    const r=model.step(allowed);assert.equal(r.action,guess);miss+=+(guess!==w.y);
    if(k==='joint'){assert.equal(mask,trace[i].used);assert.equal(guess,trace[i].action);assert.equal(r.active,trace[i].active);}
    transitions++;
  }
  assert.equal(reads,ref.reads);assert.equal(miss,ref.miss);
}
checks.independentSteps=transitions;
const h=read('horizon');
for(const row of h.rows){
  assert.equal(new Set(row.library).size,32);
  assert.deepEqual(row.cases.return384,row.cases.fresh384);
  for(const c of Object.values(row.cases))for(const z of Object.values(c)){
    close(z.loss,loss(z.miss,z.reads,h.N));assert.equal(z.after,h.N-384);
    close(z.late,loss(z.afterMiss,z.afterReads,z.after));
  }
}
for(const [k,s] of Object.entries(h.summary))for(const [m,v] of Object.entries(s.scores)){
  close(v.loss,mean(h.rows.map(r=>r.cases[k][m].loss)));
}
checks.equalLengthConditions=Object.keys(h.summary).length;
const scale=read('scale');
for(const group of Object.values(scale))for(const [m,v] of Object.entries(group.scores)){
  close(v.loss,mean(group.data.map(r=>loss(r[m].miss,r[m].reads,r.num))));
}
checks.scaleConditions=Object.keys(scale).length;
const b=read('budget');
for(const [k,v] of Object.entries(b.summary)){
  for(const [m,t] of Object.entries(v.scores)){
    close(t.loss,mean(b.rows.map(r=>loss(sum(r[k][m].miss),sum(r[k][m].reads),b.N))));
    assert.equal(t.stopped,b.rows.filter(r=>r[k][m].stops.length>0).length);
  }
  for(const r of b.rows){
    const z=r[k];
    if(z.once.stops.length===0)close(z.always.loss,z.once.loss);
    else assert.equal(z.once.pauses,b.N-z.once.stops[0]);
    assert.equal(z.retry.pauses,sum(z.retry.stops.map(t=>Math.min(384,b.N-t))));
    if(!z.retry.stops.length)assert.equal(z.retry.loss,z.always.loss);
  }
}
checks.budgetConditions=Object.keys(b.summary).length;
// 独立重算主试验配对区间，先用整数分计算每个种子的净差。
const values=main.main.map(r=>(100*(r.methods.joint.miss-r.methods.zero.miss)+7*r.methods.joint.reads)/(100*r.num));
let state=771101;
const boot=Array.from({length:10000},()=>{
  let s=0;for(let i=0;i<128;i++){state=(1664525*state+1013904223)%4294967296;s+=values[Math.trunc(state/33554432)];}
  return s/128;
}).sort((a,b)=>a-b);
const diff=report.main.comparisons['joint-zero'];close(diff.lo,boot[249]);close(diff.hi,boot[9749]);close(diff.mean,mean(values));
checks.delta={mean:mean(values),lo:boot[249],hi:boot[9749]};
fs.writeFileSync(path.join(__dirname,'check.json'),JSON.stringify(checks,null,2)+'\n');
console.log(checks);
