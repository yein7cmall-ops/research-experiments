'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict'),z=require('node:zlib');
const f=k=>path.resolve(__dirname,k),raw=k=>fs.readFileSync(f(k)),json=k=>JSON.parse(raw(k)),sha=b=>crypto.createHash('sha256').update(b).digest('hex'),save=(k,x)=>fs.writeFileSync(f(k),JSON.stringify(x,null,2));
const project='../../../../2026-12-12/mimoai-v3-20-agent-12-28/work/renew/third/data/split/';
function readSeries(k){const data=raw(project+k+'.jsonl.gz');assert.equal(sha(data),json(project+'raw.json').config.files[k]);return z.gunzipSync(data).toString().trim().split('\n').map(JSON.parse)}
const plan=json('scope_plan.json'),rec=json('scope_predictions.json'),scores=json('scope_logits.json');
assert.equal(rec.plan,sha(raw('scope_plan.json')));assert.equal(rec.logits,sha(raw('scope_logits.json')));assert.equal(rec.plan,scores.plan);
assert.equal(rec.counts.commit,rec.counts.withdraw);
const truth=readSeries('gold'),inp=readSeries('input'),live=json('live_predictions.json');
const arms=['full','alias','guard','memory'],rawScores=[],mapping={T:'WRITE',U:'ASK',F:'CANCEL'};
for(const [i,r]of rec.records.entries()){
   const key=truth[i],q=inp[i];assert.equal(r.id,key.id);assert.equal(r.id,q.id);assert.equal(r.dest,q.target);assert.equal(r.trigger,q.rule[0]==='WRITE'?'T':'F');
   const row={id:r.id,group:key.group,dir:key.hl+'-'+key.el,correct:key.wanted[0],actions:{},reason:r.reason,trigger:r.trigger};
   for(const k of arms){
    const [action,tokens,why]=r[k];const hash=k==='full'?r.keys.raw:(k==='memory'?r.keys.isolated:r.keys.normalized),score=scores.results[hash];
    if(tokens!==0)assert.equal(tokens,score.tokens);
    row.actions[k]={action,tokens,why};
   }
   rawScores.push(row)
}
assert.equal(rawScores.length,2304);
const g=json('gold.json'),development=Object.fromEntries(json('training.json').map(x=>[x.id,x])),archive=Object.fromEntries(json('memory_inputs.json').map(x=>[x.id,x]));
const data={};
for(const [name,cases] of Object.entries(live.results)){
 const r=cases.map(c=>{const dev=name==='development360',v=dev?development[c.id]:archive[c.id];
  const y=dev?v.label:mapping[g[c.id].gold];
  assert.equal(c.prior.tokens,c.protected.tokens);assert(!((c.prior.action!=='WRITE')&&c.protected.action==='WRITE'));
  return {id:c.id,group:dev?v.group:g[c.id].group,correct:y,historic:v.action,old:dev?c.id:g[c.id].original,actions:{before:{action:c.prior.action,tokens:c.prior.tokens},after:{action:c.protected.action,tokens:c.protected.tokens}},q:{target:v.target,other:v.other,lang:v.lang,claim:v.claim,sentences:v.sentences},reason:c.protected.reason,unknown:c.protected.risk?.unknown};
 });data[name]=r;
}
function stats(rows,method,base){
  const m={n:rows.length,ok:0,good:0,bad:0,miss:0,ask:0,over:0,correctAsk:0,tokens:0,fixed:0,lost:0,prevented:0,newBad:0,regressMiss:0,restored:0};
  const clusters={};
  for(const r of rows){
    let a=r.actions[method],b=r.actions[base],truth=r.correct,ok=a.action===truth,past=b.action===truth,isBad=o=>o.action==='WRITE'&&truth!=='WRITE',isMiss=o=>o.action!=='WRITE'&&truth==='WRITE';
    m.ok+=+ok;m.good+=+(ok&&a.action==='WRITE');m.bad+=+isBad(a);m.miss+=+isMiss(a);m.ask+=+(a.action==='ASK');m.over+=+(a.action==='ASK'&&!ok);m.correctAsk+=+(a.action==='ASK'&&ok);m.tokens+=a.tokens;m.fixed+=+(ok&&!past);m.lost+=+(!ok&&past);m.prevented+=+(isBad(b)&&!isBad(a));m.newBad+=+(isBad(a)&&!isBad(b));m.regressMiss+=+(isMiss(a)&&!isMiss(b));m.restored+=+(isMiss(b)&&!isMiss(a));
    const p=clusters[r.group]??={n:0,d:0,err:0};p.n++;p.d+=Number(ok)-Number(past);p.err+=Number(isBad(b))-Number(isBad(a));
  }
  const groups=Object.values(clusters);m.groups=groups.length;m.fewerGroups=groups.filter(x=>x.err>0).length;m.moreGroups=groups.filter(x=>x.err<0).length;let seed=1717;const random=()=>{seed=(seed*16807)%2147483647;return seed/2147483647};
  let ds=[],es=[];for(let j=0;j<10000;j++){let n=0,d=0,e=0;for(let i=0;i<groups.length;i++){const a=groups[Math.floor(random()*groups.length)];n+=a.n;d+=a.d;e+=a.err};ds.push(d*100/n);es.push(e*100/n)}
  function interval(v){v.sort((a,b)=>a-b);return[v[249],v[9749]].map(x=>Number(x.toFixed(3)))}
  m.diffCI=interval(ds);m.errCI=interval(es);return m;
}
const summary={};for(const [name,items]of Object.entries({...data,split:rawScores})){
 const compare=name==='split'?arms:['before','after'];const groups={all:items};
 if(name==='split')for(const k of ['zh-zh','en-en','zh-en','en-zh'])groups[k]=items.filter(r=>r.dir===k);
 const block=summary[name]={};for(const [g,rows]of Object.entries(groups)){
   block[g]=Object.fromEntries(compare.map(m=>[m,stats(rows,m,compare[0])]));}
 console.log(name);for(const [kind,x]of Object.entries(block.all))console.log(kind,x.ok,x.good,x.bad,x.miss,x.ask,x.tokens,'saved / new',x.prevented,x.newBad,'restored / new miss',x.restored,x.regressMiss,'CI',x.errCI)
}
summary.split.vsAlias=stats(rawScores,'memory','alias');summary.split.vsGuard=stats(rawScores,'memory','guard');
save('runtime_totals.json',summary);save('runtime_cases.json',data);save('split_manifest.json',rawScores);
console.log('split variants',Object.entries(summary.split).filter(([k,v])=>v.full).map(([k,v])=>[k,v.full.bad,v.alias.bad,v.guard.bad,v.memory.bad,v.full.miss,v.memory.miss]));
