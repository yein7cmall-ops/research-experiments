// In a browser, World and Exam are the unmodified pinned versions from growth/. Neither is visible to circuit.js via its interface.
const Lab=((C,W,E)=>{
  'use strict';
  const inputs=Array.from({length:8},(_,i)=>({a:i>>2,b:(i>>1)&1,c:i&1}));
  const flagBits=n=>({homeo:!!(n&1),dendrite:!!(n&2),hh:!!(n&4)});
  const alt=['a','b','!a','a^c','noise'];
  const post=['a^b','a','b','!a','noise'];
  const conditions=[['b','a^b'],['!a','a^b'],['b','a'],['!a','a']];
  function params(x={}){
    const o={seed:42,alt:'b',post:'a^b',code:7,...x};
    if(!Number.isInteger(o.seed)||o.seed<1||o.seed>2147483647||!Number.isInteger(o.code)||o.code<0||o.code>7||!alt.includes(o.alt)||!post.includes(o.post))throw Error('invalid world');
    return o;
  }
  function law(o,side,t,j){return j===2?'noise':j===1?'b^c':t>=192?o.post:side&&t>=72?o.alt:'a';}
  function step(s,o,side,opts={},flip=false){
    const t=s.step;
    return C.observe(s,j=>W.sense(o.seed,t,j),j=>W.outcome(o.seed,t,j,law(o,side,t,j))^Number(flip),opts);
  }
  function probe(s,j){return inputs.map(x=>C.response(s,j,x).p);}
  function run(opts={},side=1,edit=-1){
    const o=params(opts);const s=C.init(flagBits(o.code)),rows=[],states=[C.copy(s)];
    if(!Number.isInteger(edit)||edit>=384||(edit!==-1&&edit<72))throw Error('edit outside branch');
    for(let t=0;t<384;t++){
      const r=step(s,o,side,{},t===edit);r.probe=probe(s,0);rows.push(r);states.push(C.copy(s));
    }
    return {rows,states,o,side,edit};
  }
  // Re-run the SAME decision using the original pre-action state. No parameters learned during the reference trial leak across.
  function isolate(run,index,how){
    const s=C.copy(run.states[index]);const r=run.rows[index];
    const cut={input:{cutInput:true},feedback:{cutTeach:true},read:{cutRead:true},action:{blockMotor:1<<r.j},
      delay:{delay:[0,0,0]},light:{blockReadout:2},return:{cutReturn:true}}[how];
    if(!cut)throw Error('invalid isolation');
    const row=step(s,run.o,run.side,cut,run.edit===index&&how!=='action');
    return {row,next:C.race(s).j,probe:probe(s,r.j),state:s};
  }
  // Cross the sign of a single feedback event with the stored synapses. All four runs see the IDENTICAL next sensor and outcome.
  // The recipient must be identical; we do not force later choices to match.
  function crossover(run,index,disableReturn=false){
    const original=run.states[index],r=run.rows[index];
    const siblings=[0,1].map(y=>{
      const state=C.copy(original);
      const row=C.observe(state,j=>W.sense(run.o.seed,index,j),()=>y);
      if(row.p!==r.p||row.j!==r.j)throw Error('changed past');
      return state;
    });
    const matrix=[];
    for(const agency of [0,1])for(const learned of [0,1]){
      const s=C.copy(siblings[agency]);
      s.sites[r.j].weights=siblings[learned].sites[r.j].weights.slice();
      // The just-selected channel is usually refractory. Wait for its next natural visit (at most 12 steps).
      // Write protection keeps the only differences within each matched pair in the transplanted signed weights.
      let next;const visits=[];
      do{const cut=disableReturn&&C.race(s).j===r.j;
        next=step(s,run.o,run.side,{freeze:true,cutReturn:cut});visits.push(next.j);}
      while(next.j!==r.j && visits.length<12 && s.step<383);
      const later=[];
      // Follow the effect of that ONE re-visit. Suppress further error feedback to avoid mixing in other events.
      while(s.step<384&&later.length<6)later.push(step(s,run.o,run.side,{freeze:true,cutReturn:true}).j);
      matrix.push({agency,learned,visits,at:next.at,j:next.j,x:next.x,p:next.p,y:next.y,later,times:next.read.latencies});
    }
    const match=matrix.every(m=>m.j===r.j&&m.at===matrix[0].at&&m.x===matrix[0].x&&m.y===matrix[0].y);
    const diffs=[0,2].map(i=>matrix[i].later.findIndex((j,k)=>matrix[i+1].later[k]!==j));
    const useful=match&&[0,2].every((i,k)=>matrix[i+1].p>matrix[i].p&&diffs[k]>=0);
    return {matrix,match,diffs,useful};
  }
  function event(run){
    for(let i=72;i<382;i++)if(crossover(run,i).useful)return i;
    return -1;
  }
  function grade(s,j,truth){return E.grade(truth,x=>C.response(s,j,x).p).brier;}
  return {inputs,alt,post,conditions,params,law,step,run,probe,flagBits,grade,crossover,event,isolate};
})(typeof module==='undefined'?Circuit:require('./circuit.js'),typeof module==='undefined'?World:require('../growth/world.js'),typeof module==='undefined'?Exam:require('../growth/exam.js'));
if(typeof module!=='undefined')module.exports=Lab;
