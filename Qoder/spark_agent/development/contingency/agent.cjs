'use strict';
// One policy for all devices. No world object, type code, score, target or reward input.
// Features are fixed: two successive movements (0 means rest), and eight binary senses.
const {race}=require('../agency');
const assert=require('node:assert/strict');
const clamp=(x,a,b)=>Math.min(b,Math.max(a,x));
const list=(n,f)=>Array.from({length:n},(_,i)=>f(i));
const bit=(v,i)=>(v>>i)&1;
const row=()=>({n:0,w:Array(8).fill(0)});
function panel(){return {rows:list(25,row),seen:Array(256).fill(0),visits:0,gain:0,goal:null,cool:0};}
function birth(){return {t:0,panels:{},pending:null,last:null};}
// Same bounded local coactivation at all addresses: full motor trace (0..15),
// either of its two components (16..23), and an action-independent reference (24).
// Forget older samples only after a row fills, not according to test phase.
function learn(r,y){
  if(r.n===31){r.n=15;for(let i=0;i<8;i++)r.w[i]>>=1;}
  r.n++;for(let i=0;i<8;i++)r.w[i]+=bit(y,i);
}
function prob(r,i){return Math.floor((16*r.w[i]+8+(r.n+1)/2)/(r.n+1));}
function forecast(p,m,i,ablate=''){
  const base=prob(p.rows[24],i);
  if(ablate==='blind')return base;
  const both=p.rows[m];
  if(both.n && ablate!=='split')return prob(both,i);
  if(ablate==='joint')return base;
  const a=p.rows[16+(m>>2)],b=p.rows[20+(m&3)];
  if(!a.n&&!b.n)return 8;
  return clamp(prob(a,i)+prob(b,i)-base,0,16);
}
// A goal is two previously witnessed sensory literals, never yet observed together.
// The design supplies this grammar and an interest in attainable novelty, NOT the
// desired channels, values, particular sequence, or any task-specific comparator.
const satisfied=(goal,y)=>(y&goal.mask)===goal.bits;
function seen(p,mask,bits){for(let x=0;x<256;x++)if(p.seen[x]&&(x&mask)===bits)return true;return false;}
function invent(p,t,offset,ablate){
  if(p.visits<4||p.cool>0)return null;
  let best=null,top=19;
  const mx=list(16,m=>list(8,i=>forecast(p,m,i,ablate)));
  const base=p.rows[24];
  for(let k=0;k<16;k++){
    const v=mx[(k+offset)%16];
    for(let i=0;i<7;i++)for(let j=i+1;j<8;j++){
      const a=+(v[i]>=8),b=+(v[j]>=8),mask=(1<<i)|(1<<j),bits=(a<<i)|(b<<j);
      const min=Math.min(Math.abs(v[i]-8),Math.abs(v[j]-8));
      if(min<2 || !base.w[i] || !base.w[j] || base.w[i]===base.n || base.w[j]===base.n)continue;
      const score=16+2*min;
      if(score>top&&!seen(p,mask,bits)){top=score;best={mask,bits,born:t,tries:0,used:0};}
    }
  }
  return best;
}
function pursue(p,g,offset,ablate){
  const drive=list(16,m=>{
    let d=5;
    for(let i=0;i<8;i++)if(bit(g.mask,i)){
      const x=forecast(p,m,i,ablate);d+=bit(g.bits,i)?x:16-x;
    }
    return d-((g.used>>m&1)?8:0);
  });
  return race(drive,offset).j;
}
function choose(s,ports,random,ablate=''){
  assert(!s.pending,'outcome missing');
  for(const id of ports)if(!s.panels[id])s.panels[id]=panel();
  const currents=ports.map((id,j)=>{
    const p=s.panels[id];
    return 15+random.jitter[j]+(ablate==='flat'?0:Math.trunc(p.gain/8))+
           (p.goal?9:0)+(p.visits<8?4:0)-(s.last===id?2:0);
  });
  const slot=random.roam?random.slot:race(currents,random.tie).j;
  const id=ports[slot],p=s.panels[id];
  if(!p.goal&&ablate!=='noGoal')p.goal=invent(p,s.t,random.offset,ablate);
  const g=p.goal;
  // A fresh motor draw is independent of the apparatus. Its counterfactual
  // alternatives are not executed, labelled or delivered to the controller.
  const move=g?pursue(p,g,random.offset,ablate):random.motor;
  const pred=list(8,i=>forecast(p,move,i,ablate));
  const event={t:s.t,id,move,pred,goal:g?{...g}:null,currents};
  s.pending=event;
  return structuredClone(event);
}
function observe(s,y,ablate=''){
  assert(s.pending && Number.isInteger(y)&&y>=0&&y<=255,'need one actual observation');
  const {id,move,pred}=s.pending,p=s.panels[id];
  let advantage=0;
  for(let i=0;i<8;i++){
    const target=16*bit(y,i),prior=prob(p.rows[24],i);
    advantage+=(prior-target)**2-(pred[i]-target)**2;
  }
  // Prequential prediction gain is an engineered internal drive, not external praise.
  // Only voluntary random motor probes train this estimate (no planner selection bias).
  if(!p.goal)p.gain=clamp(Math.trunc((7*p.gain+Math.trunc(advantage/8))/8),-48,64);
  for(const index of [move,16+(move>>2),20+(move&3),24])learn(p.rows[index],y);
  p.seen[y]=1;p.visits++;if(p.cool)p.cool--;
  let status='probe';
  if(p.goal){
    const g=p.goal;g.used|=1<<move;g.tries++;
    status=satisfied(g,y)?'met':g.tries>=3?'abandon':'retry';
    if(status!=='retry'){p.goal=null;p.cool=3;}
  }
  s.last=id;s.pending=null;s.t++;
  return status;
}
module.exports={birth,choose,observe,forecast,prob,pursue,satisfied};
