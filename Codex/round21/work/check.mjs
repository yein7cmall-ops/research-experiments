import {chromium} from '../../../2026-12-14/new-chat/work/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import path from 'node:path';
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu','--disable-background-networking']});
try {
for(const width of [1350,390]){
 const page=await browser.newPage({viewport:{width,height:930}}),errors=[];
 page.setDefaultTimeout(3000);
 page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(!r.url().startsWith('file:'))errors.push(r.url())});
 await page.goto(pathToFileURL(path.resolve('outputs/拾忆2B_纠正之后.html')).href);
 assert.deepEqual(errors,[]);assert.equal(await page.locator('#scene option').count(),8);
 await page.screenshot({path:'work/home'+width+'.png'});
 const fit=async()=>assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await fit();assert.match(await page.innerText('#duo'),/重复表达可能有助于/);
 await page.click('#next21');assert.equal(await page.inputValue('#scene'),'direction');await page.click('#back21');
 for(const k of await page.locator('#scene option').evaluateAll(nodes=>nodes.map(n=>n.value))){
   await page.selectOption('#scene',k);
   for(const a of ['product','chat','lora','context']){
    await page.selectOption('#arm0',a);assert.equal(await page.locator('#duo .said').count(),4);await fit();
   }
 }
 await page.click('#old21');await page.click('#reveal');await page.locator('#compare [data-pick]').first().click();
 const dl=page.waitForEvent('download');await page.click('#save');const download=await dl;assert.match(download.suggestedFilename(),/仅含选择/);
 await page.locator('#compare [data-reply]').first().click();assert(await page.locator('#again').isVisible());
 for(const k of ['probe','blind','shift','gate','actual','how']){
   await page.click('#go_'+k);await fit();assert(await page.locator('#'+k).isVisible());
   if(k==='probe'){for(const v of ['neutral','plain','both','original']){await page.selectOption('#cell',v);assert.equal(await page.locator('#pv .rail').count(),6);await fit()} await page.selectOption('#suf','direction');assert.match(await page.innerText('#sv'),/逐字相同/)}
   if(k==='shift')await page.selectOption('#shiftSelect','learn');
   if(k==='blind'){for(const a of ['main','actual','tune','past','style','ordinary']){await page.selectOption('#pair',a);await fit();assert.equal(await page.locator('#compare .take').count(),2)}}
 }
 assert.deepEqual(errors,[]);console.log('verified',width);await page.close();
}
}finally{await browser.close()}
