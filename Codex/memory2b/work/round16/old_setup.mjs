import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import {createHash} from 'node:crypto';import assert from 'node:assert/strict';
const dir=path.dirname(fileURLToPath(import.meta.url)),file=k=>path.join(dir,k),get=k=>fs.readFileSync(file(k),'utf8'),read=k=>JSON.parse(get(k)),hash=k=>createHash('sha256').update(get('regression/'+k)).digest('hex');
fs.mkdirSync(file('regression'),{recursive:true});const write=(k,t)=>{const dest=file('regression/'+k);if(!fs.existsSync(dest))fs.writeFileSync(dest,t);else assert.equal(fs.readFileSync(dest,'utf8'),t)};
const prior=read('../round15/lora_predictions.json').arms.trained_head,book=read('../machine_data.json').cases;
const pairs={P05:['春禾队','秋实队'],P06:['the blue shuttle','the red shuttle'],P07:['西馆','东馆'],P08:['Jo','Kim']};
const rows=[];
for(const c of book.filter(c=>c.suite==='probe'&&pairs[c.group])){
 let r=prior[c.id],lang=c.group==='P05'||c.group==='P07'?'zh':'en';
 rows.push({id:c.id,group:c.group,lang,target:pairs[c.group][0],other:pairs[c.group][1],claim:r.rule.h,sentences:r.evidence.split(lang==='zh'?/(?<=。)/:/(?<=\.) /),gold:({WRITE:'T',CANCEL:'F',ASK:'U'})[c.gold.action],kind:'prior',why:c.why,prior:r.answer.action,oldHash:r.reader.hash})
}
write('previous.json',JSON.stringify(rows,null,2));for(const f of ['selector.py','launch.py'])write(f,get(f));
write('run.py',get('validation/run.py').replace("('confirm',72)","('previous',12)").replace('len(arms)==72','len(arms)==12'));
const policy=read('policy.json');policy.authors='Twelve previously seen diagnostic examples, P05 through P08, based on former parsed evidence and explicit two-name directory. Regression only.';
policy.primary='Check whether P07a is fixed and what else changes in the 12 replayed questions. Do not add these to any other totals.';policy.secondary='Raw input hash must agree with historical baseline.';
write('policy.json',JSON.stringify(policy,null,2));
const h=Object.fromEntries(['selector.py','policy.json','run.py'].map(k=>[k,hash(k)]));if(!fs.existsSync(file('regression/freeze.json'))) write('freeze.json',JSON.stringify({...h,created:new Date().toISOString()},null,2));
write('score.mjs',get('validation/score.mjs').replace("[['confirm',72]]","[['previous',12]]").replace(')).size,72',')).size,12').replace('72 条','12 条').replace("rows.filter(c=>c.kind==='direct')","rows.filter(c=>false)").replace("const sets={main:all,all,direct:all.filter(x=>x.kind==='direct'),cross:all.filter(x=>x.kind!=='direct'),zh:all.filter(x=>x.lang==='zh'),en:all.filter(x=>x.lang==='en')};","const sets={all};").replace("['all','direct','cross']","['all']").replace("for(const k of ['proxy','reference','alias','update'])sets[k]=all.filter(r=>r.kind===k);","for (const c of all){assert.equal(pred.results[arms[c.id].full.key].hash,c.oldHash);console.log(c.id,c.correct,c.prior,c.answers.full.act,c.answers.fast.act)}"));
