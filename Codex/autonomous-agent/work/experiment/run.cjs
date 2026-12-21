'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const hash=fn=>require('node:crypto').createHash('sha256').update(fs.readFileSync(path.join(__dirname,fn))).digest('hex');
const M=require('../legacy/legacy.js'), {policy,learn,known}=require('./policy.cjs');
const price=.07, names=['fixed','two','log','verify','always','wide','known2','known3'];
const cases=['main','stable','brief','flip','gain'], stages=['all','start','shift','return'];
const fields=['n','miss','reads','third','saved','harmed','offered','paused'];
function rng(s){return ()=>{s=(Math.imul(1664525,s)+1013904223)>>>0;return s/4294967296;};}
function collect(seed,i){
  const w=M.makeWorld(seed,i),x=M.impulses.map((_,j)=>w.read(j)),shot=w.randomShot;
  return {x,label:w.attempt(shot)?shot:3-shot};
}
function world(seed,t,kind){
  if(kind==='shared'||kind==='independent')return M.makeWorld(seed,3000+t,kind);
  const w=M.makeWorld(seed,3000+t,'shared');
  const {mass,common}=w.reveal(); // 仅环境生成器可读。
  const g=w.randomShot;
  return {read:i=>w.read(i)+(kind==='flip'?(i===0?-2*common:0):(g-1)*M.impulses[i]/mass),attempt:w.attempt};
}
function act(agent,w){
  const values={},order=[];
  let submitted=false,answer,ok;
  const read=i=>{
    assert(!submitted && Number.isInteger(i)&&i>=0&&i<5);
    assert(!(i in values),'不许重复读取同一动作');order.push(i);
    return values[i]=w.read(i);
  };
  const attempt=s=>{assert(!submitted && (s===1||s===2));submitted=true;answer=s;return ok=w.attempt(s);};
  const out=agent(Object.freeze({read,attempt}));
  assert(submitted && out.shot===answer&&out.bad===!ok&&order.length<=3);
  assert.equal(order.length===3,!!out.third);
  return {...out,reads:order.length,order,values};
}
function fresh(){return Object.fromEntries(names.map(n=>[n,Object.fromEntries(fields.map(k=>[k,0]))]));}
function add(z,o){
  z.n++;z.miss+=+o.bad;z.reads+=o.reads;z.offered+=+!!o.eligible;
  for(const k of ['third','saved','harmed','paused'])z[k]+=+!!o[k];
}
const loss=z=>z.n?(z.miss+price*z.reads)/z.n:null;
const average=a=>a.reduce((s,v)=>s+v,0)/a.length;
function paired(diffs){
  const r=rng(771101);
  const d=Array.from({length:10000},()=>{let z=0;for(let j=0;j<diffs.length;j++)z+=diffs[Math.floor(r()*diffs.length)];return z/diffs.length;}).sort((a,b)=>a-b);
  return {mean:average(diffs),lo:d[249],hi:d[9749],wins:diffs.filter(v=>v<0).length,ties:diffs.filter(v=>v===0).length};
}
function trial(seed,trace){
  const x=Array.from({length:1000},(_,i)=>collect(seed,i));
  const rule=learn(x.slice(0,600),x.slice(600));
  const fixed=M.select(M.train(seed),price).fixedGate;
  const r=rng(Math.imul(seed,810031)+14567);
  const t1=180+Math.floor(r()*121),t2=t1+360+Math.floor(r()*201);
  const result={seed,rule,fixed,cases:{}};
  for(const id of cases){
    const agents={fixed:({read,attempt})=>{const {shot}=M.decide(fixed,read);return {shot,bad:!attempt(shot)};},
      two:policy(rule,'two',price),log:policy(rule,'log',price),verify:policy(rule,'verify',price),
      always:policy(rule,'always',price),wide:policy(rule,'wide',price),known2:known(false),known3:known(true)};
    const end=id==='brief'?t1+8:t2;
    const rows=result.cases[id]={t1,end,...Object.fromEntries(stages.map(s=>[s,fresh()]))};
    for(let t=0;t<960;t++){
      const stage=t<t1?'start':t<end?'shift':'return';
      const kind=stage!=='shift'||id==='stable'?'shared':id==='main'||id==='brief'?'independent':id;
      const w=world(seed,t,kind),answers={};
      for(const name of names){
        const out=answers[name]=act(agents[name],w);
        add(rows.all[name],out);add(rows[stage][name],out);
      }
      assert.equal(answers.log.shot,answers.two.shot);
      assert.equal(answers.log.order.join(),answers.verify.order.join());
      assert.equal(answers.verify.before,answers.two.shot);
      assert.equal(answers.known3.before,answers.known2.shot);
      if(kind==='shared')assert(!answers.known3.third);
      if(trace&&id==='main')trace.push({t:t+1,stage,...answers.verify,base:answers.fixed.shot,baseMiss:answers.fixed.bad});
    }
    for(const k of ['verify','always','wide','known3']){
      const v=rows.all[k],base=rows.all[k==='known3'?'known2':'two'];
      assert.equal(base.miss-v.miss,v.saved-v.harmed);
      assert.equal(v.reads-base.reads,v.third);
    }
  }
  return result;
}
function summary(runs){
  const out={};
  for(const id of cases){
    const o=out[id]={};
    for(const s of stages){
      const z=o[s]=fresh();
      for(const n of names){
        const x=z[n];
        for(const r of runs)for(const f of fields)x[f]+=r.cases[id][s][n][f];
        x.loss=loss(x);x.error=x.miss/x.n;x.meanReads=x.reads/x.n;
        x.seedMean=average(runs.map(r=>loss(r.cases[id][s][n])));
      }
    }
    o.deltas={};
    for(const [a,b] of [['verify','fixed'],['verify','two'],['verify','always'],['always','two'],['always','wide'],['verify','log'],['known3','known2'],['verify','known3'],['two','fixed']]){
      const d=runs.map(x=>loss(x.cases[id].all[a])-loss(x.cases[id].all[b]));
      o.deltas[a+'-'+b]=paired(d);
    }
  }
  return out;
}
function run(development){
  const start=development?105:201,count=development?12:128;
  const stamp={protocol:hash('protocol.md'),policy:hash('policy.cjs'),run:hash('run.cjs'),legacy:hash('../legacy/legacy.js')};
  const trace=[],runs=Array.from({length:count},(_,i)=>trial(start+i,i===0?trace:null));
  const report={start,count,price,stamp,cases,names,summary:summary(runs)};
  const save=(file,obj)=>fs.writeFileSync(path.join(__dirname,(development?'dev-':'')+file+'.json'),JSON.stringify(obj,(_,v)=>v===Infinity?'Infinity':v)+'\n');
  save('summary',report);save('seeds',runs);save('trace',trace);
  for(const id of cases)console.table(Object.fromEntries(names.map(n=>[n,report.summary[id].all[n]])));
  console.table(report.summary.main.deltas);
}
if(require.main===module)run(process.argv.includes('--dev'));
module.exports={act,collect,world,paired,trial,summary};
