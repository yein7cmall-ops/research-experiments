'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const file=n=>path.resolve(__dirname,n),read=n=>fs.readFileSync(file(n),'utf8'),json=n=>JSON.parse(read(n));
const hash=x=>crypto.createHash('sha256').update(x).digest('hex');
for(const k of ['trial/plan.json','pressure_plan.json','cost_plan.json','endurance/plan.json']){
 for(const [name,pin] of Object.entries(json(k).pins))assert.equal(hash(read(name)),pin,name);
}
const c=json('cost_results.json'),e=json('endurance/current.json');
assert.equal(c.plan,hash(read('cost_plan.json')));assert.equal(c.passed,true);assert.equal(e.digest,hash(JSON.stringify(e.state)));assert(e.completed&&e.step===1048576);
const main=json('trial/results.json');assert.equal(main.passed,false);assert.equal(main.causal.unique,6);
const src=['../neuro/circuit.js','../growth/exam.js','field.js','organism.js','life.js','motivation.js'].map(read).join('\n');
const html=read('watch.tpl').replace('@@ENGINE@@',()=>src).replace('@@DATA@@',()=>JSON.stringify({main,cost:c.summary,end:e})).replace('@@PANEL@@',()=>read('watch.js'));
assert(!html.includes('@@'));assert.doesNotMatch(html,/\b(fetch\(|WebSocket|XMLHttpRequest|localStorage)\b|https?:\/\//);
if(process.argv.includes('--check'))assert.equal(read('watch.html'),html);else fs.writeFileSync(file('watch.html'),html);
console.log('watch.html',Buffer.byteLength(html),hash(html));
