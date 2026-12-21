import {chromium} from '../../../2026-12-14/new-chat/work/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import probe from '../outputs/试探模型.js';
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu','--disable-background-networking']});
try{
for(const width of [1280,390]){
  const page=await browser.newPage({viewport:{width,height:990}});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{if(!r.url().startsWith('file:'))errors.push(r.url())});
  await page.goto(pathToFileURL(resolve('outputs/小车试探实验.html')).href);
  page.setDefaultTimeout(4500);
  const fit=async()=>assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  assert.deepEqual(errors,[]);
  await fit();
  await page.screenshot({path:'work/bench-'+width+'.png'});
  assert.match(await page.innerText('#sample'),/重推（2） → 轻推（1）/);
  await page.click('#next');await page.click('#prev');
  await page.selectOption('#test','independent');
  await page.selectOption('#seed','3');
  const score=probe.test(3,probe.select(probe.train(3),.07),.07,'independent').adaptive.error;
  assert.equal(await page.innerText('#table .emphasis td:nth-child(2)'),(100*score).toFixed(2)+'%');
  await page.selectOption('#train','clean');await fit();
  await page.click('#restore');
  await page.locator('#price').evaluate(e=>{e.value=0.35;e.dispatchEvent(new Event('input'))});
  assert.match(await page.innerText('#program'),/跳过测量/);
  await page.click('[data-key=results]');await fit();
  assert.match(await page.innerText('#bars'),/19.28%/);
  assert.match(await page.innerText('#comparison'),/19.90%/);
  await page.selectOption('#comparisonPeriod','all');
  assert.match(await page.innerText('#comparison'),/10.04%/);
  await page.selectOption('#period','2');await fit();
  if(width>500){
    await page.click('#repeat');
    await page.getByText('已重算，汇总结果与存档一致。',{exact:true}).waitFor({timeout:20000});
  }
  await page.click('[data-key=method]');await fit();
  await page.click('[data-key=lab]');await fit();
  assert.deepEqual(errors,[]);
  console.log('verified',width);
  await page.close();
}
}finally{await browser.close()}
