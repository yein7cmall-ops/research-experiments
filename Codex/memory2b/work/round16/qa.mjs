import {chromium} from '../../../../2026-12-14/new-chat/work/node_modules/playwright-core/index.mjs';
import {pathToFileURL} from 'node:url';import path from 'node:path';import fs from 'node:fs';import assert from 'node:assert/strict';
const b=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--disable-background-networking','--disable-gpu']});
try{for(const w of [1320,390]){
 const p=await b.newPage({viewport:{width:w,height:960},acceptDownloads:true});const errors=[];p.on('pageerror',e=>errors.push(e.message));p.setDefaultTimeout(3500);
 await p.goto(pathToFileURL(path.resolve('outputs/取消之前再核对一次.html')).href);
 assert.deepEqual(errors,[]);assert((await p.innerText('body')).includes('64 → 69'));assert(!(await p.innerText('body')).includes('__'));
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await p.screenshot({path:'work/round16/site'+w+'.png'});
 const n=async()=>p.locator('#ids option').count();
 assert.equal(await n(),5);await p.click('[data-reply=y]');assert.match(await p.innerText('#response'),/拟写/);
 await p.click('#next');await p.click('[data-reply=u]');assert.match(await p.innerText('#response'),/等待/);
 await p.click('#prev');await p.click('[data-reply=n]');assert.match(await p.innerText('#response'),/取消/);
 const dl=p.waitForEvent('download');await p.click('#export');const output=await dl;const s=fs.readFileSync(await output.path(),'utf8');assert.equal(s.trim().split('\n').length,5);
 await p.click('[data-jump="Z01-8"]');assert.match(await p.innerText('#detail'),/小榆/);assert.equal(await p.inputValue('#method'),'literal');
 await p.click('[data-jump="P07a"]');assert.match(await p.innerText('#detail'),/西馆/);await p.locator('#detail').screenshot({path:'work/round16/card'+w+'.png'});
 for(const [k,c] of [['main',216],['hard',72],['validation',72],['regression',12],['blind',120]]){
   await p.selectOption('#set',k);assert.equal(await n(),c);
   for(const m of ['full','legacy','literal','guard','fast','final'])await p.selectOption('#method',m);
 }
 await p.selectOption('#mode','challenge');assert.equal(await n(),1);await p.selectOption('#mode','lost');assert.equal(await n(),0);
 await p.click('#reset');await p.fill('#search','B01-2');assert.equal(await n(),1);
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 assert.deepEqual(errors,[]);await p.close();console.log(w,'passed');
}}finally{await b.close()}
