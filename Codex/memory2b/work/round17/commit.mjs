import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import {createHash} from 'node:crypto';import assert from 'node:assert/strict';
const dir=path.dirname(fileURLToPath(import.meta.url)),f=k=>path.join(dir,k),read=k=>JSON.parse(fs.readFileSync(f(k),'utf8')),hash=k=>createHash('sha256').update(fs.readFileSync(f(k))).digest('hex');
const entries=fs.readdirSync(f('judgments')).filter(x=>x.endsWith('.json')).sort().map(x=>'judgments/'+x);
const judgments=entries.flatMap(read),questions=read('unlabelled.json');
assert.equal(judgments.length,216);assert.equal(Object.keys(questions).length,216);assert.equal(new Set(judgments.map(x=>x.id)).size,216);
for(const r of judgments){assert(questions[r.id]);assert(['T','F','U'].includes(r.verdict));assert(r.note.length>=4)}
assert.equal(read('selection.json').sheets,hash('unlabelled.json'));
const data=Object.fromEntries([...entries,'selection.json','design.json','unlabelled.json','source_index.json'].map(k=>[k,hash(k)]));
if(!fs.existsSync(f('commit.json')))fs.writeFileSync(f('commit.json'),JSON.stringify({created:new Date().toISOString(),data},null,2),{flag:'wx'});
else assert.deepEqual(read('commit.json').data,data);
console.log('Committed',judgments.length,'verdicts',hash('commit.json'));
