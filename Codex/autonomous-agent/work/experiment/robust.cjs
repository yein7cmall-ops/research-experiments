'use strict';
// 追加确认。保留原主试代码与输出，只改切换日程和全新种子范围。
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const M=require('../legacy/legacy.js'),{policy,learn,known}=require('./policy.cjs');
const {act,collect,world,paired}=require('./run.cjs');
const price=.07, names=['fixed','two','verify','always','known3'];
function draw(seed,key){return crypto.createHash('sha256').update('switch/v2/'+key+'/'+seed).digest().readUInt32BE(0)/2**32;}
const records=[];
for(let seed=901;seed<=1028;seed++){
  const data=Array.from({length:1000},(_,i)=>collect(seed,i));
  const rule=learn(data.slice(0,600),data.slice(600)),fixed=M.select(M.train(seed),price).fixedGate;
  const t1=180+Math.floor(draw(seed,'begin')*121),duration=360+Math.floor(draw(seed,'length')*201);
  const record={seed,t1,duration,trainMiss:data.filter((r,i)=>M.makeWorld(seed,i).randomShot!==r.label).length};
  const agents={fixed:({read,attempt})=>{const {shot}=M.decide(fixed,read);return {shot,bad:!attempt(shot)};},
    two:policy(rule,'two',price),verify:policy(rule,'verify',price),always:policy(rule,'always',price),known3:known(true)};
  for(const k of names)record[k]={miss:0,reads:0,third:0,saved:0,harmed:0};
  for(let t=0;t<960;t++){
    const w=world(seed,t,t>=t1&&t<t1+duration?'independent':'shared');
    for(const k of names){
      const y=act(agents[k],w),z=record[k];
      z.miss+=+y.bad;z.reads+=y.reads;z.third+=+!!y.third;z.saved+=+!!y.saved;z.harmed+=+!!y.harmed;
    }
  }
  for(const k of names)record[k].loss=(record[k].miss+price*record[k].reads)/960;
  assert.equal(record.two.miss-record.verify.miss,record.verify.saved-record.verify.harmed);
  records.push(record);
}
const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
function corr(a,b){
  const ax=mean(a),bx=mean(b);
  return mean(a.map((x,i)=>(x-ax)*(b[i]-bx)))/Math.sqrt(mean(a.map(x=>(x-ax)**2))*mean(b.map(x=>(x-bx)**2)));
}
function check(rows){
  const a=rows.map(r=>r.t1),b=rows.map(r=>r.duration);
  return {lag1:corr(a.slice(1),a.slice(0,-1)),lengthCorr:corr(a,b)};
}
const original=require('./seeds.json').map(r=>({t1:r.cases.main.t1,duration:r.cases.main.end-r.cases.main.t1}));
const summary={old:check(original),new:check(records),loss:{},diff:{},meanTrainMiss:mean(records.map(r=>r.trainMiss))};
for(const n of names){
  summary.loss[n]=mean(records.map(r=>r[n].loss));
  if(n!=='verify')summary.diff['verify-'+n]=paired(records.map(r=>r.verify.loss-r[n].loss));
}
fs.writeFileSync(path.join(__dirname,'robust.json'),JSON.stringify({summary,records})+'\n');
console.log(summary);
