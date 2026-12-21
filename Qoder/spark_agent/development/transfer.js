// A task-local brake: require independent initial evidence before transferring a strong attentional bias.
const Transfer=((P)=>{
 'use strict';
 const fresh=()=>({local:P.fresh(),seen:[],channel:null,relation:0,failed:false,active:false,work:0});
 function report(t,x){return P.report(t.local,x);}
 function update(meta,t,x,y,mode='cautious'){
  const p=report(t,x).p;if(t.channel===null)t.channel=meta.gain.indexOf(Math.max(...meta.gain));
  const sign=x[t.channel]*(2*y-1);
  if(t.relation&&sign!==t.relation)t.failed=true;
  t.relation=sign;
  t.seen.push({x:x.slice(),y});
  const use=mode==='direct'||(mode==='cautious'&&t.seen.length>=3&&!t.failed);
  // P.update also writes the eligibility history in locked mode. Isolate it from all test tasks.
  const m={...meta,previous:meta.previous.slice(),gain:use?meta.gain.slice():Array(6).fill(1)};
  if(use!==t.active){t.local=P.fresh();t.active=use;
    for(const obs of t.seen){P.update(m,t.local,obs.x,obs.y,'locked');t.work++;}
  }else{P.update(m,t.local,x,y,'locked');t.work++;}
  return p;
 }
 return {fresh,report,update};
})(typeof module==='undefined'?Plastic:require('./plastic'));
if(typeof module!=='undefined')module.exports=Transfer;
