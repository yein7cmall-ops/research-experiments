import {chromium} from '../../../../2026-12-14/new-chat/work/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';import fs from 'node:fs';import path from 'node:path';import {pathToFileURL} from 'node:url';
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu','--disable-background-networking']});
try{
for(const width of [1320,390]){
 const p=await browser.newPage({viewport:{width,height:1080}});let errors=[];p.on('pageerror',e=>errors.push(e.message));p.on('request',r=>{if(!r.url().startsWith('file:'))errors.push(r.url())});
 await p.goto(pathToFileURL(path.resolve('outputs/泛化复核.html')).href);p.setDefaultTimeout(4000);
 assert.deepEqual(errors,[]);assert.equal(await p.locator('#topic option').count(),30);
 assert.equal(await p.inputValue('#topic'),'V02');assert.match(await p.innerText('#cases'),/韩淼/);
 assert.equal(await p.locator('#cases .variant').count(),6);assert.equal(await p.locator('#cases .no').count(),1);
 assert.match(await p.innerText('#models'),/427.2/);assert.match(await p.innerText('#family'),/102.8/);
 await p.screenshot({path:'work/round19/audit-'+width+'.png'});
 await p.click('#next');assert.equal(await p.inputValue('#topic'),'V03');await p.click('#prev');assert.equal(await p.inputValue('#topic'),'V02');
 for(const [name,num,groups] of [['base',128,1],['guard',135,4],['special',142,4]]){
  await p.click('[data-arm="'+name+'"]');
  let total=await p.evaluate(()=>{const s=document.querySelector('#topic');let n=0,m=0;for(const o of s.options){s.value=o.value;s.dispatchEvent(new Event('change'));let a=document.querySelectorAll('#cases .yes').length;n+=a;m+=+(a===6);if(document.documentElement.scrollWidth>innerWidth)throw Error('overflow')}return [n,m]});
  assert.deepEqual(total,[num,groups])
 }
 assert(!/undefined|NaN/.test(await p.innerText('body')));assert.deepEqual(errors,[]);
 for(const k of await p.locator('a').evaluateAll(aa=>aa.map(x=>x.getAttribute('href')).filter(s=>s.startsWith('./')))) assert(fs.existsSync(path.resolve('outputs',k)),k);
 console.log(width,'PASS',3*30,'group views');await p.close()
}
}finally{await browser.close()}
