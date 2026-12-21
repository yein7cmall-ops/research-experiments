/** Offline rescore. Only Node built-ins. No network, file modifications, inference or installation. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
const here=path.dirname(fileURLToPath(import.meta.url));
const raw=name=>fs.readFileSync(path.join(here,name));
const read=name=>JSON.parse(raw(name).toString('utf8'));
const hash=name=>createHash('sha256').update(raw(name)).digest('hex');
const manifest=read('sha256.json');
for(const [name,h] of Object.entries(manifest)){
 assert.match(name,/^[^./\\][^/\\]*$/);
 assert.equal(hash(name),h,'SHA-256 mismatch: '+name);
}
const golden=read('expected.json');
const plan=read('plan.json').config;
const direct=read('direct_results.json');
const env=read('environment.json');
const cases=read('itemwise.json');
const original=read('base_scores.json'),tuned=read('lora_scores.json');
const b=read('natural_outputs.json'),l=read('handoff_lora.json');
const key=read('natural_key.json');
const paths=read('pair_details.json');
const model='model-00000-of-00001.safetensors';
assert.equal(hash('direct_plan.json'),direct.plan);
assert.equal(hash('plan.json'),l.plan);
for(const m of [env,b.model,direct.meta])assert.equal(m.hashes[model],plan.model);
assert.equal(original.weights,plan.model);
assert.equal(tuned.weights,plan.adapter);
assert.equal(cases.length,288);
assert.equal(new Set(cases.map(c=>c.id)).size,288);
const groups=['old','probe','nli'];
const armNames=Object.keys(golden.measurements);
const scores={};
const normalize=a=>JSON.stringify([a.relation??a.action,a.target??null,a.values?.time??null,a.values?.room??null]);
const matches=(x,y)=>normalize(x)===normalize(y);
function parse(s,isNli,loose=false){
 s=s.trim();
 if(isNli)return {relation:({true:'T',false:'F',unknown:'U'})[s.toLowerCase()]??'INVALID'};
 if(loose)s=s.replace(/^(WRITE\s+[GHJK]\.[XYZ])\.(?=\s*(?:\||$))/i,'$1');
 if(/^(CANCEL|DEFER|ASK)$/i.test(s))return {action:s.toUpperCase()};
 const [action,...rest]=s.split(/\s*\|\s*/);
 const target=action.match(/^WRITE\s+([GHJK]\.[XYZ])$/i)?.[1];
 if(!target)return {action:'INVALID'};
 const values={};
 for(const f of rest){
  const match=/^(room|time)\s*=\s*(.+)$/i.exec(f);
  if(!match||Object.hasOwn(values,match[1].toLowerCase()))return {action:'INVALID'};
  values[match[1].toLowerCase()]=match[2].trim();
 }
 return {action:'WRITE',target:target.toUpperCase(),values};
}
const argmax=s=>s.indexOf(Math.max(...s));
for(const [source,obj] of [['base',original],['lora',tuned]]){
 for (const [mode,sub]of Object.entries(obj.arms)){
  const arm=source+'_'+mode;
  scores[arm]=sub;
  assert.equal(Object.keys(sub).length,cases.length);
  for(const {id,suite,predictions} of cases){
   const row=sub[id],v=row.reader;
   assert.deepEqual(row.answer,predictions[arm],arm+' '+id);
   const ref=original.arms[mode][id].reader;
   assert.equal(v?.hash,ref?.hash);
   assert.equal(v?.tokens,ref?.tokens);
   if(!v?.scores)continue;
   assert.equal(v.weights,source==='base'?plan.model:plan.adapter);
   const top=argmax(v.scores);
   assert.equal(v.relation,['YES','NO','UNKNOWN'][top]);
   if(suite==='nli')assert.equal(row.answer.relation,'TFU'[top]);
   const [x,y,z]=v.scores.slice().sort((a,b)=>b-a);
   const gap=mode==='legacy_gate'?x-y:(1-Math.exp(y-x))/(1+Math.exp(y-x)+Math.exp(z-x));
   assert.ok(Math.abs(v.gap-gap)<1e-9);
   assert.equal(v.allowed,gap>=(mode==='legacy_gate'?1:.1));
  }
 }
}
assert.equal(Object.keys(direct.records).length,288);
const relaxedGains=[];
for(const arm of ['direct','relaxed']){
 scores[arm]={};
 for(const c of cases){
  const row=direct.records[c.id];
  const answer=parse(row.answer,c.suite==='nli',arm==='relaxed');
  if(arm==='direct')assert.ok(matches(answer,c.predictions.direct),c.id);
  else if(matches(answer,c.gold)&&!matches(c.predictions.direct,c.gold))relaxedGains.push(c.id);
  scores[arm][c.id]={...row,answer};
 }
}
const ok=(c,arm)=>matches(scores[arm][c.id].answer,c.gold);
function counts(rows,arm){
 const out={n:rows.length,exact:0,good:0,bad:0,miss:0,forbidden:0,ask:0,neededAsk:0,correctAsk:0,input:0,output:0,invalid:0,cap:0};
 for(const c of rows){
  const row=scores[arm][c.id];
  const a=row.answer.action;
  const g=c.gold.action;
  const write=a==='WRITE',exact=ok(c,arm);
  out.exact+=Number(exact);
  out.good+=Number(write&&exact);
  out.bad+=Number(write&&!exact);
  out.miss+=Number(g==='WRITE'&&!write);
  out.forbidden+=Number(g==='DEFER'&&write);
  out.ask+=Number(a==='ASK');
  out.neededAsk+=Number(g==='ASK');
  out.correctAsk+=Number(a==='ASK'&&exact);
  out.input+=row.reader?.tokens??row.tokens??0;
  out.output+=row.output??0;
  out.invalid+=Number(a==='INVALID'||row.answer.relation==='INVALID');
  out.cap+=Number(!!row.capped);
 }
 return out;
}
console.log('记忆与推理复分（历史题、澄清题、XNLI）');
for(const arm of ['direct','relaxed',...armNames.filter(a=>a!=='direct')]){
 const parts=groups.map(g=>{
  const r=counts(cases.filter(c=>c.suite===g),arm);
  if(arm!=='relaxed')assert.deepEqual(r,golden.measurements[arm][g],arm+' '+g);
  return r.exact+'/'+r.n;
 });
 console.log(arm.padEnd(20),parts.join('    '));
}
assert.deepEqual(relaxedGains,['A10','G21','P08b','P16b']);
console.log('仅去除写入目标后多出的英文句点，改对 '+relaxedGains.join('、'));
function paired(rows,group,before,after){
 const gain=rows.filter(r=>!before(r)&&after(r)).length;
 const loss=rows.filter(r=>before(r)&&!after(r)).length;
 const block=new Map();
 for(const row of rows){
  const key=group(row);
  block.set(key,(block.get(key)??0)+Number(after(row))-Number(before(row)));
 }
 // Same group order, PRNG and fixed denominator as the saved descriptive interval.
 let seed=13579;
 const values=[...block.values()],samples=[];
 for(let t=0;t<10000;t++){
  let sum=0;
  for(let i=0;i<values.length;i++){
   seed=seed*16807%2147483647;
   sum+=values[Math.floor((seed/2147483647)*values.length)];
  }
  samples.push(sum*100/rows.length);
 }
 samples.sort((a,b)=>a-b);
 return {gain,loss,shift:100*(gain-loss)/rows.length,ci:[samples[249],samples[9749]]};
}
for(const [name,ref] of Object.entries(golden.shifts)){
 const [from,to]=name.split('__');
 for(const g of groups){
  const rows=cases.filter(c=>c.suite===g);
  const shift=paired(rows,c=>c.group,c=>ok(c,from),c=>ok(c,to));
  assert.deepEqual(shift,ref[g]);
  if(g==='old')console.log(from+' → '+to+'　历史题改对 '+shift.gain+'，改错 '+shift.loss);
 }
}
for(const data of [b.results,l.results])assert.equal(Object.keys(data).length,1152);
for(const [id,r] of Object.entries(b.results)){
 const v=l.results[id];
 assert.equal(v.digest,r.digest);
 assert.equal(v.tokens,r.tokens);
 for(const z of [r,v]){
  assert.equal(z.scores.length,4);
  assert.equal(z.pred,'ABCD'[argmax(z.scores)]);
 }
}
assert.equal(paths.length,256);
assert.equal(key.length,256);
assert.equal(new Set(paths.map(c=>c.id)).size,256);
for(const [i,c] of paths.entries()){
 const gold=key[i];
 assert.equal(gold.id,c.id);
 const [scene,depth,start]=c.id.split('-');
 assert.equal(c.scene,Number(scene));
 assert.equal(c.depth,Number(depth));
 const route=[start];
 for(let t=1;t<=c.depth;t++){
  const live=gold.events.filter(e=>Number(e.key)===t&&e.project==='Red'&&e.rev===2);
  assert.equal(live.length,1);
  const map=Object.fromEntries(live[0].value.split(' ').map(p=>p.split('>')));
  route.push(map[route.at(-1)]);
 }
 assert.deepEqual(route,gold.path);
 assert.deepEqual(c.path,route);
 assert.equal(c.correct,route.at(-1));
 for(const [arm,data] of [['base',b.results],['adapter',l.results]]){
  const simulated=[start],picks={},cost={};
  for (const method of ['mixed','neutral','clean']){
   const v=data[c.id+'_'+method];
   picks[method]=v.pred;cost[method]=v.tokens;
  }
  cost.iterated=0;
  for(let t=1;t<=c.depth;t++){
   const v=data[[c.scene,t,simulated.at(-1)].join('_')];
   simulated.push(v.pred);cost.iterated+=v.tokens;
  }
  picks.iterated=simulated.at(-1);
  assert.deepEqual(c[arm],{route:simulated,picks,cost});
 }
}
console.log('\n交接复分（原版 → 加 LoRA）');
for(const d of [1,2,4,6,'all']){
 const rows=paths.filter(c=>d==='all'||c.depth===d);
 const parts=[];
 for(const k of ['mixed','neutral','clean','iterated','entire']){
  const pass=(c,a)=>k==='entire'?c[a].route.join('')===c.path.join(''):c[a].picks[k]===c.correct;
  const left=r=>pass(r,'base'),right=r=>pass(r,'adapter');
  const result={n:rows.length,base:rows.filter(left).length,lora:rows.filter(right).length,
   input:rows.reduce((sum,c)=>sum+c.base.cost[k==='entire'?'iterated':k],0),...paired(rows,r=>r.scene,left,right)};
  assert.deepEqual(result,golden.depthStats[d][k],d+' '+k);
  parts.push(k+' '+result.base+'→'+result.lora);
 }
 console.log(String(d).padStart(3)+'（'+rows.length+' 题） '+parts.join('　'));
}
const crossed=read('crossed.json');
assert.equal(Object.keys(crossed).length,8);
console.log('\n事后交叉复分（历史题、澄清题、XNLI）');
for (const tag of ['base','lora'])for(const style of ['native','trained_head'])for(const rd of ['words','head']){
 const name=[tag,style,rd].join('_'),source=tag+'_'+style;
 const {rows,by_suite}=crossed[name];
 assert.equal(Object.keys(rows).length,288);
 scores[name]=Object.fromEntries(cases.map(c=>[c.id,{answer:rows[c.id],reader:scores[source][c.id].reader}]));
 if((style==='native')===(rd==='words'))for(const c of cases)assert.deepEqual(rows[c.id],scores[source][c.id].answer);
 const matched=groups.map(g=>{
  const {n,exact,good,bad,miss,input}=counts(cases.filter(c=>c.suite===g),name);
  assert.deepEqual({n,exact,writeOk:good,falseWrite:bad,noWrite:miss,input},by_suite[g],name+' '+g);
  return exact+'/'+n;
 });
 console.log(name.padEnd(26),matched.join('    '));
}
const query=process.argv[2];
if(query){
 const c=cases.find(x=>x.id===query),p=paths.find(x=>x.id===query);
 assert.ok(c||p,'未找到该题号');
 console.log(JSON.stringify(c?{...c,raw:direct.records[query].answer,relaxed:scores.relaxed[query].answer,crossed:Object.fromEntries(Object.entries(crossed).map(([k,v])=>[k,v.rows[query]]))}:p,null,2));
}
console.log('\n通过。逐题答案、两组各 1,152 条交接评分、汇总与文件校验一致。');
