import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import assert from 'node:assert/strict';
const dir=path.dirname(fileURLToPath(import.meta.url)),load=name=>fs.readFileSync(path.resolve(dir,name),'utf8'),read=name=>JSON.parse(load(name));
const m=read('numbers.json').measurements,cross=Object.fromEntries(Object.entries(read('crossed.json')).map(([k,v])=>[k,v.by_suite]));
const inputs=Object.fromEntries(read('implicit_run.json').config.items.map(x=>[x.id,x.pair])),guess=Object.fromEntries(Object.entries(read('implicit.json').results).map(([k,v])=>[k,Object.fromEntries(Object.entries(v).map(([i,w])=>[i,w.pred]))]));
const texts=read('pack/mixed_prompts.json'),names=read('pack/display_names.json');
const chains=read('pair_details.json').map((x,i)=>{
 const show=r=>r.map((s,j)=>names[i][j]['ABCD'.indexOf(s)]);
 assert.equal(x.id+'_mixed',texts[i].id);return {id:x.id,path:show(x.path),base:show(x.base.route),lora:show(x.adapter.route),question:texts[i].question};
});
const data=JSON.stringify({m,cross,inputs,guess,chains}).replaceAll('<','\\u003c');
const html=load('lesson.html').replace('__DATA__',()=>data).replace('__SCRIPT__',()=>load('lesson.js'));
fs.writeFileSync(path.join(dir,'../../outputs/面壁2B原版与微调对照.html'),html);console.log(html.length);
