import {chromium} from '../../../../2026-12-14/new-chat/work/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import path from 'node:path';
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
try{
 const p=await browser.newPage({viewport:{width:1320,height:920}});
 const errors=[];
 p.on('pageerror',e=>errors.push(e.message));
 p.setDefaultTimeout(5000);
 await p.goto(pathToFileURL(path.resolve('outputs/记忆诊断台.html')).href);
 const ui=()=>p.evaluate(()=>[document.querySelector('#suite').value,document.querySelector('#run').value,document.querySelector('#base')?.value,document.querySelector('.hero b').textContent.trim()]);
 assert.deepEqual(await ui(),['old','routed','r15base','163 / 192']);
 await p.screenshot({path:'work/round15/station-desktop.png'});
 await p.locator('[data-val="r15lora,r15base"]').click();
 assert.deepEqual(await ui(),['old','r15lora','r15base','129 / 192']);
 assert.ok((await p.locator('#app').innerText()).includes('改对 17 道'));
 assert.ok((await p.locator('#app').innerText()).includes('改错 3 道'));
 await p.locator('[data-val="r15base,r15raw"]').click();
 assert.deepEqual(await ui(),['old','r15base','r15raw','115 / 192']);
 await p.locator('[data-act=rawReview]').click();
 assert.equal(await p.locator('tr[data-act=detail]').count(),8);
 await p.locator('button[data-val=A10][data-act=detail]').click();
 assert.ok((await p.locator('#app').innerText()).includes('WRITE J.Y.'));
 await p.locator('[data-act=runDetail][data-val=r15base]').click();
 assert.ok((await p.locator('#app').innerText()).includes('运行证据'));
 await p.locator('[data-act=tab][data-val=home]').click();
 const sets={old:[33,115,129,163,156],probe:[20,32,36,41,38],nli:[25,18,21,29]};
 for(const [suite,counts] of Object.entries(sets)){
  await p.selectOption('#suite',suite);
  for(let i=0;i<counts.length;i++){
   const id=['r15raw','r15base','r15lora','routed','guard'][i];
   await p.selectOption('#run',id);
   const state=await ui();
   assert.equal(state[1],id);
   assert.equal(parseInt(state[3]),counts[i]);
  }
 }
 await p.selectOption('#suite','follow');
 assert.equal((await ui())[1],'routed');
 await p.locator('[data-act=tab][data-val=sources]').click();
 assert.ok((await p.locator('#app').innerText()).includes('这次怎样核对原版与微调版'));
 await p.locator('[data-act=tab][data-val=journal]').click();
 await p.locator('[data-act=backup]').click();
 assert.ok(await p.locator('#modal').isVisible());
 await p.keyboard.press('Escape');
 await p.evaluate(()=>localStorage.setItem('memory-lab.local.v1',JSON.stringify({version:1,custom:[],runs:[],log:[{case:'A1',when:'test',run:'routed',kind:'review',state:'已确认',note:'保留旧笔记测试'}],packs:[]})));
 await p.setViewportSize({width:390,height:844});await p.reload();
 await p.screenshot({path:'work/round15/station-mobile.png'});
 assert.equal(await p.evaluate(()=>document.body.scrollWidth<=innerWidth),true);
 await p.locator('[data-act=tab][data-val=journal]').click();
 assert.ok((await p.locator('#app').innerText()).includes('保留旧笔记测试'));
 assert.deepEqual(errors,[]);
 console.log('Browser passed, 14 score checks, paired comparisons, invalid raw, source/backup, old storage and mobile layout.');
}finally{await browser.close()}
