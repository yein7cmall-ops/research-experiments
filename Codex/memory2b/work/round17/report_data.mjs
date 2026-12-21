import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import assert from 'node:assert/strict';
const dir=path.dirname(fileURLToPath(import.meta.url)),read=k=>JSON.parse(fs.readFileSync(path.join(dir,k),'utf8')),out=(k,x)=>fs.writeFileSync(path.join(dir,k),JSON.stringify(x,null,2));
const d=read('audited.json'),safe=read('old_safe.json'),prev=read('compat_verified.json'),dialogue=read('compat_results.json').records;
for(const [i,x] of d.dialogue.entries()){
 assert.equal(safe[i].id,prev[i].id);assert.equal(dialogue[i].id,prev[i].id);x.historical=safe[i].action.action;x.histTokens=safe[i].input;x.instructions=prev[i].messages;
 for(const k of ['current','baseline']){
   const a=prev[i][k];if(a.action==='WRITE'&&x.gold==='WRITE')assert.deepEqual(a,prev[i].expected)
 }
}
function count(v,a,tok){
 const n=(f)=>v.filter(f).length;return {n:v.length,ok:n(x=>x[a]===x.gold),good:n(x=>x[a]===x.gold&&x.gold==='WRITE'),bad:n(x=>x[a]==='WRITE'&&x.gold!=='WRITE'),miss:n(x=>x[a]!=='WRITE'&&x.gold==='WRITE'),ask:n(x=>x[a]==='ASK'),correctAsk:n(x=>x[a]==='ASK'&&x.gold==='ASK'),over:n(x=>x[a]==='ASK'&&x.gold!=='ASK'),needed:n(x=>x.gold==='ASK'),tokens:v.reduce((s,r)=>s+r[tok],0)};
}
function compare(v,a='old',b='after'){
 const tests=v.map(r=>({old:r[a],now:r[b],gold:r.gold,group:r.group})),groups=Object.values(Object.groupBy(tests,k=>k.group));
 const isBad=(action,truth)=>Number(action==='WRITE'&&truth!=='WRITE');
 const less=tests.filter(r=>isBad(r.old,r.gold)>isBad(r.now,r.gold)).length,more=tests.filter(r=>isBad(r.old,r.gold)<isBad(r.now,r.gold)).length;
 const won=tests.filter(r=>r.old!==r.gold&&r.now===r.gold).length,lost=tests.filter(r=>r.old===r.gold&&r.now!==r.gold).length;
 const gain=groups.map(rows=>({n:rows.length,err:rows.reduce((s,r)=>s+isBad(r.old,r.gold)-isBad(r.now,r.gold),0),acc:rows.reduce((s,r)=>s+Number(r.now===r.gold)-Number(r.old===r.gold),0)}));
 let seed=1761215;function random(){seed=(seed*16807)%2147483647;return seed/2147483647}const err=[],acc=[];
 for(let i=0;i<10000;i++){let t=0,p=0,q=0;for(let j=0;j<gain.length;j++){const k=gain[Math.floor(random()*gain.length)];t+=k.n;p+=k.err;q+=k.acc}err.push(100*p/t);acc.push(100*q/t)}
 function ci(d){d.sort((a,b)=>a-b);return [d[249],d[9749]].map(x=>Number(x.toFixed(2)))}
 return {n:v.length,groups:gain.length,fewerGroups:gain.filter(x=>x.err>0).length,moreGroups:gain.filter(x=>x.err<0).length,less,more,won,lost,errCI:ci(err),accCI:ci(acc)};
}
const stats={};const rows={};
for(const [k,items] of Object.entries(d)){
 const z=stats[k]={before:count(items,'old','old_tokens'),after:count(items,'after','new_tokens'),compare:compare(items),calls:items.reduce((s,x)=>s+x.n,0)};
 if(k==='structured'){z.full=count(items,'full','full_tokens');z.previousVersion=count(items,'old_policy','old_policy_tokens')}
 if(k==='dialogue'){z.safe=count(items,'historical','histTokens');z.vsSafe=compare(items,'historical','after')}
 console.log(k,z.before.ok,z.after.ok,z.compare.fewerGroups,z.compare.moreGroups,z.compare.errCI,z.compare.accCI);
 rows[k]=items.map(x=>({id:x.id,group:x.group,kind:x.kind,q:x.q,gold:x.gold,old:x.old,after:x.after,b:x.old_tokens,t:x.new_tokens,n:x.n,r:x.reason,trigger:x.trigger||'T',messages:x.messages,expected:x.desired,previous:x.historical,all:x.full})).sort((a,b)=>a.id.localeCompare(b.id))
}
const version=getVersion();function getVersion(){const a=read('package_receipt.json');return {wheel:a.wheel,zip:a.zip,tests:a.wheel_tests}}
out('final_stats.json',stats);out('view_records.json',rows);
console.log('safe',stats.dialogue.safe,stats.dialogue.vsSafe);console.log('release',stats.release);console.log('structured',stats.structured)
