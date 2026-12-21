'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const {score,sigmoid,features,softmax}=require('./rank.cjs');
const f=k=>path.resolve(__dirname,k),raw=k=>fs.readFileSync(f(k)),json=k=>JSON.parse(raw(k).toString().replace(/^\uFEFF/,'')),sha=b=>crypto.createHash('sha256').update(b).digest('hex'),save=(k,x)=>{const s=JSON.stringify(x,null,2);if(fs.existsSync(f(k)))assert.equal(s,raw(k).toString(),k);else fs.writeFileSync(f(k),s,{flag:'wx'})};
function pack(prefix,train){
 const dir='../round16/'+prefix,requests=json(dir+'requests.json'),arms=json(dir+'arms.json'),old=json(dir+'reviewed.json').decisions,inf=json(dir+'inference.json').results;
 const ref=train?Object.fromEntries(json(dir+'records.json').map(r=>[r.id,r])):null;
 return requests.map(([id,req])=>{
   const a=arms[id].full;assert.equal(a.e,req.sentences.map(v=>v.trim()).join(req.lang==='zh'?'':' '));
   const read=inf[a.key],p=softmax(read.scores);
   const full=p.tag==='F'?'CANCEL':p.tag==='U'||p.gap<.10?'ASK':'WRITE';
   const action=old[id].action;
   assert(action===full||(action==='ASK'&&full==='CANCEL'));
   const row={id,...req,scores:read.scores,tokens:read.tokens,hash:read.hash,action,full};
   if(train){
     const z=ref[id];assert.equal(z.answers.full.act,full);row.label=z.correct;row.group=z.group;
   }
   return row;
 });
}
function fit(rows,field){
 const names=Object.keys(rows[0].ft),n=rows.length,p=names.length;
 const mean=names.map(k=>rows.reduce((s,r)=>s+r.ft[k],0)/n);
 const scale=names.map((k,j)=>Math.max(.2,Math.sqrt(rows.reduce((s,r)=>s+(r.ft[k]-mean[j])**2,0)/n)));
 const x=rows.map(r=>names.map((k,j)=>(r.ft[k]-mean[j])/scale[j])),y=rows.map(r=>+r[field]);
 const w=Array(p).fill(0);let b=0;
 for(let t=0;t<520;t++){
   const grad=Array(p).fill(0);let g=0;
   for(let i=0;i<n;i++){
     const xi=x[i];let a=b;for(let j=0;j<p;j++)a+=xi[j]*w[j];
     const err=sigmoid(a)-y[i];g+=err;for(let j=0;j<p;j++)grad[j]+=err*xi[j];
   }
   b-=.22*g/n;for(let j=0;j<p;j++)w[j]-=.22*(grad[j]/n+.045*w[j]);
 }
 return {names,mean,scale,coeffs:w,intercept:b};
}
const original=fs.existsSync(f('training.json'))?json('training.json'):[...pack('',true),...pack('validation/',true)];
assert.equal(original.length,360);save('training.json',original);
const rows=original.map(r=>({...r,ft:features(r),wrong:r.action!==r.label,unknown:r.label==='ASK'}));
const blocks=Array.from(new Set(rows.map(x=>x.group))).sort((a,b)=>sha('outer/v1/'+a).localeCompare(sha('outer/v1/'+b)));
assert.equal(blocks.length,48);
for(let k=0;k<6;k++){
 const hold=new Set(blocks.filter((v,i)=>i%6===k)),training=rows.filter(x=>!hold.has(x.group)),u=fit(training,'unknown');
 for(const z of rows.filter(x=>hold.has(x.group)))z.pu=score(z.ft,u);
}
const metrics=[.35,.4,.45,.50,.55,.60,.65,.7,.75,.8,.85,.9,.95,.975,1.01].map(cutoff=>{
 let ok=0,gain=0,loss=0,saved=0,miss=0,changed=0;
 for(const x of rows){
  const action=x.pu>=cutoff?'ASK':x.action;
  if(action!==x.action){changed++;saved+=+(x.action==='WRITE'&&x.label!=='WRITE');miss+=+(x.action==='WRITE'&&x.label==='WRITE')}
  ok+=+(action===x.label);gain+=+(action===x.label&&x.wrong);loss+=+(action!==x.label&&!x.wrong);
 }
 return {cutoff,ok,gain,loss,saved,miss,changed};
});
const chosen=metrics.filter(x=>x.miss===0&&x.gain>=x.loss).sort((a,b)=>b.ok-a.ok||b.saved-a.saved||b.cutoff-a.cutoff)[0];
const model={version:1,risk:fit(rows,'wrong'),unknown:fit(rows,'unknown'),cutoff:chosen.cutoff,development:metrics};
save('risk.json',model);
console.log('Cross-fit calibration only. 360 decisions, 48 groups, 6 folds.',chosen);
if(!fs.existsSync(f('memory_inputs.json'))){
 const oldIds=json('source_index.json'),aliases=Object.fromEntries(Object.entries(oldIds).filter(([id])=>id[0]==='M').map(([a,q])=>[q.old,a]));
 const replay=pack('blind/',false).map(r=>({...r,id:aliases[r.id]}));
 assert.equal(new Set(replay.map(r=>r.id)).size,120);
 const sheet=json('unlabelled.json');
 for(const r of replay){assert.equal(r.claim,sheet[r.id].h);assert.equal(r.sentences.join(r.lang==='en'?' ':'').trim(),sheet[r.id].e)}
 save('memory_inputs.json',replay.sort((a,b)=>a.id.localeCompare(b.id)));
}
const manifest=Object.fromEntries(['rank.cjs','calibrate.cjs','training.json','risk.json','memory_inputs.json','commit.json','design.json','model_scores.json'].map(k=>[k,sha(raw(k))]));
save('calibration_lock.json',manifest);console.log('locked',sha(raw('calibration_lock.json')));
