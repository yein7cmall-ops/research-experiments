// Distinguish lack of evidence, a repeatable reversal, and irreducible conflict.
// A generic inconsistency before D opens can justify paying for D. With all sensors,
// never resolve a contradiction by silently relabeling a lone observation.
const CheckInquiry=((I,C)=>{
 'use strict';
 const ms=C.times(true);
 function create(){return {net:I.create(),suspect:null,contradictions:0,newFeature:false,unstable:false,memories:[],resets:0};}
 function matching(n){const a=[];for(let i=1;i<1<<n.width;i++)if(Math.abs(n.w[i])===n.n)a.push(i);return a;}
 function report(s,x){
  const n=s.net,consistent=matching(n);
  if(s.unstable||s.suspect||s.newFeature||n.n<n.width+1||consistent.length!==1)return {p:.5,latency:[ms[14],ms[14]]};
  return I.predict(n,x);
 }
 function open(s){s.newFeature=false;s.suspect=null;I.senseMore(s.net);}
 function revise(s){s.memories.push({w:s.net.w.slice(),n:s.net.n,width:s.net.width});if(s.memories.length>8)s.memories.shift();s.resets++;
  const n=I.create();if(s.net.width===4)I.senseMore(n);n.all=s.net.all;s.net=n;s.suspect=null;
 }
 function learn(s,x,y,{locked=false}={}){
  let n=s.net;const old=report(s,x);
  if(s.suspect){const prev=s.suspect;
   // Use a second, distinct predicted case for the reversal test.
   const oldSign=Number(I.feature(x,prev.id)*prev.sign>0);
   if(x!==prev.x&&y!==oldSign&&!locked){
    revise(s);n=s.net;I.learn(n,prev.x,prev.y,{noRevise:true});
   }else if(x!==prev.x){s.suspect=null;if(n.width===3)s.newFeature=true;else s.unstable=true;}
   else return;
  }else if(Math.abs(old.p-y)>.8){
   const id=matching(n)[0];s.suspect={x,y,id,sign:Math.sign(n.w[id])};s.contradictions++;return;
  }
  I.learn(n,x,y,{noRevise:true});
  if(n.n>=4&&matching(n).length===0){if(n.width===3)s.newFeature=true;else s.unstable=true;}
 }
 function choose(s,view,deny=false){
  const n=s.net,size=1<<n.width,consistent=matching(n),levels=[];
  for(let x=0;x<size;x++){
   let total=0;
   for(const i of consistent)total+=Math.sign(n.w[i])*I.feature(x,i);
   const gain=consistent.length-Math.abs(total);
   const cost=Math.min(n.visits[x],4);
   // Split indistinguishable features; if credibility is shaky demand an independent check.
   const a=10+Math.min(16,4*gain)+(cost?0:3)-cost+(s.suspect&&s.suspect.x!==x?8:0);
   levels.push(Math.min(40,a));
  }
  if(s.newFeature&&!deny&&view.remaining>=4&&n.width===3)levels.push(40);
  const latency=levels.map(i=>ms[i]);let j=0;for(let k=1;k<latency.length;k++)if(latency[k]<latency[j])j=k;
  return {x:j===size?null:j,latency,levels};
 }
 return {create,report,open,learn,choose};
})(typeof module==='undefined'?Scientist:require('./scientist'),typeof module==='undefined'?Circuit:require('../neuro/circuit.js'));
if(typeof module!=='undefined')module.exports=CheckInquiry;
