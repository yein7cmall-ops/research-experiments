const Life=((O,F,E)=>{
  'use strict';
  const domains=[['b','a^b'],['!a','a^b'],['b','a'],['!a','a']];
  const create=seed=>({brain:O.create(),world:F.create(seed)});
  const copy=O.copy;
  const law=(j,t,side,domain)=>j===2?'noise':j===1?'b^c':t>=192?domain[1]:side&&t>=72?domain[0]:'a';
  const risk=(s,j,truth,opts={})=>E.grade(truth,x=>O.read(s.brain.sites[j],(x.a<<2)+(x.b<<1)+x.c,opts).p).excess;
  function step(s,side=1,domain=domains[0],opts={},flip=false){
    const {brain,world}=s, t=world.t,energy=world.energy;
    if(brain.t!==t)throw Error('clock drift');
    let reward;
    const row=O.observe(brain,energy,j=>F.sense(world,j),(j,p)=>{
      if(!Number.isFinite(p)||p<0||p>1)throw Error('invalid prediction');
      reward=F.settle(world,j,law(j,t,side,domain),flip);
      return reward.y;
    },opts);
    if(row.idle)throw Error('no motor cell fired');
    return {...row,energy,reward};
  }
  function walk(s,until,side=1,domain=domains[0],opts={},flip=-1){
    const rows=[];
    while(s.brain.t<until)rows.push(step(s,side,domain,opts,s.brain.t===flip));
    return rows;
  }
  function twins(seed,domain=domains[0],opts={},edit=-1){
    if(edit!==-1&&(!Number.isInteger(edit)||edit<72||edit>383))throw RangeError('intervention outside branch');
    const common=create(seed),prefix=walk(common,72,0,domain,opts);
    const branches=[0,1].map(side=>{const state=copy(common);const rows=copy(prefix).concat(walk(state,384,side,domain,opts,side?edit:-1));return {state,rows};});
    return {common,branches};
  }
  // Force a single feedback in the two donors. Cross the two recipient backgrounds
  // (including their different energy queues) with signed synapses ONLY.
  function transfer(s,domain=domains[0],cut=false){
    const t=s.brain.t,donors=[copy(s),copy(s)];
    const orig=step(donors[0],1,domain),rev=step(donors[1],1,domain,{},true);
    if(orig.j!==rev.j||orig.p!==rev.p||orig.y===rev.y)throw Error('past changed');
    if(orig.y===1)donors.reverse();
    const j=orig.j;
    const paths=[];
    for(const background of [0,1])for(const weights of [0,1]){
      const path=copy(donors[background]);
      path.brain.sites[j].w=donors[weights].brain.sites[j].w.slice();
      const before=[]; let r;
      do {
        const selected=O.race(path.brain,path.world.energy).j;
        r=step(path,1,domain,{freeze:true,cutReturn:selected===j&&cut});before.push(r.j);
      }while(r.j!==j&&before.length<12);
      const later=walk(path,path.brain.t+6,1,domain,{freeze:true,cutReturn:true});
      paths.push({background,weights,before,at:r.at,j:r.j,id:r.id,p:r.p,y:r.y,latency:r.out.latency,trace:r.trace,later:later.map(z=>z.j),races:later.map(z=>z.motor.latency)});
    }
    const match=paths.every(v=>v.j===j&&v.before.join()===paths[0].before.join()&&v.at===paths[0].at&&v.id===paths[0].id&&v.y===paths[0].y);
    const diffs=[0,2].map(k=>paths[k].later.findIndex((v,i)=>v!==paths[k+1].later[i]));
    const shifted=match&&[0,2].every(k=>paths[k].p<paths[k+1].p);
    const effect=shifted&&diffs.every(d=>d>=0);
    const unique=effect&&paths.every((path,k)=>{const a=path.races[diffs[k>>1]];return a.filter(x=>x===Math.min(...a)).length===1;});
    return {t,j,paths,match,diffs,shifted,effect,unique};
  }
  return {create,copy,domains,law,risk,step,walk,twins,transfer};
})(typeof module==='undefined'?Organism:require('./organism'),typeof module==='undefined'?Field:require('./field'),typeof module==='undefined'?Exam:require('../growth/exam'));
if(typeof module!=='undefined')module.exports=Life;
