// Replay from the saved pre-event state to expose the motor races behind Lab.crossover.
const Trace=((C,L)=>{
  'use strict';
  function tied(row){const t=row.motor.latencies;return t.filter(x=>x===Math.min(...t)).length>1;}
  function exact(v){return v.match && v.matrix.every(m=>m.later.length===6 && m.visits.join()===v.matrix[0].visits.join());}
  function stream(run,tick,cut=false){
    if(!Number.isInteger(tick)||tick<73||tick>366||run.edit!==-1)throw Error('Expected an unedited history and a full observation window');
    const i=tick-1,r=run.rows[i],trial=L.crossover(run,i,cut);
    if(!exact(trial))return {match:false,trial};
    function donor(y){
      const state=C.copy(run.states[i]);
      const row=L.step(state,run.o,run.side,{},y!==r.y);
      if(row.j!==r.j||row.p!==r.p||row.y!==y)throw Error('Feedback changed a past decision');
      return {row,state};
    }
    const donors=[donor(0),donor(1)];
    const paths=trial.matrix.map(m=>{
      const s=C.copy(donors[m.agency].state);
      s.sites[r.j].weights=donors[m.learned].row.updated.slice();
      const take=off=>L.step(s,run.o,run.side,{freeze:true,cutReturn:off});
      const before=m.visits.slice(0,-1).map(()=>take(false));
      const revisit=take(cut);
      const later=Array.from({length:6},()=>take(true));
      if(revisit.at!==m.at||revisit.p!==m.p||revisit.x!==m.x||revisit.y!==m.y||revisit.j!==r.j||
         revisit.read.latencies.join()!==m.times.join()||[...before,revisit].some((x,k)=>x.j!==m.visits[k])||
         later.some((x,k)=>x.j!==m.later[k]))throw Error('Trace differs from frozen comparison');
      return {before,revisit,later};
    });
    return {match:true,trial,donors:donors.map(d=>d.row),paths};
  }
  return {stream,tied,exact};
})(typeof module==='undefined'?Circuit:require('./circuit.js'),typeof module==='undefined'?Lab:require('./lab.js'));
if(typeof module!=='undefined')module.exports=Trace;
