// One plastic network, not model voting. A feature cell's signed weight is its
// consistency with local feedback. Paired products form a fixed parity basis.
const Scientist=((C)=>{
 'use strict';
 const times=C.times(true),clip=(x,a,b)=>Math.min(b,Math.max(a,x));
 const feature=(x,i)=>{let a=1;for(let k=1;k<=8;k*=2)if((i&k)&&(x&k))a=-a;return a;};
 function create(){return {width:3,w:Array(16).fill(0),visits:Array(16).fill(0),last:Array(16).fill(-1),n:0,bad:0,opaque:false,conflicts:0,epochs:0,all:0,next:0,knownD:false};}
 function votesafe(s){
  // In a deterministic run, a second exact feature with equal weight indicates aliasing.
  let hit=0,other=0,id=0;
  for(let i=1;i<(1<<s.width);i++){
   const v=Math.abs(s.w[i]);if(v>hit){other=hit;hit=v;id=i;}else if(v>other)other=v;
  }
  return {id,hit,other,certain:s.n>=4&&hit===s.n&&other<hit&&!s.opaque};
 }
 function predict(s,x){
  const m=votesafe(s);let a=0;
  if(m.certain)a=Math.sign(s.w[m.id])*feature(x,m.id)*11;
  else if(!s.opaque&&s.last[x]>=0&&s.visits[x]>=2)a=6*(2*s.last[x]-1);
  const latency=[times[14-a],times[14+a]];
  return {p:C.decode(latency),latency,confident:m.certain};
 }
 function reset(s){s.w.fill(0);s.visits.fill(0);s.last.fill(-1);s.n=0;s.bad=0;s.opaque=false;s.epochs++;}
 function senseMore(s){if(s.width!==3)throw Error('already open');reset(s);s.width=4;s.knownD=true;}
 function learn(s,x,y,opts={}){
  if(!Number.isInteger(x)||x<0||x>=1<<s.width||![0,1].includes(y))throw Error('inaccessible');
  const before=predict(s,x);const wrong=Math.abs(y-before.p)>.8;
  if(!opts.freeze){
    if(s.last[x]!==-1&&s.last[x]!==y){s.conflicts++;s.opaque=true;}
    if(wrong&&!opts.noRevise){reset(s);}
    if(s.opaque)s.bad++;
    for(let i=1;i<(1<<s.width);i++)s.w[i]+=feature(x,i)*(2*y-1);
    s.visits[x]++;s.last[x]=y;s.n++;
  }
  s.all++;s.next=(x+1)%(1<<s.width);return before;
 }
 function decision(s,views,opts={}){
  if(s.width!==views.visible||views.remaining<1)throw Error('budget or width');
  // A contradiction can pay for a new sensor. This is an engineered test opportunity,
  // not discovery of a new physical sensor or proof a hidden factor exists.
  const size=1<<s.width;
  const add=s.width===3&&views.remaining>=5&&!opts.blind;
  const strengths=[];
  for(let x=0;x<size;x++){
   let evidence=0;
   // Inhibition of co-varying feature cells: stimulate a query if the sign of
   // the most active synaptic current can be tested in a novel direction.
   for(let i=1;i<size;i++)if(s.n&&Math.abs(s.w[i])===s.n)evidence+=Math.sign(s.w[i])*feature(x,i);
   const novelty=s.visits[x]?0:8;
   const counter=opts.noQuery?0:Math.max(0,7-Math.abs(evidence));
   const v=14+novelty+counter-Math.min(9,s.visits[x]*2);
   strengths.push(clip(v,4,40));
  }
  if(add)strengths.push(s.opaque||s.conflicts>=2?38:4);
  const latency=strengths.map(x=>times[x]);let win=-1,t=241;
  for(let i=0;i<latency.length;i++){const k=(i+s.next)%latency.length;if(latency[k]<t){t=latency[k];win=k;}}
  if(win<0)throw Error('motor silent');return {action:win===size?'sensor':'observe',x:win===size?null:win,strengths,latency};
 }
 return {create,feature,predict,learn,decision,senseMore};
})(typeof module==='undefined'?Circuit:require('../neuro/circuit.js'));
if(typeof module!=='undefined')module.exports=Scientist;
