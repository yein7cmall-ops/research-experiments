// Costly investigation: one activity chooses between trusting familiar sensors
// and paying to measure the next dimension. No world labels or test metrics are inputs.
const Information=((C,Q)=>{
 'use strict';
 const times=C.times(true);
 function create(){return {returns:[[0,0],[0,0]],visits:[[0,0],[0,0]],last:0};}
 function choose(s,cue){
  if(![0,1].includes(cue))throw RangeError('binary context required');
  const drive=s.returns[cue].map((value,j)=>Math.min(40,Math.max(4,Math.round(16+value*12+8/Math.sqrt(s.visits[cue][j]+1)))));
  const latency=drive.map(i=>times[i]);const pay=latency[0]===latency[1]?1-s.last:Number(latency[1]<latency[0]);
  return {pay,drive,latency};
 }
 // Reward comes only from the learner's own subsequent online predictions, not a validation set.
 function settle(s,cue,paid,errors){
  if(!errors.length||errors.some(x=>!Number.isFinite(x)||x<0||x>1))throw Error('invalid scores');
  const value=errors.reduce((v,x)=>v+.25-x,0)/errors.length-3*paid*.02;
  const change=value-s.returns[cue][paid];s.visits[cue][paid]++;s.returns[cue][paid]+=.4*change;s.last=paid;return value;
 }
 return {create,choose,settle};
})(typeof module==='undefined'?Circuit:require('../neuro/circuit'),typeof module==='undefined'?CheckInquiry:require('./check_inquiry'));
if(typeof module!=='undefined')module.exports=Information;
