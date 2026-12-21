import fs from 'node:fs';import {fileURLToPath} from 'node:url';import path from 'node:path';import assert from 'node:assert/strict';import {createHash} from 'node:crypto';
const directory=path.dirname(fileURLToPath(import.meta.url)),file=k=>path.join(directory,k),read=k=>JSON.parse(fs.readFileSync(file(k),'utf8').replace(/^\uFEFF/,'')),hash=k=>createHash('sha256').update(fs.readFileSync(file(k))).digest('hex');
const lock=read('lock.json').config,freeze=read('freeze.json'),pred=read('inference.json'),arms=read('arms.json'),requests=new Map(read('requests.json')),prompts=read('prompts.json'),pol=read('policy.json');
assert.equal(lock.freeze,hash('freeze.json'));for (const k of ['selector.py','run.py','policy.json']) assert.equal(freeze[k],hash(k));
assert.equal(pred.lock,hash('lock.json'));assert.equal(pred.model.hashes['model-00000-of-00001.safetensors'],lock.weights[0]);
const cases=[];for(const [k,num] of [['zh',108],['en',108],['hard',72]]){assert.equal(hash(k+'.json'),lock.sources[k]);const block=read(k+'.json');assert.equal(block.length,num);for(const row of block)cases.push({...row,source:k})}
assert.equal(new Set(cases.map(c=>c.id)).size,288);
const variants=Object.keys(pol.systems),all=[],single=(p,flip=false)=>p==='U'?'ASK':(p==='T')!==flip?'WRITE':'CANCEL';
let evaluated=0;
for(const c of cases){
 const q=requests.get(c.id); assert.deepEqual(q,Object.fromEntries(['target','other','claim','sentences','lang'].map(k=>[k,c[k]])));
 assert.ok(['T','F','U'].includes(c.gold));
 assert.equal(arms[c.id].full.e,c.sentences.map(x=>x.trim()).join(c.lang==='zh'?'':' '));
 const entry={...c,correct:single(c.gold),answers:{}};
 for(const k of variants){
   const a=arms[c.id][k];assert(a.e);
   if(a.indices)assert.equal(a.e,a.indices.map(i=>c.sentences[i].trim()).join(c.lang==='zh'?'':' '));
   let choice=a.fixed,gap=1,tokens=0;
   if(choice){assert.equal(k,'fast');assert(['T','F','U'].includes(choice))}else{
     assert.equal(prompts[a.key].length,1);const text=prompts[a.key][0].content;
     assert(text.includes(q.claim)&&text.includes(a.e));
     const r=pred.results[a.key]; assert(r);evaluated++;tokens=r.tokens;assert(tokens>0);
     assert.equal(r.scores.length,3);const max=Math.max(...r.scores),exp=r.scores.map(x=>Math.exp(x-max)),sum=exp.reduce((s,t)=>s+t,0),p=exp.map(x=>x/sum).sort((a,b)=>b-a);
     choice='TFU'[r.scores.indexOf(max)];gap=p[0]-p[1];
   }
   const post=z=>z==='WRITE'&&gap<0.10?'ASK':z;
   entry.answers[k]={choice,act:post(single(choice)),rev:post(single(choice,true)),tokens,gap,reason:a.reason,used:a.e,fixed:!!a.fixed,cut:a.e!==arms[c.id].full.e};
 }
 all.push(entry);
}
function score(rows,k,invert=false){
 let m={n:rows.length,ok:0,good:0,bad:0,miss:0,need:0,asked:0,uncancel:0,unwrite:0,cancel:0,tokens:0,cut:0,fixed:0,calls:0,sem:0};
 for (let x of rows){
  let a=x.answers[k],z=invert?a.rev:a.act,y=single(x.gold,invert);
  m.ok+=+(z===y);m.sem+=+(a.choice===x.gold);m.good+=+(y==='WRITE'&&z==='WRITE');m.bad+=+(y!=='WRITE'&&z==='WRITE');m.miss+=+(y==='WRITE'&&z!=='WRITE');m.need+=+(y==='ASK');m.asked+=+(y==='ASK'&&z==='ASK');m.uncancel+=+(y==='ASK'&&z==='CANCEL');m.unwrite+=+(y==='ASK'&&z==='WRITE');m.cancel+=+(y==='CANCEL'&&z==='CANCEL');m.tokens+=a.tokens;m.cut+=+a.cut;m.fixed+=+a.fixed;m.calls+=+!a.fixed;
 }
 assert.equal(m.need,m.asked+m.uncancel+m.unwrite);assert.equal(m.ok,m.good+m.asked+m.cancel);return m;
}
const groupBy=(rows,fn)=>{let groups=new Map();for(const r of rows){const key=fn(r);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(r)}return [...groups.values()]};
function delta(rows,a,b){
 let gain=0,loss=0;let g=groupBy(rows,r=>r.group).map(v=>{let d=0;for(const r of v){let x=Number(r.answers[b].act===r.correct)-Number(r.answers[a].act===r.correct);d+=x;gain+=Number(x===1);loss+=Number(x===-1)}return [d,v.length]});
 let seed=1616,values=[];const rand=()=>{seed=(seed*16807)%2147483647;return seed/2147483647};
 for(let i=0;i<10000;i++){let sum=0,n=0;for(let j=0;j<g.length;j++){let [change,c]=g[Math.floor(rand()*g.length)];sum+=change;n+=c}values.push(100*sum/n)}
 values.sort((a,b)=>a-b);return {gain,loss,pp:100*(gain-loss)/rows.length,ci:[values[249],values[9749]]};
}
function paired(rows,k){
 const v=groupBy(rows.filter(c=>c.kind==='direct'),r=>[r.group,r.gold].join('/'));
 const pairs=v.filter(y=>y.length===2);assert.equal(pairs.length,v.length);
 return {pairs:pairs.length,changed:pairs.filter(([a,b])=>a.answers[k].act!==b.answers[k].act).length,both:pairs.filter(([a,b])=>a.answers[k].act===a.correct&&b.answers[k].act===b.correct).length};
}
const sets={main:all.filter(x=>x.source!=='hard'),hard:all.filter(x=>x.source==='hard'),zh:all.filter(x=>x.source==='zh'),en:all.filter(x=>x.source==='en'),all,direct:all.filter(x=>x.kind==='direct'),cross:all.filter(x=>x.kind!=='direct')};
for(const k of ['proxy','reference','alias','update'])sets[k]=all.filter(r=>r.kind===k);
const stats={};
for(const [n,v] of Object.entries(sets)){
 const scores=Object.fromEntries(variants.map(k=>[k,score(v,k)]));
 const against=Object.fromEntries(['guard','fast','legacy','literal'].map(k=>[k,delta(v,'full',k)]));
 const flip=Object.fromEntries(variants.map(k=>[k,score(v,k,true)]));
 const pair=Object.fromEntries(variants.map(k=>[k,paired(v,k)]));
 stats[n]={scores,against,flip,pair,vsLegacy:delta(v,'legacy','guard'),fastVsLegacy:delta(v,'legacy','fast')};
}
console.log('unique model requests',Object.keys(pred.results).length,'logical model calls',evaluated);
for(const n of ['main','hard','all','direct','cross']){
 const {scores,against,pair,vsLegacy}=stats[n];
 console.log(n,'n',scores.full.n,'guard vs full',against.guard,'guard vs legacy',vsLegacy);
 for(const k of variants){const x=scores[k];console.log(k,x.ok,x.good,x.bad,x.miss,x.asked,x.uncancel,x.unwrite,x.tokens,x.calls,x.cut,'pairs',pair[k].changed,pair[k].both)}
}
if(process.argv.includes('--make')){
 fs.writeFileSync(file('summary.json'),JSON.stringify(stats,null,2));fs.writeFileSync(file('records.json'),JSON.stringify(all));
}else{
 assert.deepEqual(stats,read('summary.json'));assert.deepEqual(all,read('records.json'));console.log('PASS · 288 条逐项输出与汇总均一致');
}
