import {chromium} from '../../../../2026-12-14/new-chat/work/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';import fs from 'node:fs';import path from 'node:path';import {pathToFileURL} from 'node:url';
const root='work/round18/';
const read=f=>JSON.parse(fs.readFileSync(root+f,'utf8'));
const reply=Object.entries(read('review_commit.json').marks).map(([id,tag])=>JSON.stringify({id,tag})).join('\n');
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu','--disable-background-networking']});
try {
 for(const width of [1400,390,820]){
  let errs=[],requests=[];const p=await browser.newPage({viewport:{width,height:996},acceptDownloads:true});
  p.setDefaultTimeout(5000);
  p.on('pageerror',e=>{errs.push(e.message);console.log('PAGE ERR',e.message)});p.on('request',r=>{if(!r.url().startsWith('file:')&&!r.url().startsWith('blob:'))requests.push(r.url())});
  await p.goto(pathToFileURL(path.resolve('outputs/拾忆记忆实验室.html')).href);assert.deepEqual(errs,[]);
  const okFit=async()=>{let x=await p.evaluate(()=>[innerWidth,document.documentElement.scrollWidth]);assert(x[1]<=x[0],x.join(' '))};
  const go=async k=>{await p.locator('#nav_'+k).click();assert(await p.locator('#s_'+k).isVisible());await okFit();assert.deepEqual(errs,[]);assert(!/(undefined|NaN|\[object Object\])/.test(await p.innerText('#s_'+k)),k)};
  await okFit();await p.screenshot({path:root+'home-'+width+'.png'});assert.match(await p.innerText('#s_home'),/200/);
  await go('exam');await p.locator('[data-set="reread"]').first().click();assert.equal(await p.locator('#caseList button').count(),5);assert.match(await p.innerText('#caseBody'),/第二次判读/);await go('exam');await p.locator('[data-id="F20"]').first().click();assert.match(await p.innerText('#caseBody'),/北山报/);await okFit();
  await go('read');for(let k of [1,3,5,10,20]){await p.click('#depthTabs [data-key="'+k+'"]');assert.match(await p.innerText('#depthSummary'),new RegExp({1:125,3:324,5:347,10:350,20:350}[k]));await okFit()}
  await p.click('#stressTabs [data-key="20"]');assert.match(await p.innerText('#stressTable'),/317/);
  await p.click('#depthTabs [data-key="5"]');await p.screenshot({path:root+'read-'+width+'.png'});await go('answer');
  await p.click('#qSplit [data-key="short"]');assert.match(await p.innerText('#qTab'),/100\/274/);await go('write');
  for(let key of ['natural','x','x2','special','patch']){await p.click('#writeTabs [data-key="'+key+'"]');await okFit();assert(!/(undefined|NaN)/.test(await p.innerText('#wPanel')))}
  await go('mix');assert.match(await p.innerText('#mixOut'),/164/);await p.click('#presets [data-num="226"]');assert.match(await p.innerText('#mixOut'),/200/);await p.click('#presets [data-num="0"]');assert.match(await p.innerText('#mixOut'),/141/);
  await go('cases');for(let [key,n]of Object.entries({old:192,reread:192,probe:48,review:226,natural:256,x:240,x2:226,special:192,patch:180,search:350,qa:350})){await p.selectOption('#caseSet',key);assert.equal(await p.locator('#caseList button').count(),n,key);await p.click('#nextCase');await okFit();assert(!/(undefined|NaN)/.test(await p.innerText('#caseBody')),key)}
  await p.selectOption('#caseSet','review');await p.selectOption('#caseFilter','wrong');assert.equal(await p.locator('#caseList button').count(),26);
  const dl=p.waitForEvent('download');await p.click('#exportCases');assert.equal(fs.readFileSync(await (await dl).path(),'utf8').trim().split('\n').length,26);
  await p.selectOption('#caseSet','patch');await p.selectOption('#caseFilter','won');assert.equal(await p.locator('#caseList button').count(),14);
  await p.screenshot({path:root+'patch-'+width+'.png'});
  await go('importer');await p.fill('#importText',reply.split('\n').slice(1).join('\n'));await p.click('#scoreNow');assert.match(await p.innerText('#resultMsg'),/225/);
  await p.fill('#importText',reply.replace('B002','B001'));await p.click('#scoreNow');assert.match(await p.innerText('#resultMsg'),/重复/);
  await p.fill('#importText',reply);await p.fill('#modelName','<svg onload=alert(7)>');await p.click('#scoreNow');assert.match(await p.innerText('#resultMsg'),/200\/226/);assert.equal(await p.locator('#resultMsg svg').count(),0);
  const out=p.waitForEvent('download');await p.click('#blindDownload');assert.equal(fs.readFileSync(await (await out).path(),'utf8').replace(/\r/g,''),fs.readFileSync('outputs/同卷盲测226题.txt','utf8').replace(/\r/g,''));
  await p.locator('#resultMsg [data-set="submitted"]').click();assert.equal(await p.locator('#caseList button').count(),26);await okFit();
  await go('method');assert.deepEqual(errs,[]);assert.deepEqual(requests,[]);
  const links=await p.locator('a').evaluateAll(aa=>aa.map(x=>x.getAttribute('href')).filter(s=>s?.startsWith('./')));if(process.argv.includes('--delivery'))for(let url of links)assert(fs.existsSync(path.resolve('outputs',url)));
  console.log('PASS',width,'all tabs, controls, downloads, signed worksheet scores, no requests');await p.close();
 }
}finally{await browser.close()}
