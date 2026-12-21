import {chromium} from '../../../../2026-12-14/new-chat/work/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';import path from 'node:path';import {pathToFileURL} from 'node:url';
const b=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--disable-background-networking','--disable-gpu']});
try{
for (const w of [1260,385]){
const p=await b.newPage({viewport:{width:w,height:920}}),errors=[];
p.setDefaultTimeout(4000);p.on('pageerror',e=>errors.push(e.message));
await p.goto(pathToFileURL(path.resolve('outputs/面壁2B原版与微调对照.html')).href);
assert.deepEqual(errors,[]);
assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
await p.screenshot({path:'work/round15/lesson'+w+'.png'});
assert.match(await p.innerText('#matrix'),/115\/192/);
for(const [key,val,expected]of[['head','words',123],['prompt','native',129],['weight','base',115],['head','head',98],['prompt','trained_head',124],['head','words',92],['weight','lora',123],['prompt','native',129],['head','head',115],['prompt','trained_head',163]]){
 await p.selectOption('#'+key,val);assert((await p.innerText('#ab')).includes(expected+' / 192'));
}
assert.match(await p.innerText('#noise'),/西馆的规定还未公布/);assert.equal(await p.locator('#noise .wrong').count(),1);
await p.click('[data-ctx="alone"]');assert.equal(await p.locator('#noise .wrong').count(),0);
await p.click('[data-ctx="negative"]');await p.selectOption('#scene','01');assert.match(await p.innerText('#noise'),/北楼没有自习室/);
await p.selectOption('#wording','explicit');assert.equal(await p.locator('#noise .wrong').count(),0);
assert.equal(await p.locator('#chainID option').count(),256);assert.match(await p.innerText('#trace'),/第 2 步/);
for(const [id,n] of [['lost',43],['gain',4],['lucky',13]]){await p.selectOption('#filter',id);assert.equal(await p.locator('#chainID option').count(),n);await p.click('#nextCase')}
await p.locator('#chain .test').screenshot({path:'work/round15/trace'+w+'.png'});
assert.deepEqual(errors,[]);await p.close();console.log(w,'passed');
}}finally{await b.close()}
