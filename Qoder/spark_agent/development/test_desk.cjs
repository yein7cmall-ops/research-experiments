'use strict';
const vm=require('node:vm'),assert=require('node:assert/strict'),A=require('./archive.cjs');
const [doc,js]=A.read('desk.html').toString().split('<script>');
const ids=new Map();let pulse=null,download;
function get(id){assert(ids.has(id),id);return ids.get(id);}
function dom(){return {children:[],textContent:'',value:'',validity:{valid:true},checked:false,dataset:{},get valueAsNumber(){return +this.value;},appendChild(node){this.children.push(node);},replaceChildren(){this.children=[];},setAttribute(k,v){this[k]=v;},addEventListener(k,fn){this['on'+k]=fn;},querySelector(s){return s==='span'?(this.span??=dom()):get(s.slice(1));},querySelectorAll(){return ['fbNow','fbEarly','fbMiddle','fbLate'].map(get);},click(){if(this.download)download=this.download;else this.onclick();}};}
for(const [,id,attrs]of doc.matchAll(/\bid="([^"]+)"([^>]*)>/g)){assert(!ids.has(id));const x=dom();x.dataset.step=attrs.match(/data-step="(\d+)"/)?.[1];ids.set(id,x);}
get('kind').value='hidden';get('event').value='cue';
const context=vm.createContext({document:{getElementById:get,createElement:dom},Blob,URL,setTimeout(fn){fn();},setInterval(fn){pulse=fn;return 1;},clearInterval(){pulse=null;}});
vm.runInContext(js.split('</script>')[0],context,{timeout:4000});
const click=k=>get(k).click();assert.match(get('integratedResult').textContent,/102 组.*72 组.*56 组/);assert.match(get('creditCompare').innerHTML,/\+3\.11/);assert.match(get('creditCompare').innerHTML,/-1\.79/);assert.match(get('fbGuess').textContent,/ant/);click('fbCounter');assert.match(get('fbDelta').textContent,/0\.00259/);get('fbCut').checked=true;get('fbCut').onchange();assert.match(get('fbDelta').textContent,/误差相同/);
get('fbCut').checked=false;get('fbHistory').value='0';get('fbHistory').onchange();assert.match(get('fbDelta').textContent,/误差相同/);click('fbFirst');click('fbNow');click('fbNext');assert.match(get('fbAt').textContent,/第 1 /);
click('nav1');click('apply');click('many');assert.match(get('liveNote').textContent,/32,772/);click('record');click('play');pulse();click('back');assert(!pulse);click('export');assert.equal(download,'twins-33024.json');click('reset');assert.match(get('pair').innerHTML,/32,768/);
click('nav2');assert.match(get('noise').textContent,/240/);assert.match(get('buy').innerHTML,/87\.89%/);assert.match(get('buy').innerHTML,/15\.23%/);get('kind').value='single';get('kind').onchange();assert.match(get('probeRows').innerHTML,/修正/);click('nav3');assert.match(get('advice').innerHTML,/31\.63%/);click('nav4');assert.match(get('verdict').textContent,/0\.000068/);assert.match(get('transfer').innerHTML,/0\.18159/);
click('nav5');assert.match(get('ageTable').innerHTML,/63\/64/);assert.match(get('bindingTable').innerHTML,/24\.61/);assert(!get('preference').hidden);assert.match(get('crossTable').innerHTML,/早期，换入晚期权重/);assert.match(get('crossTable').innerHTML,/0\/64/);
console.log('PASS: six offline views, article conditions, twin replay/reset, inquiry, teacher, recursive and preference results. Not a rendered screenshot.');
