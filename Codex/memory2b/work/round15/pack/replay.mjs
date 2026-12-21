/** This code takes the same synthetic English prompt as the original evaluator. No key at inference time. */
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
const dir=path.dirname(fileURLToPath(import.meta.url));
const raw=k=>fs.readFileSync(path.join(dir,k));
const get=k=>JSON.parse(raw(k));
const hash=k=>createHash('sha256').update(raw(k)).digest('hex');
function solve(question){
  const lines=question.split('\n'),start=lines.shift(),end=lines.pop();
  const h=/^Track the parcel starting with ([A-Za-z]+)\. Use only ([A-Za-z]+ v\d+)\. Ignore other projects and versions\. Each line describes one round of handoffs\. Follow the rounds from top to bottom\.$/.exec(start);
  if(!h||end!=='Who ends up with the parcel that started with '+h[1]+'? Answer with only the name.')return null;
  const trail=[h[1]],history=new Set();
  for(const line of lines){
    const m=/^([A-Za-z]+ v\d+): (.+)$/.exec(line);
    if(!m)return null;
    if(m[1]!==h[2])continue;
    const map=new Map();
    for(const f of m[2].split('; ')){
      const r=/^([A-Za-z]+) gives to ([A-Za-z]+)$/.exec(f);
      if(!r||map.has(r[1]))return null;
      map.set(r[1],r[2]);
    }
    if(map.size!==4||new Set(map.values()).size!==4||!map.has(trail.at(-1)))return null;
    if([...map.keys()].some(p=>history.has(p)))return null;
    for(const name of map.keys())history.add(name);
    trail.push(map.get(trail.at(-1)));
  }
  return trail.length>1?trail:null;
}
const q=get('mixed_prompts.json');
const proposed=q.map(x=>{
 const route=solve(x.question);
 const changed=x.question.replace(/(Red v2: [A-Za-z]+ gives to )([A-Za-z]+)(; [A-Za-z]+ gives to )([A-Za-z]+)/,'$1$2$3$2');
 const paraphrase=x.question.replace(/(Red v2: [A-Za-z]+) gives to /,'$1 hands to ');
 assert.notEqual(changed,x.question);assert.notEqual(paraphrase,x.question);
 return {id:x.id,route,conflict:solve(changed),paraphrase:solve(paraphrase)};
});
const expected=get('pair_details.json'),keys=get('display_names.json');
let trailOK=0,finalOK=0,conflicts=0,rejected=0;
for (let i=0;i<q.length;i++){
  const p=proposed[i],correct=expected[i].path.map((s,j)=>keys[i][j]['ABCD'.indexOf(s)]);
  assert.equal(p.id,expected[i].id+'_mixed');
  trailOK+=Number(p.route?.join(' ')==correct.join(' '));finalOK+=Number(p.route?.at(-1)===correct.at(-1));
  conflicts+=Number(!p.conflict);rejected+=Number(!p.paraphrase);
}
assert.deepEqual([q.length,trailOK,finalOK,conflicts,rejected],[256,256,256,256,256]);
console.log('模板解析，路径全对',trailOK,'终点正确',finalOK,'拒绝重复接收人',conflicts,'仅更换动词也拒绝',rejected);
for(const name of ['natural_outputs.json','handoff_lora.json']){
 const records=get(name).results;let count=0;
 for(const p of expected.filter(v=>v.depth===6)){
   for(let i=0;i<6;i++)count+=Number(records[[p.scene,i+1,p.path[i]].join('_')].pred===p.path[i+1]);
 }
 assert.equal(count,name.startsWith('natural')?324:286);
 console.log('给定正确起点的独立单步',name,count,'/384');
}
for (const [file,plan] of [['noise.json','noise_run.json'],['implicit.json','implicit_run.json']]){
 const obj=get(file),protocol=get(plan);
 assert.equal(obj.plan,hash(plan));
 const N=file.startsWith('noise')?192:136;
 assert.equal(protocol.config.items.length,N);
 for(const [arm,records] of Object.entries(obj.results)){
  assert.equal(Object.keys(records).length,N);
  for(const {id} of protocol.config.items){
   const r=records[id];assert.equal(r.pred,'TFU'[r.scores.indexOf(Math.max(...r.scores))]);
   if(arm==='lora_native') assert.equal(r.hash,obj.results.base_native[id].hash);
   if(file==='implicit.json'&&id.includes('explicit')&&!id.startsWith('17')){
     const old=get('noise.json').results[arm][id.replace('explicit','U')];
     assert.equal(old.hash,r.hash);assert.equal(old.pred,r.pred);
   }
  }
  const stats={};
  for (const k of ['alone','neutral','positive','negative']){
    const arr=Object.entries(records).filter(([id,r])=>id.endsWith(k)&&!id.startsWith('17-'));
    if(N===192) stats[k]=arr.filter(([id,r])=>r.pred===id.split('-')[1]).length;
    else stats[k]=['explicit','generic'].map(t=>arr.filter(([id,r])=>id.includes(t)&&r.pred==='U').length);
  }
  console.log(file,arm,stats);
  if(arm==='full'&&N===136){
   assert.deepEqual(stats,{alone:[16,16],neutral:[16,16],positive:[16,16],negative:[16,14]});
   assert.equal(records['17-generic-negative'].pred,'F');assert.equal(records['17-generic-alone'].pred,'U');
   assert.equal(records['17-generic-negative'].hash,get('lora_scores.json').arms.trained_head.P07a.reader.hash);
  }
 }
}
