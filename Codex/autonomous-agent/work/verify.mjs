import {existsSync} from 'node:fs';
import assert from 'node:assert/strict';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';
const req=createRequire(import.meta.url);
const {chromium}=process.env.PLAYWRIGHT_ENTRY?await import(pathToFileURL(resolve(process.env.PLAYWRIGHT_ENTRY)).href):await import('playwright-core');
const stats=req('./experiment/summary.json').summary;
const paths=[process.env.CHROME_PATH,'C:/Program Files/Google/Chrome/Application/chrome.exe','/usr/bin/chromium','/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'];
const executablePath=paths.find(p=>p&&existsSync(p));
const browser=await chromium.launch({headless:true,executablePath,args:['--disable-gpu','--disable-background-networking']});
const horizon=req('./joint/horizon.json').summary;
const archived=req('./joint/data.json');
try{
for(const width of [1280,390,320]){
 const p=await browser.newPage({viewport:{width,height:970}}),errors=[];
 p.setDefaultTimeout(4000);
 p.on('pageerror',e=>errors.push(e.message));p.on('request',r=>{if(!r.url().startsWith('file:'))errors.push(r.url())});
 await p.goto(pathToFileURL(resolve('outputs/第三次测量值得吗.html')).href);
 const fit=async()=>assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await fit();assert.deepEqual(errors,[]);
 await p.screenshot({path:'work/view-'+width+'.png'});
 assert.match(await p.innerText('#reason'),/纠正成功/);
 await p.click('#harm');assert.match(await p.innerText('#reason'),/改判后失败/);
 await p.click('#skip');assert.match(await p.innerText('#reason'),/暂停加测/);
 await p.click('#save');assert.match(await p.innerText('#reason'),/纠正成功/);
 await p.click('#next');await p.click('#back');
 await p.locator('summary').first().click();await fit();
 for(const n of ['0','0.01','0.05']){
   await p.click('[data-n="'+n+'"]');await fit();
   assert.match(await p.innerText('#diff'),n==='0'?/1.19/:n==='0.01'?/5.33/:/13.38/);
 }
 for(let i=0;i<4;i++){await p.click('[data-e="'+i+'"]');await fit()}
 assert.match(await p.innerText('#explain'),/527/);
 for(const [key,val] of Object.entries(stats)){
   await p.selectOption('#scenario',key);
   for(const phase of ['all','shift','return']){
     await p.click('[data-p="'+phase+'"]');
     assert.equal(await p.innerText('.highlight .n'),val[phase].verify.loss.toFixed(5));await fit();
   }
 }
 await p.locator('#price').evaluate(el=>{el.value='0.2';el.dispatchEvent(new Event('input'))});
 assert.equal(await p.innerText('#amount'),'0.20');await p.click('#reset');
 assert.equal(await p.innerText('.highlight .n'),'0.17973');await fit();
 await p.locator('#car').evaluate(el=>{el.value=960;el.dispatchEvent(new Event('input'))});
 assert(await p.locator('#next').isDisabled());assert.deepEqual(errors,[]);
 for(const mode of ['fresh','return']){
   await p.click('[data-mode="'+mode+'"]');
   for(const width of [48,96,192,384]){
     await p.selectOption('#period',String(width));await fit();
     const d=horizon[mode+width].compare['recall-zero'].mean;
     assert.equal(await p.innerText('#memoryDelta'),(d>0?'+':'')+d.toFixed(5));
   }
 }
 await p.selectOption('#period','96');
 await p.click('#jointPanel summary');await fit();
 assert.match(await p.innerText('#jointFirst'),/0.40234/);
 assert.match(await p.innerText('#stopTable'),/0.51558/);
 await p.locator('#jointPanel').scrollIntoViewIfNeeded();
 if(width>=390)await p.locator('#jointPanel').screenshot({path:'work/joint-'+width+'.png'});
 for(const k of ['main','clean','short','noisy','stable','novel']){
   const i=width===1280?0:width===390?68:127;
   await p.selectOption('#seedRun',String(3001+i));await p.selectOption('#worldRun',k);await p.click('#runNow');
   const result=await p.evaluate(()=>({seed:session.seed,condition:session.condition,totals:session.totals,events:session.events,n:session.log.length}));
   assert.equal(result.seed,i+3001);assert.equal(result.condition,k);assert.equal(result.n,archived[k][i].num);
   for(const m of ['joint','forget','zero'])for(const v of ['miss','reads','loss'])assert.equal(result.totals[m][v],archived[k][i].methods[m][v]);
   assert.deepEqual(result.events,archived[k][i].methods.joint.events);await fit();
 }
 const [d]=await Promise.all([p.waitForEvent('download'),p.click('#downloadRun')]);
 const copy=JSON.parse((await import('node:fs')).readFileSync(await d.path(),'utf8'));
 assert.equal(copy.log.length,copy.durations.reduce((s,x)=>s+x,0));
 assert.equal(copy.log.reduce((s,x)=>s+x.joint.inputs.length,0),copy.totals.joint.reads);
 assert.equal(copy.log.reduce((s,x)=>s+x.joint.miss,0),copy.totals.joint.miss);
 if(width>=390)await p.locator('#local').screenshot({path:'work/rerun-'+width+'.png'});
 assert.deepEqual(errors,[]);
 console.log('verified',width);await p.close();
}
}finally{await browser.close()}
