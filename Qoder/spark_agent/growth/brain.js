// Three leaky action cells + one sparse conditional table per site. No clock schedule, oracle or PRNG.
const Brain = (() => {
  'use strict';
  const bits = [0,1,1,2,1,2,2,3];
  const channels=[0,1,2];
  function encoded(x) {
    if (!x || Object.keys(x).sort().join(',')!=='a,b,c' || ![x.a,x.b,x.c].every(v=>v===0||v===1)) throw Error('只允许三个观测位');
    return x.a*4+x.b*2+x.c;
  }
  function cell() {
    return {rows:[],mask:0,n:0,epoch:0,wait:0,v:0,change:0,firstBad:-1};
  }
  function create(){return {time:0,sites:channels.map(cell),next:0};}
  function snapshot(brain){return JSON.parse(JSON.stringify(brain));}
  // Find the cheapest supported input grouping. This learner isn't given a list of world laws.
  // Cost in quarters of one mistake. 0 means insufficient evidence (predict 1/2).
  function select(rows) {
    const size=rows.length;
    if(size<6)return 0;
    let best=0, cost=2*size;
    for(let mask=1;mask<=7;mask++){
      const stats=new Int16Array(8);
      for(const v of rows) stats[(v>>1)&mask]+=v&1 ? 1:-1;
      let evidence=0, positive=false, negative=false;
      for(const v of stats){evidence+=Math.abs(v);if(v>=2)positive=true;if(v<=-2)negative=true;}
      // A new variable must pay for the growth in table capacity, not just remove a single outlier.
      const penalty=3*(1<<bits[mask])+3;
      const total=2*(size-evidence)+penalty;
      if(positive && negative && total<cost){cost=total;best=mask;}
    }
    return best;
  }
  function estimate(site,code){
    if(site.mask===0)return 0.5;
    let n=0,y=0;
    for(const v of site.rows)if(((v>>1)&site.mask)===(code&site.mask)){n++;y+=v&1;}
    // One half count at each pole; predictions for unobserved states remain at chance.
    return (y+0.5)/(n+1);
  }
  function predict(s,j,x){return estimate(s.sites[j],encoded(x));}
  function name(mask){return ['未定','C','B','B + C','A','A + C','A + B','A + B + C'][mask];}
  // Internal bias, urgency from elapsed time and revisions, plus decaying excitation; winner resets.
  // No claim of biological spontaneity. The tonic drive is an engineered prior, not a learned reward.
  function choose(s,mode='active') {
    if(!['active','even','fixed','frozen','hold'].includes(mode))throw Error('未知策略');
    const levels=s.sites.map(r=>{
      const incentive=(r.n<9 ? 9:0) + (r.firstBad>=0 ? 21:0) + r.change;
      return Math.floor(3*r.v/4) + 8 + Math.min(40,r.wait*3) + incentive;
    });
    let j=s.next;
    for(let k=1;k<3;k++){const idx=(s.next+k)%3;if(levels[idx]>levels[j])j=idx;}
    if(mode==='even')j=s.time%3;
    if(mode==='hold')j=0;
    return {j,levels};
  }
  function learn(r,code,outcome,p,revision){
    const earlier=r.mask;
    r.rows.push((code<<1)|outcome);
    if(r.rows.length>64)r.rows.shift();
    const wrong=(p<0.25 && outcome===1)||(p>0.75 && outcome===0);
    // A contradiction is evidence, not an instruction to overwrite a belief. Keep both epochs in the trace.
    if(r.firstBad>=0 && r.n-r.firstBad>5)r.firstBad=-1;
    if(wrong && revision){
      if(r.firstBad>=0){
        r.rows=r.rows.slice(-(r.n-r.firstBad+1));
        r.firstBad=-1;r.epoch++;r.change=20;
      }else r.firstBad=r.n;
    }
    r.mask=select(r.rows);
    if(r.mask!==earlier)r.change=Math.max(r.change,10);
    if(wrong)r.change=Math.max(r.change,14);
    r.n++;
    return wrong;
  }
  // Decision is made from past state before the observation. Outcome arrives only in the final stage.
  function intent(s,mode='active') {return {...choose(s,mode),time:s.time,mode};}
  function commit(s,action,sensor,y){
    const {j,mode,levels}=action;
    const canonical=choose(s,mode);
    const code=encoded(sensor);
    if(action.time!==s.time || canonical.j!==j || levels.length!==3 || canonical.levels.some((v,k)=>levels[k]!==v))throw Error('过期或被改写的决定');
    if(y!==0&&y!==1)throw Error('非法回传');
    const r=s.sites[j],p=estimate(r,code), before=r.mask,epoch=r.epoch;
    for(const k of channels){const a=s.sites[k];a.v=k===j?0:levels[k];a.wait=k===j?0:a.wait+1;a.change=Math.max(0,a.change-2);}
    const wrong=mode==='frozen'?false:learn(r,code,y,p,mode!=='fixed');
    if(mode==='frozen')r.n++;
    s.next=(j+1)%3;
    return {at:s.time++,j,code,p,y,before,after:r.mask,wrong,revision:r.epoch!==epoch,epoch:r.epoch,levels:[...levels]};
  }
  function runOne(s,mode,getSensor,getOutcome){
    const a=intent(s,mode);const x=getSensor(a.j);
    const p=predict(s,a.j,x);
    const y=getOutcome(a.j,p);
    const row=commit(s,a,x,y);
    if(row.p!==p)throw Error('预测锁定失败');
    return row;
  }
  // Read-only probe, no answer key and no learning.
  function probe(s,j){return Array.from({length:8},(_,i)=>estimate(s.sites[j],i));}
  return {create,snapshot,predict,probe,intent,commit,runOne,name};
})();
if(typeof module!=='undefined')module.exports=Brain;
