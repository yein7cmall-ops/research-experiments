'use strict';
const fs=require('node:fs'), p=require('node:path'), vm=require('node:vm'), assert=require('node:assert/strict');
const T=require('./trace'), L=require('./lab'), C=require('./circuit');
const src=fs.readFileSync(p.join(__dirname,'neuro.html'),'utf8');
assert.doesNotMatch(src,/\b(XMLHttpRequest|fetch|WebSocket|localStorage)\b|<iframe|https?:\/\//i);
const [markup,script]=src.split('<script>'),elements=new Map();
for(const [,id] of markup.matchAll(/\bid="([^"]*)"/g)){
  assert(!elements.has(id));elements.set(id,{setAttribute(k,v){this[k]=v;},checked:false,value:'',textContent:'',innerHTML:''});
}
const $=id=>{assert(elements.has(id),id);return elements.get(id);};
const ctx=vm.createContext({document:{getElementById:$}});
vm.runInContext(script.split('</script>')[0],ctx,{timeout:5000});
const get=x=>JSON.parse(vm.runInContext(`JSON.stringify(${x})`,ctx));
const click=id=>{assert(!$(id).disabled,id);$(id).onclick();};
const change=(id,value)=>{if(typeof value==='boolean')$(id).checked=value;else $(id).value=String(value);$(id).onchange();};
function verify(){
  const [o,t,cut,agency,k,cursor]=get('[twin.o,tick,$("cut").checked,+$("recipient").value,choice,cursor]');
  const original=L.run(o),v=L.crossover(original,t-1,cut);
  assert.equal($('detail').hidden,!T.exact(v));
  if(T.exact(v)){
    const expected=v.matrix.slice(agency*2,agency*2+2);
    assert.deepEqual(get('paths.map(x=>[x.revisit.p,x.revisit.at,x.later.map(r=>r.j)])'),expected.map(m=>[m.p,m.at,m.later]));
    assert.equal($('k'+k)['aria-pressed'],'true');
  }
  const r=original.rows[cursor-1];
  const paths=[...$('curve').innerHTML.matchAll(/polyline points="([^"]+)"/g)].map(m=>m[1].split(' '));
  assert.equal(paths.length,2);
  const vs=r.read.drive.map(d=>C.curve(!!(o.code&4),d)),limit=Math.max(...vs.map(x=>x.length-1));
  const lo=o.code&4?-70:0,hi=Math.max(o.code&4?0:10,...vs.flat());
  paths.forEach((pairs,i)=>{
    assert.equal(pairs.length,vs[i].length);
    pairs.forEach((s,j)=>{const [x,y]=s.split(',').map(Number);assert(Math.abs(x-(35+342*j/limit))<.006&&Math.abs(y-(14+126*(hi-vs[i][j])/(hi-lo)))<.006);});
  });
  assert(!/undefined|NaN|Infinity/.test($('comparison').innerHTML));
}
verify();assert.match($('donors').innerHTML,/11\.5%/);assert.match($('donors').innerHTML,/97\.4%/);
assert.match($('verdict').textContent,/128/);assert.match($('tie').textContent,/唯一/);assert.match($('audit').innerHTML,/492/);
change('recipient',1);verify();assert.match($('tie').textContent,/并列/);
change('cut',true);verify();assert.match($('verdict').textContent,/完全相同/);
click('k0');assert($('prev').disabled);click('next');click('prev');click('k5');assert($('next').disabled);
click('different');assert.equal(get('tick'),158);verify();click('same');verify();assert.match($('verdict').textContent,/完全相同/);
change('tick',73);verify();change('tick',367);assert.equal(get('tick'),73);assert($('warning').textContent);
change('seed',0);assert.equal(get('twin.o.seed'),42);
const ref=L.run();let first=73;while(T.exact(L.crossover(ref,first-1)))first++;
change('tick',first);verify();assert(!$('empty').hidden);click('reset');verify();
for(const id of ['fork','join','again','end','sync']){click(id);verify();}
for(const mode of ['input','action','feedback','light','return','read','delay']){
  change('isolation',mode);assert($('isolateNote').textContent);verify();
}
$('slider').value='1';$('slider').oninput();verify();change('seed',9101);
for(let code=0;code<8;code++){
  for(const [j,id] of ['homeo','dendrite','hh'].entries())change(id,!!(code&(1<<j)));
  assert.equal(get('twin.o.code'),code);verify();
}
console.log('PASS: offline UI logic, exact voltage coordinates, matched/unmatched, return cut, tie, negative example, seven isolations, all eight configurations. Not a browser render.');
// Sensitivity check after the protocol: exclude first divergences involving any tied winner.
let affected=0,withoutTie=0,seeds=0;
const study=require('./revisit_results.json');
for(const {seed,examples} of study.records){
  const run=L.run({seed});let any=false;
  for(const t of examples){
    const s=T.stream(run,t),cut=T.stream(run,t,true);
    assert(s.match&&s.trial.useful&&cut.match&&cut.trial.diffs.every(n=>n===-1));affected++;
    if(s.paths.every((x,k)=>!T.tied(x.later[s.trial.diffs[k>>1]]))){withoutTie++;any=true;}
  }
  seeds+=Number(any);
}
assert.equal(affected,study.totals.changed);console.log({affected,withoutTie,seeds});
