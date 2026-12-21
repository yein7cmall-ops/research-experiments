// Separate experiment: deterministic single-cue family ONLY. Never used to change the sealed trials.
const Contrast = (brain=>{
  'use strict';
  const axes=['a','b','c'];
  const inputs=Array.from({length:8},(_,i)=>({a:i>>2,b:(i>>1)&1,c:i&1}));
  const candidates=axes.flatMap(k=>[k,'!'+k]);
  function value(rule,x){
    if(!candidates.includes(rule))throw Error('outside assumed family');
    return rule[0]==='!' ? 1-x[rule[1]] : x[rule];
  }
  function admissible(rows){
    return candidates.filter(rule=>rows.every(([x,y])=>value(rule,x)===y));
  }
  // No averaging or voting. A disagreement blocks commitment and suggests the first discriminating input.
  function infer(rows){
    const rules=admissible(rows);
    const answers=inputs.map(x=>{
      if(!rules.length)return null;
      const first=value(rules[0],x);
      return rules.every(r=>value(r,x)===first)?first:null;
    });
    return {rules,answers,request:rules.length>1?answers.indexOf(null):-1};
  }
  function example(pair,law,strategy){
    if(!['ab','ac','bc'].includes(pair)||!candidates.includes(law)||!pair.includes(law.at(-1))||!['ask','replay','wait'].includes(strategy))throw Error('invalid test');
    const inputsSeen=inputs.filter(x=>x[pair[0]]===x[pair[1]]);
    const rows=[];const original=brain.create();
    for(let n=0;n<48;n++){
      const x=inputsSeen[n%inputsSeen.length], y=value(law,x);
      rows.push([x,y]);brain.commit(original,brain.intent(original,'hold'),x,y);
    }
    const before=infer(rows),old=brain.probe(original,0);
    const query=strategy==='ask'?before.request:strategy==='replay'?inputs.indexOf(inputsSeen[0]):-1;
    const answer=query<0?null:value(law,inputs[query]);
    const after=query<0?before:infer([...rows,[inputs[query],answer]]);
    return {before,old,query,answer,after};
  }
  return {infer,example};
})(typeof module==='undefined'?Brain:require('./brain.js'));
if(typeof module!=='undefined')module.exports=Contrast;
