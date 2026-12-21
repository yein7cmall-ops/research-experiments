import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const root=path.dirname(fileURLToPath(import.meta.url));
const work=path.dirname(root);
const depth=path.join(work,'depth');
const read=(folder,name)=>JSON.parse(fs.readFileSync(path.join(folder,name),'utf8'));
const hash=(folder,file)=>createHash('sha256').update(fs.readFileSync(path.join(folder,file))).digest('hex');
const save=(file,v)=>fs.writeFileSync(path.join(root,file),JSON.stringify(v,null,2));
const plan=read(root,'plan.json').config;
assert.equal(plan.code,hash(root,'experiment.py'));
assert.equal(plan.runner,hash(depth,'handoff.py'));
assert.equal(plan.source,hash(work,'run_diagnostic.py'));
assert.equal(plan.handoff,hash(depth,'natural_inputs.json'));
assert.equal(plan.requests,hash(work,'probe_input.json'));
assert.equal(plan.old,hash(work,'questions.json'));
const baseline=read(depth,'natural_outputs.json'), tuned=read(root,'handoff_lora.json');
assert.equal(plan.model,baseline.model.hashes['model-00000-of-00001.safetensors']);
assert.equal(tuned.plan,hash(root,'plan.json'));
const keys=read(depth,'natural_key.json');
const chain=read(depth,'natural_questions.json');
const old=read(depth,'natural_stats.json');
const letter='ABCD';
assert.equal(Object.keys(tuned.results).length,1152);
for (const [id,r] of Object.entries(baseline.results)){
 const s=tuned.results[id];
 assert.equal(s.digest,r.digest);assert.equal(s.tokens,r.tokens);
 for(const v of [r,s])assert.equal(letter[v.scores.indexOf(Math.max(...v.scores))],v.pred);
}
function predict(outputs,x){
 const picks={},cost={},route=[x.start];
 for(const k of ['mixed','neutral','clean']){let y=outputs[x.id+'_'+k];picks[k]=y.pred;cost[k]=y.tokens;}
 cost.iterated=0;
 for(let i=1;i<=x.depth;i++){
  const y=outputs[[x.scene,i,route.at(-1)].join('_')];route.push(y.pred);cost.iterated+=y.tokens;
 }
 picks.iterated=route.at(-1);
 return {picks,cost,route};
}
const pairs=chain.map((x,i)=>{
 const paths=keys[i].path;assert.equal(keys[i].id,x.id);
 const base=predict(baseline.results,x),adapter=predict(tuned.results,x);
 for(const [k,a] of Object.entries(base.picks))assert.equal(a===paths.at(-1),old.rows[i].correct[k]);
 return {id:x.id,depth:x.depth,scene:x.scene,correct:paths.at(-1),path:paths,base,adapter};
});
function diff(items,fn){
 let gain=0,loss=0;
 const sums=new Map();
 for(const row of items){
  const [k,a,b]=fn(row);
  gain+=Number(b&&!a);loss+=Number(a&&!b);
  sums.set(k,(sums.get(k)||0)+Number(b)-Number(a));
 }
 let seed=13579;
 function random(){seed=seed*16807%2147483647;return seed/2147483647}
 const values=[...sums.values()],reps=[];
 for(let j=0;j<10000;j++){
  let sum=0;
  for(let i=0;i<values.length;i++)sum+=values[Math.floor(random()*values.length)];
  reps.push(sum*100/items.length);
 }
 reps.sort((a,b)=>a-b);
 return {gain,loss,shift:(gain-loss)*100/items.length,ci:[reps[249],reps[9749]]};
}
const depthStats={};
for(const d of [1,2,4,6,'all']){
 const group=pairs.filter(q=>d==='all'||q.depth===d),summary={};
 for(const k of ['mixed','neutral','clean','iterated','entire']){
  const ok=(x,arm)=>k==='entire'?x[arm].route.join('')===x.path.join(''):x[arm].picks[k]===x.correct;
  summary[k]={n:group.length,base:group.filter(r=>ok(r,'base')).length,lora:group.filter(r=>ok(r,'adapter')).length,
   input:group.reduce((s,r)=>s+r.base.cost[k==='entire'?'iterated':k],0),
   ...diff(group,r=>[r.scene,ok(r,'base'),ok(r,'adapter')])};
 }
 depthStats[d]=summary;
 console.log('handoff',d,Object.values(summary).map(v=>[v.base,v.lora]),summary.iterated.ci);
}
const station=read(work,'machine_data.json');
const cases=station.cases.filter(c=>c.suite!=='follow');
assert.equal(cases.length,288);
const measurements={},runs={};
const normalized=a=>JSON.stringify([a.relation||a.action,a.target??null,a.values?.time??null,a.values?.room??null]);
function score(tag,answers){
 runs[tag]=answers;measurements[tag]={};
 for(const suite of ['old','probe','nli']){
  const v=cases.filter(c=>c.suite===suite);
  const z={n:v.length,exact:0,good:0,bad:0,miss:0,forbidden:0,ask:0,neededAsk:0,correctAsk:0,input:0,output:0,invalid:0,cap:0};
  for(const c of v){
   const record=answers[c.id],a=record.answer;
   const ok=normalized(a)===normalized(c.gold);
   z.exact+=Number(ok);z.invalid+=Number(a.action==='INVALID'||a.relation==='INVALID');
   z.good+=Number(a.action==='WRITE'&&ok);z.bad+=Number(a.action==='WRITE'&&!ok);
   z.miss+=Number(c.gold.action==='WRITE'&&a.action!=='WRITE');
   z.forbidden+=Number(a.action==='WRITE'&&c.gold.action==='DEFER');
   z.ask+=Number(a.action==='ASK');z.neededAsk+=Number(c.gold.action==='ASK');
   z.correctAsk+=Number(a.action==='ASK'&&ok);
   z.input+=record.reader?.tokens||record.tokens||0;z.output+=record.output||0;z.cap+=Number(!!record.capped);
  }
  measurements[tag][suite]=z;
 }
}
for(const tag of ['base','lora']){
 const dataset=read(root,tag+'_predictions.json');
 assert.equal(dataset.weights,tag==='base'?plan.model:plan.adapter);
 for(const [mode,answers] of Object.entries(dataset.arms)){
  assert.equal(Object.keys(answers).length,288);
  for(const c of cases){
   const z=answers[c.id],r=z.reader;
   if(r?.scores){
    const top=r.scores.indexOf(Math.max(...r.scores));
    assert.equal(r.relation,['YES','NO','UNKNOWN'][top]);
    if(c.suite==='nli')assert.equal(z.answer.relation,'TFU'[top]);
    if(tag==='lora')assert.equal(r.hash,runs['base_'+mode][c.id].reader.hash);
   }
   if(tag==='lora'&&mode==='trained_head'&&c.suite!=='nli')assert.deepEqual(z.answer,station.runs[0].answers[c.id].answer);
  }
  score(tag+'_'+mode,answers);
 }
}
function decode(text,nli){
 const s=text.trim();
 if(nli)return {relation:({true:'T',false:'F',unknown:'U'})[s.toLowerCase()]||'INVALID'};
 if(/^(CANCEL|ASK|DEFER)$/i.test(s))return {action:s.toUpperCase(),target:null,values:{}};
 const [action,...fields]=s.split(/\s*\|\s*/);
 const m=/^WRITE\s+([GHJK]\.[XYZ])$/i.exec(action);
 const fail={action:'INVALID',target:null,values:{}};
 if(!m)return fail;
 const values={};
 for(const field of fields){
  const part=/^(time|room)\s*=\s*(.+)$/i.exec(field);
  if(!part||Object.hasOwn(values,part[1].toLowerCase()))return fail;
  values[part[1].toLowerCase()]=part[2].trim();
 }
 return {action:'WRITE',target:m[1].toUpperCase(),values};
}
if(fs.existsSync(path.join(root,'direct_results.json'))){
 const direct=read(root,'direct_results.json');assert.equal(direct.plan,hash(root,'direct_plan.json'));
 assert.equal(direct.meta.hashes['model-00000-of-00001.safetensors'],plan.model);
 const raw={};
 for(const c of cases){
  const v=direct.records[c.id];raw[c.id]={...v,raw:v.answer,answer:decode(v.answer,c.suite==='nli')};
 }
 score('direct',raw);
}
const shifts={};
for(const [from,to] of [['base_native','lora_native'],['base_trained_head','lora_trained_head'],['base_native','lora_trained_head'],['direct','base_native']]){
 if(!runs[from]||!runs[to])continue;
 const x=shifts[from+'__'+to]={};
 for(const suite of ['old','probe','nli']){
  const subset=cases.filter(c=>c.suite===suite);
  x[suite]=diff(subset,c=>[c.group,normalized(runs[from][c.id].answer)===normalized(c.gold),normalized(runs[to][c.id].answer)===normalized(c.gold)]);
 }
}
const arithmetic=read(depth,'extended.json'),arithmeticKeys=read(depth,'math_key.json');
const extended={};
for(const k of ['extra','base']){
 const vals=arithmeticKeys.map(q=>[q,arithmetic[q.id+'_'+k]]);
 extended[k]={correct:vals.filter(([q,r])=>q.answer===r.number).length,n:vals.length,capped:vals.filter(([q,r])=>r.capped).length};
}
const data={measurements,shifts,depthStats,extended};
save('numbers.json',data);save('pair_details.json',pairs);
const itemwise=cases.map(c=>({id:c.id,suite:c.suite,category:c.category,group:c.group,gold:c.gold,
 predictions:Object.fromEntries(Object.entries(runs).map(([name,all])=>[name,all[c.id].answer]))}));
save('itemwise.json',itemwise);
for(const [k,z]of Object.entries(measurements)) console.log(k,...Object.values(z).map(m=>[m.exact,m.invalid,m.cap]));
console.log('extended',extended);
console.log('shift',JSON.stringify(shifts));
if(runs.direct)save('direct_parsed.json',runs.direct);
