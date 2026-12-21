// Generate a single offline file, without external dependencies.
'use strict';
const fs=require('node:fs'),p=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const path=name=>p.join(__dirname,name),read=name=>fs.readFileSync(path(name),'utf8');
const {total,advance,gain}=JSON.parse(read('audit.json'));
function hash(s){return crypto.createHash('sha256').update(s).digest('hex');}
assert.equal(hash(read('design.json')),'937b910d0425d42f4ef84d1de4fad0924ed662c5f4432dc3494dea1fb8a40a8b');
assert.equal(hash(read('audit.json')),'7a3c8cb94931d0a028bee9a8539c3777d333eb77a06bacf566da985128b0c63a');
for(const [name,pin]of Object.entries(JSON.parse(read('design.json')).pins))assert.equal(hash(read(name)),pin);
const engines=['world.js','brain.js','exam.js','branch.js','contrast.js'].map(read).join('\n');
const html=read('view.html.tpl').replace('@@ENGINES@@',()=>engines).replace('@@SUMMARY@@',()=>JSON.stringify({total,advance,gain})).replace('@@PANEL@@',()=>read('panel.js'));
assert(!html.includes('@@'));
if(process.argv.includes('--check'))assert.equal(hash(html),hash(read('growth.html')));
else fs.writeFileSync(path('growth.html'),html,'utf8');
console.log('offline HTML',Buffer.byteLength(html),hash(html));
