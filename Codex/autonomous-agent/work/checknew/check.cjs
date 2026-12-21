// 从包根目录运行 node checknew/check.cjs。仅依赖 Node.js，无需加载待测模型。
'use strict';
const {readFileSync,writeFileSync}=require('node:fs');
const {join}=require('node:path');
const A=require('node:assert/strict');
const get=f=>JSON.parse(readFileSync(join(__dirname,'..',f+'.json'),'utf8'));
const rows=get('experiment/seeds'),stats=get('experiment/summary'),trace=get('experiment/trace');
const transfer=get('transfer/seeds'),other=get('transfer/summary');
const sum=a=>a.reduce((x,y)=>x+y,0);
const close=(a,b)=>A(Math.abs(a-b)<1e-12,`${a} vs ${b}`);
const cents=z=>100*z.miss+7*z.reads;
const keys=['n','miss','reads','third','saved','harmed','offered','paused'];
const phases=['start','shift','return'];
const report={paired:{},car:{},transfer:{}};
// 与归档使用同一批重采样索引。独立地以整数累计费用和误判差，最后一次性归一化。
const indices=new Uint8Array(128*10000);
for(let i=0,u=771101;i<indices.length;i++){
  u=(1664525*u+1013904223)%4294967296;
  indices[i]=Math.trunc(u/33554432);
}
function pairing(key,data,scale,ref){
  const b=new Int32Array(10000);
  for(let j=0;j<indices.length;j++)b[j>>7]+=data[indices[j]];
  b.sort();
  const x={mean:sum(data)/(128*scale),lo:b[249]/(128*scale),hi:b[9749]/(128*scale),
    wins:data.filter(k=>k<0).length,ties:data.filter(k=>!k).length};
  for(const f in x)close(x[f],ref[f]);
  report.paired[key]=x;
}
A.equal(rows.length,128);A.equal(transfer.length,128);A.equal(stats.price,.07);
for(const [i,x] of rows.entries()){
  A.equal(x.seed,201+i);
  for(const c of stats.cases){
    const v=x.cases[c];
    for(const m of stats.names){
      const a=v.all[m];
      A.deepEqual([v.start[m].n,v.shift[m].n,v.return[m].n,a.n],[v.t1,v.end-v.t1,960-v.end,960]);
      for(const f of keys)A.equal(a[f],sum(phases.map(h=>v[h][m][f])));
    }
    for(const h of [...phases,'all']){
      const p=v[h];
      A.equal(p.log.miss,p.two.miss); A.equal(p.log.reads,p.verify.reads);
      for(const m of ['verify','always','wide','known3']){
        const ref=m==='known3'?p.known2:p.two;
        A.equal(p[m].reads-ref.reads,p[m].third);
        A.equal(ref.miss-p[m].miss,p[m].saved-p[m].harmed);
        A(p[m].saved+p[m].harmed<=p[m].third);
      }
    }
  }
}
for(const c of stats.cases){
  for(const h of ['all',...phases]){
    for(const m of stats.names){
      const reference=stats.summary[c][h][m];
      const list=rows.map(x=>x.cases[c][h][m]);
      const z=Object.fromEntries(keys.map(f=>[f,sum(list.map(a=>a[f]))]));
      for(const f of keys)A.equal(reference[f],z[f]);
      close(z.miss/z.n,reference.error);close(z.reads/z.n,reference.meanReads);
      close(cents(z)/(100*z.n),reference.loss);
      close(sum(list.map(v=>cents(v)/v.n))/12800,reference.seedMean);
      if(h==='all'&&['two','verify','fixed','always'].includes(m))
        (report.car[c]??={})[m]={...z,loss:cents(z)/(100*z.n)};
    }
  }
  for(const [k,val] of Object.entries(stats.summary[c].deltas)){
    const [a,b]=k.split('-');
    pairing(c+'/'+k,rows.map(x=>cents(x.cases[c].all[a])-cents(x.cases[c].all[b])),96000,val);
  }
}
const t0=rows[0].cases.main, rr=rows[0].rule;
A.equal(trace.length,960);
const gains=[];let offers=0;
for(const [i,e] of trace.entries()){
  A.equal(e.t,i+1);A.equal(e.stage,i<t0.t1?'start':i<t0.end?'shift':'return');
  A.equal(e.reads,e.order.length);A.equal(e.reads,Object.keys(e.values).length);
  A.equal(new Set(e.order).size,e.reads);A.equal(e.third,e.reads===3);
  A.deepEqual(e.order,[rr.a.code,rr.b.code,rr.c.code].slice(0,e.reads));
  for(const j of e.order)A(Number.isFinite(e.values[j]));
  const label=e.baseMiss?3-e.base:e.base;
  A.equal(e.bad,e.shot!==label);
  A.equal(e.saved,e.shot===label&&e.before!==label);
  A.equal(e.harmed,e.shot!==label&&e.before===label);
  offers+=+e.eligible;
  const paused=e.eligible&&gains.length>=24&&sum(gains)*100<=7*gains.length;
  A.equal(e.paused,paused);A.equal(e.third,e.eligible&&(!paused||offers%8===0));
  if(e.third){gains.push(+e.saved- +e.harmed);if(gains.length>64)gains.shift();}
  else A.equal(e.before,e.shot);
}
for(const h of ['all',...phases]){
  const seq=trace.filter(e=>h==='all'||h===e.stage);
  for(const [f,k] of Object.entries({reads:'reads',miss:'bad',saved:'saved',harmed:'harmed',third:'third',offered:'eligible',paused:'paused'}))
    A.equal(sum(seq.map(x=>+x[k])),t0[h].verify[f]);
  A.equal(sum(seq.map(x=>+x.baseMiss)),t0[h].fixed.miss);
}
report.trace={seed:201,rows:trace.length,exact:true,exampleHarm:trace.find(e=>e.harmed)};
let sources=0;
for(const [i,x] of transfer.entries()){
  A.equal(x.seed,501+i);
  for(const source of x.source)sources+=+(source.history[0][2]===0&&source.history[0][3]===0);
}
A.equal(sources,other.sourceExact);
for(const scenario of ['same','changed']){
  const base=other[scenario];
  const tab=report.transfer[scenario]={};
  for(const [m,rec] of Object.entries(base.scores)){
    const list=transfer.map(x=>x[scenario].models[m]);
    for(const a of list){
      A.equal(a.reads,2048);A.equal(a.error,a.miss/512);
      if(a.shortlist){
        A.equal(new Set(a.shortlist.map(u=>u[0])).size,rec.proposals);
        A.deepEqual(a.shortlist[0],[a.expr,a.sign,a.fit,a.validation]);
      }
    }
    const miss=sum(list.map(v=>v.miss));
    A.equal(miss,rec.miss); A.equal(miss/65536,rec.error);
    A.equal(list.filter(v=>v.miss===0).length,rec.perfect);
    A.equal(list.filter(v=>v.selectedPrior).length,rec.retained);
    tab[m]={miss,error:miss/65536};
    if(m!=='reuse') pairing(scenario+'/reuse-'+m,
      transfer.map(x=>x[scenario].models.reuse.miss-x[scenario].models[m].miss),512,base.paired['reuse-'+m]);
  }
}
report.transfer.negativeExample=transfer.map(x=>({seed:x.seed,reuse:x.changed.models.reuse.miss,
  fromScratch:x.changed.models.scratch.miss,covariance:x.changed.models.covariance.miss})).sort((x,y)=>(y.reuse-y.fromScratch)-(x.reuse-x.fromScratch))[0];
report.checks={intervals:Object.keys(report.paired).length,sourceExact:sources,traceRows:trace.length,aggregateTables:5*4*8};
writeFileSync(join(__dirname,'check.json'),JSON.stringify(report,null,2)+'\n');
console.log(report.checks,report.paired['main/verify-fixed'],report.paired['main/verify-two'],report.paired['changed/reuse-scratch'],report.transfer.negativeExample);
