'use strict';
const vm=require('node:vm'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const [markup,script]=fs.readFileSync(path.join(__dirname,'watch.html'),'utf8').split('<script>');
const els=new Map();for(const [,id,attrs] of markup.matchAll(/\bid="([^"]+)"([^>]*)>/g)){
 assert(!els.has(id));els.set(id,{value:(/value="([^"]*)"/.exec(attrs)||[])[1]??'0',checked:false,setAttribute(k,v){this[k]=v;}});
}
const $=id=>{assert(els.has(id),id);return els.get(id);};$('sample').value='1';let pulse=null,exported;
const c=vm.createContext({document:{getElementById:$,createElement(){return {click(){exported=this.download;}};}},Blob,URL,setInterval(fn){pulse=fn;return 1;},clearInterval(){pulse=null;},setTimeout(fn){fn();}});
vm.runInContext(script.split('</script>')[0],c,{timeout:5000});
const get=s=>JSON.parse(vm.runInContext(`JSON.stringify(${s})`,c));
const click=id=>{assert(!$(id).disabled);$(id).onclick();};
const change=(id,v)=>{$(id).value=String(v);$(id).onchange();};
assert.match($('reversal').innerHTML,/3\.34%/);assert.match($('reversal').innerHTML,/15\.97%/);
const data=require('./cost_results.json');for(let k=0;k<6;k++){
 change('prices',k);const zero=get('priceRows.map(rows=>rows.slice(640).filter(r=>r.reward.energy===0).length/896)');
 assert.deepEqual(zero,data.records[0].data[k].slice(0,2).map(m=>m[1]));
 const pts=[...$('balance').innerHTML.matchAll(/points="([^"]+)"/g)];assert.equal(pts.length,2);
 for(const [j,line] of pts.entries()){const rows=get('priceRows['+j+'].map(r=>r.reward.energy)');const a=line[1].split(' ');assert.equal(a.length,1536);a.forEach((pair,i)=>{const [x,y]=pair.split(',').map(Number);assert(Math.abs(x-(30+556*(i+1)/1536))<.006&&y===188-5.25*rows[i]);});}
}
click('latePrice');click('pricePlay');pulse();assert.equal(get('priceDay'),645);click('nav1');assert(!pulse);click('miss');assert.match($('effect').textContent,/未改变/);click('undo');change('seed',13105);click('flip');assert.match($('effect').textContent,/73/);
click('nav2');assert.match($('difference').textContent,/266/);$('cut').checked=true;$('cut').onchange();assert.match($('difference').textContent,/完全相同/);$('cut').checked=false;change('sample',0);assert.match($('difference').textContent,/完全相同/);
click('nav3');click('stash');click('live');pulse();pulse();assert.equal(get('individual.brain.t'),1048776);click('recall');assert(!pulse);assert.equal(get('individual.world.t'),1048576);click('one');click('download');assert.equal(exported,'pc-state-1048577.json');click('nav4');assert.match($('risk').innerHTML,/124 负/);console.log('PASS: all 5 views, 18432 points, swap, cut, reversal, counterexample and snapshot restore; offline logic, no browser render.');
