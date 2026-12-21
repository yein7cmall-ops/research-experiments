import {chromium} from '../../../../2026-12-14/new-chat/work/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';import fs from 'node:fs';import path from 'node:path';import {pathToFileURL} from 'node:url';
const b=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu','--disable-background-networking']});
try{
 for(const width of [1200,390]){
 const p=await b.newPage({viewport:{width,height:1000},acceptDownloads:true}),e=[];
 p.on('pageerror',x=>e.push(x.message));p.setDefaultTimeout(6000);await p.goto(pathToFileURL(path.resolve('outputs/外置记忆验收与错题回查.html')).href);
 const fit=async()=>assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));const n=()=>p.locator('#id option').count();
 assert.deepEqual(e,[]);await fit();assert.equal(await n(),144);assert.equal(await p.inputValue('#id'),'R16-4');
 await p.screenshot({path:'work/round17/audit'+width+'.png'});const links=await p.locator('a').evaluateAll(a=>a.map(t=>t.getAttribute('href')));for(const k of links)if(k.startsWith('./'))assert(fs.existsSync(path.resolve('outputs',k)),k);
 await p.click('[data-reply=U]');assert.match(await p.innerText('#reply'),/继续等待/);
 await p.locator('[data-id="R02-1"]').first().click();assert.match(await p.innerText('#detail'),/白鹤书院/);
 await p.selectOption('#filter','saved');assert.equal(await n(),4);
 const dl=p.waitForEvent('download');await p.click('#download');const saved=await dl;assert.equal(fs.readFileSync(await saved.path(),'utf8').trim().split('\n').length,4);
 await p.selectOption('#filter','blocked');assert.equal(await n(),1);
 await p.click('[data-id=S0231]');assert.equal(await n(),2304);assert.match(await p.innerText('#detail'),/春台剧社/);await p.selectOption('#filter','newBad');assert.equal(await n(),3);
 for(const [k,v]of Object.entries({archive:120,interactive:120,development:360,transfer:864,release:144,dialogue:96})){await p.selectOption('#set',k);assert.equal(await n(),v);await fit()}
 await p.fill('#query','D065');assert.equal(await n(),1);await p.locator('#detail details summary').click();assert.match(await p.innerText('#detail'),/历史专项筛选/);
 await p.locator('#detail').screenshot({path:'work/round17/report_case'+width+'.png'});assert.deepEqual(e,[]);console.log(width,'PASS',links.length);await p.close()
 }
}finally{await b.close()}
