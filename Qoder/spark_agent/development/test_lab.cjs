'use strict';
const A=require('./archive.cjs'),vm=require('node:vm'),assert=require('node:assert/strict'),test=require('node:test');
const [html,js]=A.read('lab.html').toString().split('<script>');
const elements=new Map();let interval,download;
const create=()=>({value:'',checked:false,get valueAsNumber(){return +this.value;},click(){if(this.download)download=this.download;else this.onclick();}});
for(const [,id]of html.matchAll(/\bid="([^"]+)"/g)){assert(!elements.has(id));elements.set(id,create());}
const get=id=>{assert(elements.has(id),id);return elements.get(id);},click=id=>get(id).click();
for(const [k,v] of Object.entries({seed:'41001',history:'positive',rule:'explain',bet:'right'}))get(k).value=v;
const c=vm.createContext({document:{getElementById:get,createElement:create},setInterval(fn){interval=fn;return 1;},clearInterval(){interval=null;},setTimeout(fn){fn();},Blob,URL});
vm.runInContext(js.split('</script>')[0],c,{timeout:5000});
test('Offline engine reproduces raw trial results including an unfavorable first example',()=>{
 const batch=A.json('causal_growth_results.json');assert.match(get('first').textContent,/a chair/);click('counterexample');assert.match(get('difference').textContent,/多练 48 次.*升高 0.00546/);
 for(const history of ['positive','reverse','unrelated','blank'])for(const bet of ['right','wrong'])for(const cut of (history==='positive'?[true,false]:[false])){
  get('history').value=history;get('bet').value=bet;get('cut').checked=cut;get('history').onchange();
  const g=batch.rows.find(r=>r.subject===0&&r.seed===41001&&r.history===history)[bet];
  const cards=get('branches').innerHTML.split('<article').slice(1);assert.equal(cards.length,3);
  const keys=cut?['earlyControl','earlyOnly']:['neutral','signal'];if(!cut&&history==='positive'&&bet==='right')keys.push('explain');
  for(const [i,key] of keys.entries()){assert(cards[i].includes(`<strong>${g[key].total}</strong>`));assert(cards[i].includes(g[key].final.toFixed(5)));}
 }
 click('positive');assert.match(get('difference').textContent,/降低 0.00441/);click('short');click('save');const past=get('branches').innerHTML;click('go');interval();click('load');assert(!interval);assert.equal(get('branches').innerHTML,past);click('step');assert.equal(get('counter').textContent,'第 193 步');click('export');assert.equal(download,'forks-41002-193.json');click('reset');assert.match(get('difference').textContent,/相同/);assert.match(get('audit').textContent,/10.04.*-0.22/);
});
