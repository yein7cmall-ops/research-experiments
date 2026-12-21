'use strict';
const crypto=require('node:crypto'),path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
const {create}=require('./learner.cjs'),{execute}=require('./run.cjs'),{paired}=require('../experiment/run.cjs');
const N=3072,methods=['zero','always','once','retry'];
function rng(seed,id){
  let s=crypto.createHash('sha256').update('cost-stop/'+seed+'/'+id).digest().readUInt32BE(0);
  return ()=>{s=(s+0x6d2b79f5)>>>0;let t=Math.imul(s^(s>>>15),s|1);t^=t+Math.imul(t^(t>>>7),t|61);return ((t^(t>>>14))>>>0)/2**32;};
}
function strategy(mode){
  let agent=create({mode:'half'}),wait=0,excess=0;
  return {step({read,attempt}){
    if(mode==='zero'||wait>0){
      if(wait>0)wait--;attempt(1);
      return {action:1,state:'pause',stop:false};
    }
    let paid=0,observed;
    const out=agent.step({read:j=>{paid++;return read(j);},attempt:a=>{observed=attempt(a);return observed;}});
    const label=observed?out.action:-out.action;
    excess+=(+!observed)- +(label!==1)+.07*paid;
    let stop=false;
    if(mode!=='always'&&excess>=48){
      assert(excess<=50.12000001);
      stop=true;wait=mode==='once'?Infinity:384;
      excess=0;agent=create({mode:'half'});
    }
    return {...out,stop};
  }};
}
const schedules={cycle48:[48,48,true],cycle96:[96,96,true],cycle192:[192,192,true],
  fresh48:[48,48,false],fresh96:[96,96,false],fresh192:[192,192,false],
  fastSlow:[48,192,false],slowFast:[192,48,false]};
function trial(seed){
  const r=rng(seed,'inputs'),f=rng(seed,'report'),g=rng(seed,'gain'),u=rng(seed,'targets');
  const gains=Array.from({length:8},()=>2**(Math.floor(g()*5)-2));
  const symbols=Array.from({length:N},()=>{
    const b=[],x=[];
    for(let j=0;j<8;j++){
      const a=r()<.5?1:-1,c=r()<.5?1:-1;b.push(a,c);
      x.push(gains[j]*(a+c+.4*(r()-.5)),gains[j]*(a-c+.4*(r()-.5)));
    }
    return {x,b,flip:f()<.01};
  });
  const rules=[];
  for(let i=0;i<N/48;i++){
    let mask;
    do{
      mask=0;const ids=[0,1,2,3,4,5,6,7];
      for(let j=0;j<[2,4,3,3][i%4];j++){
        const k=ids.splice(Math.floor(u()*ids.length),1)[0];mask|=1<<(2*k+ +(u()<.5));
      }
    }while(rules.includes(mask));rules.push(mask);
  }
  const row={seed};
  for(const [id,[first,last,repeat]] of Object.entries(schedules)){
    const group=row[id]={},models={};
    for(const key of methods){
      models[key]=strategy(key);group[key]={miss:[0,0],reads:[0,0],pauses:0,stops:[],learning:0};
    }
    for(let t=0;t<N;t++){
      const p=+(t>=N/2),j=p?N/(2*first)+Math.floor((t-N/2)/last):Math.floor(t/first);
      const mask=rules[repeat?j%4:j],a=symbols[t];
      let y=1;for(let i=0;i<16;i++)if(mask&(1<<i))y*=a.b[i];
      for(const m of methods){
        const z=group[m],o=execute(models[m],{x:a.x,y,flip:a.flip});
        z.miss[p]+=o.miss;z.reads[p]+=o.reads;z.pauses+=+(o.state==='pause');
        z.learning+=+(o.state==='learning');if(o.stop)z.stops.push(t+1);
        if(o.state==='pause')assert(o.reads===0);
      }
    }
    for(const m of methods){
      const z=group[m];z.halves=z.miss.map((n,j)=>(n+.07*z.reads[j])/(N/2));z.loss=(z.halves[0]+z.halves[1])/2;
    }
    assert(group.once.stops.length<=1&&group.zero.pauses===N);
    for(const [i,t] of group.retry.stops.entries())if(i)assert(t-group.retry.stops[i-1]>384);
  }
  return row;
}
const mean=x=>x.reduce((a,b)=>a+b,0)/x.length;
function run(){
  const rows=Array.from({length:128},(_,i)=>trial(4401+i)),summary={};
  for(const id of Object.keys(schedules)){
    const scores={},cmp={};
    for(const m of methods){
      const z=rows.map(r=>r[id][m]);scores[m]={loss:mean(z.map(x=>x.loss)),first:mean(z.map(x=>x.halves[0])),
        last:mean(z.map(x=>x.halves[1])),paused:mean(z.map(x=>x.pauses)),stopped:z.filter(x=>x.stops.length).length};
    }
    for(const [a,b] of [['once','always'],['retry','always'],['retry','once'],['retry','zero'],['once','zero']]){
      cmp[a+'-'+b]=paired(rows.map(r=>r[id][a].loss-r[id][b].loss));
    }
    summary[id]={scores,cmp};
  }
  fs.writeFileSync(path.join(__dirname,'budget.json'),JSON.stringify({N,summary,rows})+'\n');
  console.table(Object.fromEntries(Object.entries(summary).map(([k,v])=>[k,{...Object.fromEntries(methods.map(m=>[m,v.scores[m].loss])),stopped:v.scores.retry.stopped,late:v.scores.retry.last}])));
}
if(require.main===module)run();
module.exports={strategy,trial};
