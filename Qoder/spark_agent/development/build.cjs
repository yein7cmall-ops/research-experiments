'use strict';
const A=require('./archive.cjs'),V=require('./vault'),fs=require('node:fs'),assert=require('node:assert/strict');
const read=n=>A.read(n).toString('utf8');
// This page is the frozen first-generation desk. Never mix its snapshots with later motor logic.
const captured=new Map();
function verified(n){
 const d=A.json(n+'_plan.json'),r=A.json(n+'_results.json');assert.equal(r.plan,A.digest(n+'_plan.json'));
 for(const [file,sha] of Object.entries(d.pins)){
  const use=A.digest(file)===sha?file:'revisions/'+sha+'-'+file;
  if(use!==file)assert(['resident.js','credit.js','student.js'].includes(file)&&/^[0-9a-f]{64}$/.test(sha));
  assert.equal(A.digest(use),sha,file);
  if(captured.has(file))assert.equal(captured.get(file),use,'mixed historical versions');
  captured.set(file,use);
 }
 return r;
}
const {groups,gates,firstExamples}=verified('feedback');
const probe=verified('retest'),teacher=verified('consult'),rec=verified('recursive_test');
assert.equal(teacher.modelHash,A.digest('teacher_output.json'));
const snap=V.open(A.file('state_subject'),A.json('state_subject/identity.json').identity).read(32768);
const data={integrated:verified('integrated').summary,credit:verified('credit_test').summary,feedback:{groups,gates,firstExamples},snapshot:snap,probe:{summary:probe.summary,examples:probe.examples},advice:teacher.summary,explain:verified('explain').summary,transfer:verified('transfer_test').summary,recursive:{curve:rec.curve,by:rec.by,recursive:rec.recursive},timing:verified('timing').summary,cross:verified('age_cross').summary,binding:verified('binding').summary,localBias:verified('dispositions_test').summary,information:verified('retention_test').summary,previousInfo:verified('value_test').summary};
const engine=['../neuro/circuit.js','english.js','student.js','school.js','scientist.js','inquiry_world.js','check_inquiry.js','plastic.js','transfer.js','resident.js'].map(file=>read(captured.get(file)||file)).join('\n');
const page=read('desk.tpl').replace('@@ENGINE@@',()=>engine).replace('@@DATA@@',()=>JSON.stringify(data).replace(/</g,'\\u003c')).replace('@@FEEDBACK@@',()=>read('feedback_view.tpl')).replace('@@VIEW@@',()=>read('feedback_view.js')+'\n'+read('desk.js'));
assert(!page.includes('@@'));assert.doesNotMatch(page,/\b(?:XMLHttpRequest|WebSocket|fetch|localStorage)\b|https?:\/\//);
if(process.argv.includes('--check'))assert.equal(A.digest('desk.html'),A.hash(page));else fs.writeFileSync(A.file('desk.html'),page);
console.log('offline desk',Buffer.byteLength(page),A.hash(page));
