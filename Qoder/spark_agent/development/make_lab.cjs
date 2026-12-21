'use strict';
const A=require('./archive.cjs'),fs=require('node:fs'),assert=require('node:assert/strict');
const text=k=>A.read(k).toString('utf8');
const study=name=>{
 const plan=A.json(name+'_plan.json'),result=A.json(name+'_results.json');assert.equal(A.digest(name+'_plan.json'),result.plan);
 for(const [file,pin] of Object.entries(plan.pins))assert.equal(A.digest(file),pin,file);
 return result;
};
const main=study('causal_growth'),field=study('field_trial');
const stats={by:main.summary,gates:main.gates,field:{gates:field.gates,metrics:field.metrics,summary:field.summary}};
// Static wrappers only, no dynamic compilation, filesystem access or evaluation of data in the browser.
const names=['../neuro/circuit','./english','./student','./credit','./school','./scientist','./check_inquiry','./retention','./plastic','./transfer','./inquiry_world','./agency','./habitat'];
const code=names.map(n=>`define(${JSON.stringify(n)},function(module,require){\n${text(n+'.js')}\n});`).join('\n');
const src=text('assessment.cjs');const measure=src.slice(src.indexOf('function score('),src.indexOf('module.exports='));
const exam=require('./assessment.cjs').fresh;
const page=text('lab.tpl').replace('@@STYLE@@',()=>text('desk.tpl').split('<style>')[1].split('</style>')[0]).replace('@@CODE@@',()=>code).replace('@@MEASURE@@',()=>measure).replace('@@EXAM@@',()=>JSON.stringify(exam)).replace('@@STATS@@',()=>JSON.stringify(stats)).replace('@@UI@@',()=>text('lab.js'));
assert(!page.includes('@@'));assert.doesNotMatch(page,/\b(?:fetch|WebSocket|XMLHttpRequest|localStorage|eval)\b|https?:\/\//);
if(process.argv.includes('--check'))assert.equal(A.digest('lab.html'),A.hash(page));else fs.writeFileSync(A.file('lab.html'),page);
console.log('Offline lab',Buffer.byteLength(page),A.hash(page));
