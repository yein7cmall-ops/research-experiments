'use strict';
// 学习器只收到五个不带含义的测量编号、已付费读数和正式动作的成败。
const avg=a=>a.reduce((s,x)=>s+x,0)/a.length;
function fit(rows, f, code) {
  const v=[[],[]];
  for(const r of rows) v[r.label-1].push(f(r.x));
  const means=v.map(avg), sign=means[0]>=means[1]?1:-1;
  const min=v.map(a=>Math.min(...a)),max=v.map(a=>Math.max(...a));
  const gap=Math.abs(means[0]-means[1]);
  return {code,sign,mid:avg(means),gap,min,max,
    quality:gap/(1e-9+max[0]-min[0]+max[1]-min[1])};
}
const vote=(p,x)=>p.sign*(x-p.mid)>=0?1:2;
const overlap=(p,x)=>x>=Math.max(...p.min)&&x<=Math.min(...p.max);
function learn(train,valid) {
  const inputs=train[0].x.map((_,i)=>fit(train,x=>x[i],i)).sort((a,b)=>b.gap-a.gap);
  const a=inputs[0];
  // 类间分离度最高的二元算式胜出。只在拟合集上提出候选。
  const pool=[];
  for(const b of inputs.slice(1)) for(const op of ['-','+','*']){
    const calc=x=>combine(op,x[a.code],x[b.code]);
    const pair=fit(train,calc,[a.code,op,b.code]);
    pool.push({b,op,pair});
  }
  pool.sort((x,y)=>y.pair.quality-x.pair.quality);
  const {b,op,pair}=pool[0],c=inputs.find(p=>p!==a&&p!==b);
  // 另 400 个样本只校准区间。第三个单项的方向和门限也来自共同偏差样本。
  function calibrate(p,f) {
    const q=fit(valid,f,p.code);
    const sorted=[1,2].map(c=>train.concat(valid).filter(r=>r.label===c).map(r=>f(r.x)).sort((a,b)=>a-b));
    const inner=[Math.max(...sorted.map(v=>v[Math.floor(.05*v.length)])),Math.min(...sorted.map(v=>v[Math.floor(.95*v.length)]))];
    return {...p,min:p.min.map((x,i)=>Math.min(x,q.min[i])),max:p.max.map((x,i)=>Math.max(x,q.max[i])),inner};
  }
  return {a:calibrate(a,x=>x[a.code]),b:calibrate(b,x=>x[b.code]),op,
    pair:calibrate(pair,x=>combine(op,x[a.code],x[b.code])),c,
    proposals:pool.map(r=>[r.pair.code,r.pair.quality])};
}
function combine(op,x,y){return op==='-'?x-y:op==='+'?x+y:x*y;}
function policy(rule,mode,price){
  const {a,b,c,op,pair}=rule;
  const gains=[];
  let offered=0;
  return function step({read,attempt}){
    const x=read(a.code);
    let shot=vote(a,x),before=shot,third=false,eligible=false,paused=false,proposed=null;
    if(overlap(a,x)){
      const y=read(b.code),z=combine(op,x,y);
      shot=before=vote(pair,z);
      // 两个单读各自都有歧义，组合值又落在两个经验区间之间。
      const inside=(p,u)=>u>=p.inner[0]&&u<=p.inner[1];
      eligible=(mode==='wide'?overlap(b,y):inside(a,x)&&inside(b,y)) &&
        z>Math.min(...pair.max) && z<Math.max(...pair.min);
      if(eligible && mode!=='two'){
        offered++;
        paused=(mode==='verify'||mode==='log') && gains.length>=24 && avg(gains)<=price;
        if(!paused || offered%8===0){
          proposed=vote(c,read(c.code));third=true;
          if(mode!=='log')shot=proposed;
        }
      }
    }
    const bad=!attempt(shot),label=bad?3-shot:shot;
    if(third){
      gains.push(+(before!==label)- +(proposed!==label));
      if(gains.length>64)gains.shift();
    }
    return {shot,bad,before,eligible,third,paused,saved:shot!==before&&!bad,harmed:shot!==before&&bad};
  };
}
// 手写对照已知噪声宽度和类别位置，无权看到切换标签。
function known(three){
  return ({read,attempt})=>{
    const x=read(4);
    let shot=x>=.75?1:2,third=false,before=shot;
    if(x>=.41&&x<=1.09){
      const y=-read(0);
      shot=before=x+y>=1.5?1:2;
      if(three && x>=.49&&x<=1.01&&y>=.49&&y<=1.01&&x+y>1.08&&x+y<1.92){
        shot=read(3)>=.375?1:2;third=true;
      }
    }
    const bad=!attempt(shot);
    return {shot,bad,third,before,saved:shot!==before&&!bad,harmed:shot!==before&&bad};
  };
}
module.exports={policy,learn,known};
