'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict'),{area,softmax}=require('./rank.cjs');
const f=k=>path.resolve(__dirname,k),raw=k=>fs.readFileSync(f(k)),json=k=>JSON.parse(raw(k).toString().replace(/^\uFEFF/,'')),sha=b=>crypto.createHash('sha256').update(b).digest('hex'),save=(k,x)=>{const s=JSON.stringify(x,null,2);if(fs.existsSync(f(k)))assert.equal(s,raw(k).toString(),k);else fs.writeFileSync(f(k),s,{flag:'wx'})};
for(const [k,h] of Object.entries(json('calibration_lock.json')))assert.equal(sha(raw(k)),h);
const gt=json('gold.json'),our=Object.fromEntries(fs.readdirSync(f('judgments')).filter(k=>k.endsWith('.json')).flatMap(k=>json('judgments/'+k)).map(x=>[x.id,x])),mem=json('memory_inputs.json'),scores=json('model_scores.json'),config=json('risk.json');
const acts={T:'WRITE',F:'CANCEL',U:'ASK'},relation={WRITE:'T',CANCEL:'F',ASK:'U'};
const rows=mem.map(r=>{
 const p=area(r,config);return {id:r.id,ref:gt[r.id].original,group:gt[r.id].group,truth:gt[r.id].gold,initial:relation[r.full],base:relation[r.action],local:relation[p.action],proxy:scores.proxyTokens[r.id],tokens:r.tokens,rank:p.risk,unknown:p.probUnknown,gap:softmax(r.scores).gap,assistant:our[r.id].verdict};
});
const selected=Object.entries(scores.runs.trained).map(([id,z])=>({id,group:gt[id].group,truth:gt[id].gold,initial:softmax(scores.runs.base[id].scores).tag,lora:softmax(scores.runs.lora[id].scores).tag,base:softmax(z.scores).tag,gap:softmax(z.scores).gap,proxy:scores.proxyTokens[id],tokens:z.tokens,assistant:our[id].verdict}));
function score(v,selector){
 const r={n:v.length,ok:0,gain:0,loss:0,good:0,bad:0,miss:0,ask:0,over:0,askCorrect:0,wrongCancel:0};
 for(const row of v){
  const a=selector(row),g=row.truth;assert(['T','F','U'].includes(a));
  r.ok+=+(a===g);r.gain+=+(a===g&&row.base!==g);r.loss+=+(a!==g&&row.base===g);r.good+=+(a==='T'&&g==='T');r.bad+=+(a==='T'&&g!=='T');r.miss+=+(a!=='T'&&g==='T');r.ask+=+(a==='U');r.over+=+(a==='U'&&g!=='U');r.askCorrect+=+(a==='U'&&g==='U');r.wrongCancel+=+(a==='F'&&g==='U');
 }
 return r;
}
const out={};
for(const [tag,items] of [['memory',rows],['xnli',selected]]){
 const arms={},simple=tag==='memory'?['initial','base','local','assistant']:['initial','lora','base','assistant'];
 for(const method of simple)arms[method]=score(items,x=>x[method]);
 const curve={};
 for(const method of ['gap','hash',...(tag==='memory'?['rank']:[])]){
  const rank=x=>method==='gap'?x.gap:method==='hash'?parseInt(sha('sample/R17/'+x.id).slice(0,12),16):-x.rank;
  const sorted=items.slice().sort((a,b)=>rank(a)-rank(b)||a.id.localeCompare(b.id));
  curve[method]=[0,.125,.25,.5,1].map(rate=>{
   const some=sorted.slice(0,Math.round(items.length*rate)),take=new Set(some.map(x=>x.id)),ratio=some.reduce((a,b)=>a+b.proxy,0);
   return {rate,num:some.length,tokenProxy:ratio,...score(items,r=>take.has(r.id)?r.assistant:r.base),vetoOnly:score(items,r=>take.has(r.id)&&r.base==='T'&&r.assistant!=='T'?'U':r.base)};
  });
 }
 out[tag]={arms,curve,rows:items};console.log(tag,arms);
 for(const [k,v]of Object.entries(curve))console.log(k,v.map(z=>[z.num,z.ok,z.good,z.bad,z.miss]));
}
save('review_results.json',out);
console.log('local changes',rows.filter(r=>r.base!==r.local).map(r=>[r.ref,r.truth,r.base,r.local,r.unknown.toFixed(2)]));
console.log('assistant replay differences',rows.filter(r=>r.assistant!==r.truth).map(r=>r.ref))
