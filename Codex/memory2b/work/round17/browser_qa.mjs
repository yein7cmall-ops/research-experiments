import fs from 'node:fs';import path from 'node:path';import assert from 'node:assert/strict';
import {chromium} from '../../../../2026-12-14/new-chat/work/node_modules/playwright-core/index.mjs';
const [origin,folder]=process.argv.slice(2);
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin));
const b=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-background-networking','--disable-gpu']});
const errors=[];const log=[];
try{
 for(const width of [1312,390]){
  const p=await b.newPage({viewport:{width,height:width===390?844:984}});p.setDefaultTimeout(6500);
  p.on('pageerror',e=>errors.push(e.message));
  p.on('request',r=>{if(!r.url().startsWith(origin+'/')&&!r.url().startsWith('data:'))errors.push('external '+r.url())});
  const click=selector=>p.locator(selector).first().click(),waitFor=async(selector,s,timeout=8000)=>p.waitForFunction(([k,x])=>document.querySelector(k)?.innerText.includes(x),[selector,s],{timeout});
  const wait=()=>p.waitForFunction(()=>!document.querySelector('#refresh').disabled,null,{timeout:110000});
  const fit=async()=>assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  const add=async(k,v)=>{await click('#new');await p.fill('#field',k);await p.fill('#value',v);await click('#save');await wait();await waitFor('#list',k)};
  try{
   await p.goto(origin);await waitFor('#access','只读');await wait();await fit();
   await p.fill('#scope','本机验收'+width);await click('#open');await wait();await waitFor('#activeScope','本机验收'+width);
   await click('#toggle');await wait();await waitFor('#access','允许写入');
   await add('项目名称','候鸟');await add('会议地点','星河厅');
   await p.locator('input[data-key="会议地点"]').uncheck();await click('#peek');await wait();
   assert(!(await p.innerText('#answer')).includes('星河厅'));assert.match(await p.innerText('#answer'),/候鸟/);
   await p.fill('#message','项目的名称是什么？只回答名称。');await click('#send');await wait();await waitFor('#answer','候鸟');await waitFor('#health','已加载');
   await click('[data-example="risky"]');await click('#check');await wait();await waitFor('#last','需要追问');
   assert.match(await p.innerText('#queue'),/背包/);await fit();
   await p.screenshot({path:path.join(folder,'app'+width+'.png'),fullPage:true});
   await click('[data-act="no"]');await wait();await waitFor('#queue','没有等待');assert(!(await p.innerText('#list')).includes('行李'));
   await click('[data-example=clear]');await click('#check');await wait();await waitFor('#last','建议写入');await click('[data-act=commit]');await wait();await waitFor('#list','预约.西馆');
   await click('[data-act=explain][data-id="预约.西馆"]');await waitFor('#dialogText','西馆接受预约');await click('#yes');await wait();
   await click('[data-act=edit][data-id="项目名称"]');await p.fill('#value','月光');await click('#save');await click('#yes');await wait();await waitFor('#list','月光');
   await click('[data-act=undo][data-id="项目名称"]');await click('#yes');await wait();await waitFor('#list','候鸟');
   await click('[data-act=forget][data-id="会议地点"]');await click('#yes');await wait();assert(!(await p.innerText('#list')).includes('星河厅'));
   await click('[data-example=unknown]');await click('#check');await wait();await waitFor('#queue','条件成立');
   await click('#toggle');await click('#yes');await wait();await waitFor('#queue','没有等待');
   await p.reload();await waitFor('#access','只读');await wait();await p.fill('#scope','本机验收'+width);await click('#open');await wait();await waitFor('#list','候鸟');await fit();
   await p.fill('#scope','另一窗口'+width);await click('#open');await wait();assert(!(await p.innerText('#list')).includes('候鸟'));await fit();
   assert.deepEqual(errors,[]);log.push({width,pass:true,steps:19});console.log('browser passed',width);
  }catch(e){console.error('Failed page',width,(await p.innerText('body')).slice(0,1700));await p.screenshot({path:path.join(folder,'error'+width+'.png'),fullPage:true});throw e}
  finally{await p.close()}
 }
 fs.writeFileSync(path.join(folder,'browser.json'),JSON.stringify({log,errors},null,2));
}finally{await b.close()}
