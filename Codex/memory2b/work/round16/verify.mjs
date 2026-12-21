import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import {createHash} from 'node:crypto';import assert from 'node:assert/strict';import {execFileSync} from 'node:child_process';
const dir=path.dirname(fileURLToPath(import.meta.url)),read=k=>JSON.parse(fs.readFileSync(path.join(dir,k),'utf8').replace(/^\uFEFF/,'')),hash=k=>createHash('sha256').update(fs.readFileSync(path.join(dir,k))).digest('hex');
const manifest=read('hashes.json');
for(const [k,h] of Object.entries(manifest)){
 assert(!path.isAbsolute(k)&&!k.split(/[\\/]/).includes('..'));assert.equal(hash(k),h,k);
}
let ids=new Set();
for(const prefix of ['','validation/','regression/','blind/']){
 const result=execFileSync(process.execPath,[path.join(dir,prefix+'score.mjs')],{encoding:'utf8'});
 assert(result.includes('PASS'));
 const d=read(prefix+'records.json'),v=read(prefix+'reviewed.json');
 assert.equal(Object.keys(v.decisions).length,d.length);
 for(const [k,stats] of Object.entries(v.summary)){
  const rows=d.filter(x=>k==='all'||(k==='hard')===(x.source==='hard'));
  let start=0,end=0,changed=0,uncancel=0;
  for(const r of rows){
   assert(!ids.has(r.id));ids.add(r.id);const old=r.answers.full.act,a=v.decisions[r.id].action;
   assert.equal(old==='WRITE',a==='WRITE');if(old!==a){assert(old==='CANCEL'&&a==='ASK');changed++}
   start+=+(old===r.correct);end+=+(a===r.correct);uncancel+=+(a==='CANCEL'&&r.correct==='ASK');
  }
  assert.deepEqual([rows.length,start,end,changed,uncancel],[stats.n,stats.start,stats.end,stats.changed,stats.cancelEnd]);
  console.log(prefix||k,rows.length,'答对',start,'→',end,'复核改动',changed,'剩余误取消',uncancel);
 }
}
assert.equal(ids.size,492);
console.log('PASS · 492 条记录、输入指纹、模型评分、模拟动作与复核包文件校验一致。');
