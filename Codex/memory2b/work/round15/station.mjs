import fs from 'node:fs';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import vm from 'node:vm';

const folder=path.dirname(fileURLToPath(import.meta.url)),work=path.dirname(folder);
const file=(...parts)=>path.join(folder,...parts);
const read=p=>fs.readFileSync(p,'utf8');
const json=p=>JSON.parse(read(p));
const station=path.join(work,'../outputs/记忆诊断台.html');
const backup=file('station-before.html');
const data=json(path.join(work,'machine_data.json'));
const page=read(station);
const original=JSON.parse(page.split('application/json">')[1].split('</script>')[0]);
assert.deepEqual(original.cases,data.cases);
if(!fs.existsSync(backup)){
 assert.deepEqual(original,data);
 fs.copyFileSync(station,backup,fs.constants.COPYFILE_EXCL);
}else{
 assert.deepEqual(JSON.parse(read(backup).split('application/json">')[1].split('</script>')[0]),data);
 assert.ok(original.meta.r15||JSON.stringify(original)===JSON.stringify(data));
}
const plan=json(file('plan.json')).config;
const base=json(file('base_predictions.json')),lora=json(file('lora_predictions.json'));
const direct=json(file('direct_parsed.json'));
const expected=json(file('numbers.json')).measurements;
const all=data.cases.filter(c=>c.suite!=='follow');
const key=x=>JSON.stringify([x.action||x.relation,x.target??null,x.values?.time??null,x.values?.room??null]);
assert.equal(all.length,288);
assert.equal(base.weights,plan.model);
assert.equal(lora.weights,plan.adapter);
assert.equal(data.meta.weight,plan.adapter);
assert.equal(data.meta.oldHash,plan.old);
const routed=data.runs.find(x=>x.id==='routed');
for(const c of all){
 const x=c.id;
 const native=base.arms.native[x],tuned=lora.arms.native[x],full=lora.arms.trained_head[x];
 assert.equal(native.reader?.hash,tuned.reader?.hash);
 if (c.suite==='nli') routed.answers[x]=full;
 else assert.deepEqual(routed.answers[x].answer,full.answer);
}
for(const [run,predictions] of Object.entries({
 direct,base_native:base.arms.native,lora_native:lora.arms.native,lora_trained_head:routed.answers
})){
 for(const suite of ['old','probe','nli']){
  const group=all.filter(x=>x.suite===suite),n=expected[run][suite];
  const answers=group.map(x=>predictions[x.id].answer);
  assert.equal(answers.length,n.n);
  assert.equal(answers.filter((a,i)=>key(a)===key(group[i].gold)).length,n.exact);
  assert.equal(answers.filter(a=>a.action==='INVALID').length,n.invalid);
  if(run==='direct'&&suite!=='nli'){
   const changed=group.filter(x=>{
    const row=predictions[x.id];
    if(row.answer.action!=='INVALID')return false;
    const match=/^WRITE ([GHJK]\.[XYZ])\.(.*)$/.exec(row.raw);
    assert.ok(match);
    return x.gold.action==='WRITE'&&x.gold.target===match[1]&&!match[2]&&!Object.keys(x.gold.values).length;
   }).map(x=>x.id);
   assert.deepEqual(changed,suite==='old'?['A10','G21']:['P08b','P16b']);
  }
 }
}
data.meta.r15={model:plan.model};
routed.name='2B · 完整微调方案（分流解析）';
routed.notes='LoRA、短提示词和训练过的分类头。记忆题采用分流解析。';
data.runs.find(x=>x.id==='guard').notes='与完整微调方案共用权重和分类头，采用基础解析。';
data.runs.splice(1,0,
 {id:'r15base',name:'2B · 原版加程序',notes:'原版权重，使用原生词表判断。记忆题采用分流解析。',answers:base.arms.native},
 {id:'r15lora',name:'2B · 只加 LoRA',notes:'在原版加程序的基础上开启 LoRA，保持提示词和原生词表判断不变。',answers:lora.arms.native},
 {id:'r15raw',name:'2B · 原版直接作答',notes:'未加程序，关闭思考，最多生成 48 个 Token，严格判分。',answers:direct}
);
assert.equal(new Set(data.runs.map(r=>r.id)).size,data.runs.length);
const code=['ui.js','review.js','manage.js','shell.js'].map(f=>read(path.join(work,f))).join('\n');
new vm.Script(code);
assert.ok(!/<\/script/i.test(code));
const html=read(path.join(work,'station.html')).replace('__DATA__',()=>JSON.stringify(data).replaceAll('<','\\u003c')).replace('__SCRIPT__',()=>code);
assert.deepEqual(JSON.parse(html.split('application/json">')[1].split('</script>')[0]),data);
fs.writeFileSync(station,html);
console.log('Updated in place, original backed up, all four groups checked',data.runs.length,data.cases.length,fs.statSync(station).size);
