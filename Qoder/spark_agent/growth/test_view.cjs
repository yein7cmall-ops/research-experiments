// Headless logic/geometry tests of exactly the script in the offline delivery, not a browser screenshot.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),p=require('node:path');
const src=fs.readFileSync(p.join(__dirname,'growth.html'),'utf8');
assert.doesNotMatch(src,/\b(XMLHttpRequest|fetch|WebSocket|localStorage)\b|<iframe|https?:\/\//i);
const B=require('./branch');
const [html,js]=src.split('<script>');const ids=new Map();
for(const [,key]of html.matchAll(/\bid="([^"]*)"/g)){
  assert(!ids.has(key));ids.set(key,{clientWidth:760,setAttribute(k,v){this[k]=v;},getBoundingClientRect(){return {left:0,width:this.clientWidth};}});
}
let timer=null,resize,download;
const el=k=>{assert(ids.has(k),k);return ids.get(k);};
const context=vm.createContext({document:{getElementById:el,createElement:k=>({click(){download=this.download;}})},
  URL,Blob,window:{addEventListener(k,fn){assert.equal(k,'resize');resize=fn;}},setTimeout(fn){fn();},
  clearInterval(){timer=null;},setInterval(fn){assert.equal(timer,null);timer=fn;return 2;}});
vm.runInContext(js.split('</script>')[0],context,{timeout:5000});
const state=()=>JSON.parse(vm.runInContext('JSON.stringify({cursor,mask,cfg,flip,rows:historyRows.map(r=>r.slice(0,cursor))})',context));
function click(k){assert(!el(k).disabled, k);el(k).onclick();}
function same(){
  const s=state(),truth=B.twins(s.cfg,s.flip);
  for(let side=0;side<2;side++)assert.deepEqual(s.rows[side],truth.lives[side].rows.slice(0,s.cursor));
  return s;
}
assert.equal(same().cursor,192);assert.match(el('compare').innerHTML,/98\.3%/);assert.match(el('compare').innerHTML,/2\.2%/);
assert.match(el('audit').innerHTML,/未过研究门槛/);
assert.match(el('counter').textContent,/98\.0%/);click('repeat');assert.match(el('counter').textContent,/暂不判断/);click('explore');assert.match(el('counter').textContent,/支持 A/);el('hidden').value='b';el('hidden').onchange();click('explore');assert.match(el('counter').textContent,/支持 B/);click('wait');assert.match(el('counter').textContent,/暂不判断/);
click('change');click('step');assert.equal(same().rows[1][192].j,0);assert.match(el('effect').textContent,/193 步/);
click('undo');assert.equal(same().rows[1][192].j,1);click('fork');assert(el('change').disabled);
click('end');assert(el('step').disabled);click('play');assert(timer);timer();assert.equal(same().cursor,2);click('play');assert(!timer);
click('join');el('alternative').value='a';el('alternative').onchange();let data=same();assert.deepEqual(...data.rows);
for(const k of ['active','even','fixed','frozen']){el('mode').value=k;el('mode').onchange();click('end');same();}
click('reset');click('x2');assert.equal(same().mask,5);el('seed').value='0';el('seed').onchange();assert(el('alert').textContent.length);assert.equal(same().cfg.seed,42);
click('reset');click('end');for(const width of [760,290]){
  el('timeline').clientWidth=width;resize();const svg=el('timeline').innerHTML;assert(!/undefined|Infinity|NaN/.test(svg));
  const {rows,mask}=state();for(const [,id,coords] of svg.matchAll(/id="path(\d)" points="([^"]+)"/g)){
    const pairs=coords.split(' ');assert.equal(pairs.length,384);
    pairs.forEach((v,i)=>{const [x,y]=v.split(',').map(Number);assert(Math.abs(x-(35+(width-47)*(i+1)/384))<.006);assert(Math.abs(y-(191-152*rows[+id][i].probe[mask]))<.006);});
  }
  assert.equal((svg.match(/<polyline/g)||[]).length,2);
}
el('slider').value='380';el('slider').oninput();click('play');for(let i=0;i<4;i++)timer();assert(!timer);assert.equal(same().cursor,384);click('download');assert.match(download,/growth-42-384.json/);
console.log('PASS offline UI: graph 290/760 px, 1536 points, play, timeline, fork, flip, undo, controls and export path. Not a browser render.');
