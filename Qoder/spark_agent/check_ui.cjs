// node check_ui.cjs — no browser, packages, files written or network.
// Exercise the actual inline script with minimal element and clock stand-ins.
'use strict';
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const vm = require('node:vm');
const read = file => readFileSync(join(__dirname, file), 'utf8');
const html = read('spark.html');
const [markup, rest] = html.split('<script>');
const source = rest.split('</script>')[0];
assert.doesNotMatch(markup, /<(?:iframe|link|img|script\s)|\s(?:src|href)\s*=/i);
assert.doesNotMatch(source, /\b(?:fetch|XMLHttpRequest|WebSocket|navigator)\b|https?:\/\//i);
const elements = new Map();
for (const [,id] of markup.matchAll(/\bid='([^']+)'/g)) {
  assert(!elements.has(id), `Duplicate ${id}`);
  elements.set(id, {clientWidth:800, setAttribute(k,v){this[k]=v;},
    getBoundingClientRect(){return {left:0, width:this.clientWidth};}});
}
const el = id => { assert(elements.has(id),`Missing ${id}`); return elements.get(id); };
let pulse = null, resize;
const ui = vm.runInNewContext(source + `\n({get rows(){return current},get control(){return reference},get pos(){return cursor}})`, {
  document:{getElementById:el}, window:{addEventListener(k,fn){assert.equal(k,'resize'); resize=fn;}},
  setInterval(fn){assert.equal(pulse,null); pulse=fn; return 1;},
  clearInterval(id){assert.equal(id,1); pulse=null;}
}, {timeout:2000});
const click = id => {assert(!el(id).disabled); el(id).onclick();};
const change = (id,value) => {assert(!el(id).disabled); el(id)[id==='bc'?'value':'checked']=value; el(id).onchange();};
const csv = {};
for (const line of read('traces.csv').trim().split(/\r?\n/).slice(1)) {
  const [name,...fields]=line.split(',');
  (csv[name]??=[]).push(fields.map(Number));
}
const refs={chain:'cut', cut:'chain', feedback:'chain', inhibit:'chain', paired_on:'paired_off', paired_off:'paired_on'};
assert.deepEqual(Object.keys(csv).sort(),Object.keys(refs).sort());
let compared=0;
function checkDrawing(type, expected, limit) {
  const trace=el('trace'), svg=trace.innerHTML;
  assert(!/NaN|undefined|Infinity/.test(svg));
  const points=svg.match(new RegExp(`<polyline id='wave-${type}' points='([^']+)'`))[1].split(' ');
  assert.equal(points.length,32);
  const width=trace.clientWidth, left=width<470?29:42;
  const x=t=>left+(t+0.5)*(width-2*left)/32;
  const raster=Array(32).fill(0);
  for(const [,tag,time,cell,px,py] of svg.matchAll(/data-fire='(now|ref):(\d+):(\d+)' d='M([\d.]+) (\d+)v\d+'/g)) {
    if(tag!==type) continue;
    assert.equal(+px,x(+time));
    assert.equal(+py,54+25*cell+(type==='now'?-9:5));
    assert.equal(raster[time] & (1<<cell),0);
    raster[time]|=1<<cell;
  }
  for(const [t,,mask,,q] of expected) {
    const [px,py]=points[t].split(',').map(Number);
    assert.equal(px,x(t));
    assert(Math.abs((337-py)*limit/96-q)<1e-7, `Wrong P at ${type} ${t}`);
    assert.equal(raster[t],mask, `Wrong spikes at ${type} ${t}`);
    compared++;
  }
}
for(const [key, ref] of Object.entries(refs)) {
  click(key.startsWith('paired')?'paired':key);
  if(key==='paired_off') change('learn',false);
  for(const [actual,expected] of [[ui.rows,csv[key]],[ui.control,csv[ref]]]) {
    assert.equal(expected.length,32);
    assert.equal(actual.length,32);
    for(const r of actual) assert.deepEqual([r.t,r.stim,r.spikes,r.population,r.wave_q,...r.v,r.w_bc_q],expected[r.t],`${key} t=${r.t}`);
  }
  const limit=16*Math.ceil(Math.max(64,...csv[key].concat(csv[ref]).map(r=>r[4]))/16);
  for(const width of [800,298]) {
    el('trace').clientWidth=width;
    resize();
    checkDrawing('now',csv[key],limit);
    checkDrawing('ref',csv[ref],limit);
  }
}
console.log(`CSV + JS PASS: 6 x 32 ticks, all inputs, outputs, voltages and weights. SVG PASS: ${compared} waveform/raster samples at 800 and 298 px.`);
const firedE=()=>Array.from(ui.rows).filter(r=>r.spikes&16).map(r=>r.t);
click('chain'); click('once');
assert.deepEqual(firedE(),[4]);
click('cut'); assert.deepEqual(firedE(),[]);
change('bc','16'); assert.deepEqual(firedE(),[4]);
change('fb',true); assert.deepEqual(firedE(),[4,8,12,16,20,24,28]);
change('fb',false); change('inh',true); assert.equal(ui.rows[2].v[2],8);
assert.deepEqual(firedE(),[]);
click('chain'); click('empty'); assert(ui.rows.every(r=>!r.wave_q));
el('time').value='7'; el('time').oninput(); click('inject'); assert.deepEqual(firedE(),[11]);
assert.equal(ui.control[7].stim,1);
click('inject'); assert(ui.rows.every(r=>!r.wave_q));
click('triple'); click('reset'); assert.equal(ui.pos,0);
click('step'); assert.equal(ui.pos,1); click('play'); pulse(); assert.equal(ui.pos,2);
click('play'); assert.equal(pulse,null);
el('trace').onclick({clientX:298}); assert.equal(ui.pos,31); assert(el('step').disabled);
click('play'); assert.equal(ui.pos,0); for(let i=0;i<31;i++) pulse();
assert.equal(pulse,null); assert.equal(ui.pos,31);
click('paired'); assert.deepEqual(firedE(),[4,14,24]);
change('learn',false); assert.deepEqual(firedE(),[4,14]);
console.log('UI logic PASS: rewire, restore, inhibit, train, inject, clear, step, seek, pause, replay. No browser rendering tested.');
