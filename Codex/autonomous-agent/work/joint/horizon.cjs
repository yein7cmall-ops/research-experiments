'use strict';
// 等总时长的干预。固定同一条输入流、反馈噪声、每类项数的总步数和首个目标。
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const {create}=require('./learner.cjs'),{execute}=require('./run.cjs'),{paired}=require('../experiment/run.cjs');
const N=1536,widths=[48,96,192,384],ids=['return','fresh'],keys=['zero','recall','forget','pair','half'];
function random(seed,use){
  let s=crypto.createHash('sha256').update('equal-horizon-v1/'+use+'/'+seed).digest().readUInt32LE(0);
  return ()=>{s=(s+0x6d2b79f5)>>>0;let t=Math.imul(s^(s>>>15),s|1);t^=t+Math.imul(t^(t>>>7),t|61);return ((t^(t>>>14))>>>0)/2**32;};
}
function task(seed){
  const r=random(seed,'input'),u=random(seed,'target'),f=random(seed,'feedback'),library=[];
  for(let k=0;k<32;k++){
    let mask;
    do{
      const order=[0,1,2,3,4,5,6,7];mask=0;
      for(let j=0;j<[2,4,3,3][k%4];j++){
        const spot=order.splice(Math.floor(u()*order.length),1)[0];
        mask|=1<<(2*spot+ +(u()>.5));
      }
    }while(library.includes(mask));
    library.push(mask);
  }
  const inputs=Array.from({length:N},()=>{
    const x=[],b=[];
    for(let j=0;j<8;j++){
      const left=r()<.5?-1:1,right=r()<.5?-1:1;
      x.push(left+right+.4*(r()-.5),left-right+.4*(r()-.5));b.push(left,right);
    }
    return {x,b,flip:f()<.01};
  });
  const cases={};
  for(const id of ids)for(const d of widths){
    const tab=cases[id+d]={},agents={recall:create(),forget:create({memory:false}),pair:create({mode:'pair'}),half:create({mode:'half'})};
    for(const k of keys)tab[k]={miss:0,reads:0,study:0,after:0,afterMiss:0,afterReads:0};
    const sizes={};
    for(const [t,w] of inputs.entries()){
      const phase=Math.floor(t/d),m=library[id==='return'?phase%4:phase];
      let y=1,n=0;
      for(let j=0;j<16;j++)if(m&(1<<j)){y*=w.b[j];n++;}
      sizes[n]=(sizes[n]||0)+1;
      for(const k of keys){
        const z=tab[k],o=k==='zero'?{miss:+(y<0),reads:0}:execute(agents[k],{x:w.x,y,flip:w.flip});
        z.miss+=o.miss;z.reads+=o.reads;z.study+=+(o.state==='learning');
        if(t>=384){z.after++;z.afterMiss+=o.miss;z.afterReads+=o.reads;}
      }
    }
    assert.deepEqual(sizes,{2:384,3:768,4:384});
    for(const k of keys){
      const z=tab[k];z.loss=(z.miss+.07*z.reads)/N;z.late=(z.afterMiss+.07*z.afterReads)/z.after;
    }
    assert.equal(tab.recall.miss,tab.pair.miss);
  }
  assert.deepEqual(cases.return384,cases.fresh384);
  return {seed,library,cases};
}
function main(){
  const rows=Array.from({length:128},(_,i)=>task(4001+i)),summary={};
  const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
  for(const name of Object.keys(rows[0].cases)){
    const scores={},compare={};
    for(const k of keys){
      const z=rows.map(r=>r.cases[name][k]);
      scores[k]={error:mean(z.map(v=>v.miss/N)),meanReads:mean(z.map(v=>v.reads/N)),loss:mean(z.map(v=>v.loss)),
        late:mean(z.map(v=>v.late)),study:mean(z.map(v=>v.study))};
    }
    for(const k of ['zero','forget','half'])compare['recall-'+k]=paired(rows.map(r=>r.cases[name].recall.loss-r.cases[name][k].loss));
    summary[name]={scores,compare};
  }
  fs.writeFileSync(path.join(__dirname,'horizon.json'),JSON.stringify({N,widths,ids,summary,rows})+'\n');
  console.table(Object.fromEntries(Object.entries(summary).map(([k,v])=>[k,{...Object.fromEntries(keys.map(t=>[t,v.scores[t].loss])),late:v.scores.recall.late,learn:v.scores.recall.study}])));
}
if(require.main===module)main();
module.exports={task};
