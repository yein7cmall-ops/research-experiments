'use strict';
const fs=require('node:fs'),p=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const path=k=>p.join(__dirname,k),read=k=>fs.readFileSync(path(k),'utf8');
const hash=k=>crypto.createHash('sha256').update(k).digest('hex');
const anchors={'protocol.json':'8fb8cf8aad3d6e3d2682802fcf2c10096ddecfa8461cbbaa39f741d371b17881','summary.json':'51a941ffdb6345e75e1f29c3db141e634a32075b0a0a3bb290555f7a44025f1d',
 'by_seed.json':'d5af3fe20accc76bd1f50c77f145d7ecac7bb2f025bc47a434d655110ce7389a','revisit_plan.json':'6adb005f453225e3b2874b025d791689e814531c683af0d9a5d5f78e90c4ff86',
 'revisit_results.json':'fa7f8dfca6a386f3586e257a70eb066f8cc13bc5f52ecfbb76bc923ad2edd3b8'};
for(const [name,expected] of Object.entries({...anchors,...require('./protocol.json').pins,'revisit.cjs':require('./revisit_plan.json').implementation}))assert.equal(hash(read(name)),expected,name);
const {average,old,comparisons,diagnostic,passed}=require('./summary.json');
const repeat=require('./revisit_results.json').totals;
assert(!passed&&repeat.cutChanges===0);
const engines=['../growth/world.js','../growth/exam.js','circuit.js','lab.js','trace.js'].map(read).join('\n');
const html=read('view.html.tpl').replace('@@ENGINES@@',()=>engines).replace('@@AUDIT@@',()=>JSON.stringify({average,old,comparisons,diagnostic,repeat})).replace('@@PANEL@@',()=>read('panel.js'));
assert(!html.includes('@@'));
if(process.argv.includes('--check'))assert.equal(hash(html),hash(read('neuro.html')));
else fs.writeFileSync(path('neuro.html'),html,'utf8');
console.log('neuro.html',Buffer.byteLength(html),hash(html));
