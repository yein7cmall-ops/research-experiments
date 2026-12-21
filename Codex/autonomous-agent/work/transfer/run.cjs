'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {paired}=require('../experiment/run.cjs');
function rng(seed){let s=seed>>>0;return ()=>{s=(s+0x6d2b79f5)>>>0;let t=Math.imul(s^(s>>>15),s|1);t^=t+Math.imul(t^(t>>>7),t|61);return ((t^(t>>>14))>>>0)/2**32;};}
const ops=['+','-','*'],pairs=[[0,1,2,3],[0,2,1,3],[0,3,1,2]];
const apply=(op,x,y)=>op==='+'?x+y:op==='-'?x-y:x*y;
const direction=n=>n>=0?1:-1;
const leaf=(op,i,j)=>({op,i,j});
const tree=(a,b,op)=>({a,b,op});
const code=e=>e.a?'('+code(e.a)+')'+e.op+'('+code(e.b)+')':'x'+e.i+e.op+'x'+e.j;
const evaluate=(e,x)=>e.a?apply(e.op,evaluate(e.a,x),evaluate(e.b,x)):apply(e.op,x[e.i],x[e.j]);
const pred=(p,x)=>p.sign*direction(evaluate(p.expr,x));
const misses=(p,rows)=>rows.reduce((n,r)=>n+ +(pred(p,r.x)!==r.y),0);
function fit(expr,train){
  const n=misses({expr,sign:1},train);
  return {expr,sign:n>train.length/2?-1:1,fit:Math.min(n,train.length-n)};
}
function select(pool,train,valid){
  const frozen=pool.map(e=>fit(e,train));
  const scored=frozen.map(p=>({...p,valid:misses(p,valid)})).sort((p,q)=>p.valid-q.valid||p.fit-q.fit);
  return {best:scored[0],log:scored.map(p=>[code(p.expr),p.sign,p.fit,p.valid])};
}
function obs(type,r){
  const s=r()<.5?-1:1,b=(r()*2-1)*5;
  const x=type===0?[b+s,b-s]:[s+b,s-b];
  return {s,x:x.map(v=>v+(r()*2-1)*.2)};
}
function trialRow(type,r){
  const a=obs(type[0],r),b=type.length===2?obs(type[1],r):null;
  const x=b?a.x.concat(b.x):a.x;
  // 只有模拟器持有正确方向。记录里用随机正式动作的成败反推二元目标。
  const target=b?a.s*b.s:a.s,action=r()<.5?-1:1,ok=action===target;
  return {x,y:ok?action:-action,failed:!ok};
}
function shuffle(pool,r){
  const a=pool.slice();
  for(let i=a.length-1;i>0;i--){const j=Math.floor((i+1)*r());[a[i],a[j]]=[a[j],a[i]];}
  return a;
}
const universe=pairs.flatMap(([a,b,c,d])=>ops.flatMap(u=>ops.flatMap(v=>
  ops.map(w=>tree(leaf(u,a,b),leaf(v,c,d),w)))));
const flat=Array.from({length:4},(_,i)=>Array.from({length:i},(_,j)=>ops.map(op=>leaf(op,j,i)))).flat(2);
assert.equal(universe.length,81);assert.equal(flat.length,18);
function preferred(op1,op2){
  return ops.map(w=>tree(leaf(op1,0,1),leaf(op2,2,3),w));
}
function blend(first,pool){
  const seen=new Set(first.map(code));
  return [...first,...pool.filter(e=>!seen.has(code(e)))].slice(0,9);
}
function corr(train,i,j){
  const mean=k=>train.reduce((s,v)=>s+v.x[k],0)/train.length;
  const a=mean(i),b=mean(j);
  const c=train.reduce((s,v)=>s+(v.x[i]-a)*(v.x[j]-b),0);
  return c>0?'-':'+';
}
const methods=['reuse','paired','scratch','wrong','covariance','full','flat'];
function one(seed){
  const r=rng(Math.imul(973921,seed)),types=[+(r()<.5),+(r()<.5)];
  const source=types.map(k=>{
    const data=Array.from({length:160},()=>trialRow([k],r));
    const fit=select(ops.map(op=>leaf(op,0,1)),data.slice(0,96),data.slice(96));
    return {op:fit.best.expr.op,history:fit.log,collectionMiss:data.filter(v=>v.failed).length};
  });
  const parent=source.map(p=>p.op),wrong=parent.map(o=>o==='-'?'+':'-');
  const randomOrder=shuffle(universe,r),pairedOrder=randomOrder.filter(t=>t.a.j===1);
  const flatOrder=shuffle(flat,r).slice(0,9);
  const row={seed,source,types};
  for(const state of ['same','changed']){
    const rt=rng(Math.imul(844243,seed)+55127),now=state==='same'?types:types.map(k=>1-k);
    const rows=Array.from({length:640},()=>trialRow(now,rt));
    const train=rows.slice(0,64),valid=rows.slice(64,128),test=rows.slice(128);
    const cov=[corr(train,0,1),corr(train,2,3)];
    const pool={reuse:blend(preferred(...parent),randomOrder),paired:pairedOrder.slice(0,9),
      scratch:randomOrder.slice(0,9),wrong:blend(preferred(...wrong),randomOrder),
      covariance:blend(preferred(...cov),randomOrder),full:randomOrder,flat:flatOrder};
    const dst=row[state]={collectionMiss:rows.slice(0,128).filter(v=>v.failed).length,models:{}};
    for(const key of methods){
      const library=pool[key];
      assert.equal(library.length,key==='full'?81:9);assert.equal(new Set(library.map(code)).size,library.length);
      const {best,log}=select(library,train,valid);
      const miss=misses(best,test);
      dst.models[key]={expr:code(best.expr),sign:best.sign,fit:best.fit,validation:best.valid,
        miss,error:miss/test.length,reads:4*test.length,selectedPrior:key==='reuse'&&library.indexOf(best.expr)<3,
        shortlist:key==='full'&&seed!==501?undefined:log};
    }
  }
  return row;
}
const runs=Array.from({length:128},(_,i)=>one(501+i));
const result={start:501,count:runs.length,train:64,valid:64,test:512,sourceTasks:runs.length*2,
  sourceExact:runs.flatMap(r=>r.source).filter(p=>p.history[0][2]+p.history[0][3]===0).length};
for(const s of ['same','changed']){
  const part=result[s]={scores:{},paired:{}};
  for(const m of methods){
    const a=runs.map(r=>r[s].models[m]),total=a.reduce((z,v)=>z+v.miss,0);
    part.scores[m]={miss:total,error:total/(runs.length*512),perfect:a.filter(v=>v.miss===0).length,
      retained:a.filter(v=>v.selectedPrior).length,proposals:m==='full'?81:9};
    if(m!=='reuse')part.paired['reuse-'+m]=paired(runs.map(r=>r[s].models.reuse.error-r[s].models[m].error));
  }
}
for(const [name,v] of Object.entries({summary:result,seeds:runs})){
  fs.writeFileSync(path.join(__dirname,name+'.json'),JSON.stringify(v)+'\n');
}
console.log(JSON.stringify(result,null,2));
