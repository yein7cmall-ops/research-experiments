// Boundary between the test environment, the agent, and the post-action observer.
const Branch=((brain,world,exam)=>{
  'use strict';
  const defaults={seed:42,fork:72,join:192,end:384,alternative:'b',future:'a^b',mode:'active'};
  const all=['a','b','c','!a','!b','!c','a^b','a^c','b^c','noise'];
  function options(p={}){
    const o={...defaults,...p};
    if(Object.keys(o).some(k=>!(k in defaults)) || ![o.seed,o.fork,o.join,o.end].every(Number.isInteger) ||
       o.seed<1||o.seed>0x7fffffff||o.fork<1||o.join<=o.fork||o.end<=o.join||o.end>4096||
       !all.includes(o.alternative)||!all.includes(o.future)||!['active','even','fixed','frozen','hold'].includes(o.mode))throw Error('参数越界');
    return o;
  }
  function law(o,side,t,j){
    if(j!==0)return j===1?'b^c':'noise';
    if(t<o.fork)return 'a';
    if(t<o.join)return side===0?'a':o.alternative;
    return o.future;
  }
  function next(o,state,side,override){
    const t=state.time;
    if(t>=o.end)throw Error('轨迹已结束');
    const row=brain.runOne(state,o.mode,j=>world.sense(o.seed,t,j),j=>{
      const y=world.outcome(o.seed,t,j,law(o,side,t,j));
      return override===true?1-y:y;
    });
    // Only after observing. The learner never receives these probes or the observer's clock.
    const s=state.sites[0];
    return {...row,focus:s.mask,n:s.rows.length,era:s.epoch,
      counts:state.sites.map(site=>site.n),probe:brain.probe(state,0)};
  }
  function play(o,side,state,until,edit=-1){
    if(until>o.end||until<state.time)throw Error('时间范围无效');
    const s=brain.snapshot(state),rows=[];
    while(s.time<until) rows.push(next(o,s,side,s.time===edit));
    return {state:s,rows};
  }
  function twins(input={},edit=-1){
    const o=options(input);
    if(edit!==-1&&(!Number.isInteger(edit)||edit<o.fork||edit>=o.end))throw Error('只能干预分支后的记录');
    const prefix=play(o,0,brain.create(),o.fork);
    const lives=[0,1].map(side=>{
      const mid=play(o,side,prefix.state,o.join,side===1?edit:-1);
      const later=play(o,side,mid.state,o.end,side===1?edit:-1);
      return {rows:[...brain.snapshot(prefix.rows),...mid.rows,...later.rows],atJoin:mid.state,end:later.state};
    });
    return {o,prefix:prefix.state,lives,edit};
  }
  function evaluate(row,target){
    return exam.grade(target,x=>row.probe[4*x.a+2*x.b+x.c]);
  }
  // Measured over the complete eight-address table, not new independent people or novel domains.
  function distance(left,right){return left.probe.reduce((v,p,i)=>v+Math.abs(p-right.probe[i]),0)/8;}
  return {defaults,all,options,law,next,play,twins,evaluate,distance};
})(typeof module==='undefined'?Brain:require('./brain.js'),typeof module==='undefined'?World:require('./world.js'),typeof module==='undefined'?Exam:require('./exam.js'));
if(typeof module!=='undefined')module.exports=Branch;
