// Estimate the value of an extra observation from subsequent independent errors.
// No test scores, world labels, source ID or hidden-variable values as features.
const Retention=((C)=>{
 'use strict';
 const ms=C.times(true);
 const create=()=>({value:[[0,0],[0,0]],n:[[0,0],[0,0]],last:[0,0]});
 function decide(s,color,learn=true){
  const current=[0,1].map(j=>Math.max(4,Math.min(40,Math.round(9+64*s.value[color][j]+(learn?13/Math.sqrt(1+s.n[color][j]):0)))));
  const lat=current.map(k=>ms[k]);
  const j=lat[0]===lat[1]?1-s.last[color]:+(lat[1]<lat[0]);return {j,current,lat};
 }
 function teach(s,color,j,errors){
  // Late 12 outcomes are always equal in number even if the sensor reduces the training budget.
  if(errors.length!==12||errors.some(v=>!Number.isFinite(v)||v<0||v>1))throw RangeError('late checks');
  const net=.25-errors.reduce((a,b)=>a+b,0)/12-.06*j;
  s.n[color][j]++;s.last[color]=j;
  s.value[color][j]+=(net-s.value[color][j])/s.n[color][j];
 }
 return {create,decide,teach};
})(typeof module==='undefined'?Circuit:require('../neuro/circuit'));
if(typeof module!=='undefined')module.exports=Retention;
