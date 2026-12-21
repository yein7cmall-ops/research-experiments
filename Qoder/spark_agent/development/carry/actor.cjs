'use strict';
// Only sensory observations, outcomes and a random stream enter this controller.
// It does not see the simulator, preferred station, future labels or arm names.
const {race}=require('../agency');
const assert=require('node:assert/strict');
const outlets=3, rest=3;
function create(){
  return {social:[0,0,0], maps:[16,32].map(n=>Array.from({length:outlets},()=>Array(n).fill(0))),
    value:[[0,0,0,0],[0,0,0,0]],last:[], pending:[], tick:0};
}
// The frame (high bits) is deliberately ignored. Shape recognition is provided,
// the signed mapping of each shape to an action is NOT. No semantic claim.
function read(a,bank,j,glyph,coin,mask=0){
  assert(j>=0 && j<outlets && (coin===0||coin===1));
  const key=glyph & (bank?31:15);
  const w=mask>>j&1 ? 0 : a.maps[bank][j][key];
  return w===0 ? coin : +(w>0);
}
function see(a,bank,j,glyph,y){
  assert(j!==rest && (y===0||y===1));
  const row=a.maps[bank][j], k=glyph & (bank?31:15);
  row[k]=Math.max(-3,Math.min(3,row[k]+(y?1:-1)));
}
function start(a,j,pulse){
  // Same initial social projection as agency.receive and agency.action, rounded once.
  a.social[j]=Math.round(24*.25*pulse);
}
function choose(a,bank,noise,offset,teaching){
  const drive=noise.map((u,j)=>16+u+(teaching?(a.social[j]||0):a.value[bank][j])
    -(a.last[bank]===j?2:0));
  const win=race(drive,offset);
  return {j:win.j,drive,latency:win.latency};
}
function act(a,bank,j,teaching){
  if(!teaching)a.last[bank]=j;
  a.tick++;
}
// An outcome returns two decisions later to the station that actually generated it.
// Every action uses the same signed time saving; no return for practice or inspection.
function enqueue(a,bank,j,timeSaved){
  assert([-1,0,1].includes(timeSaved));
  a.pending.push({due:a.tick+2,bank,j,timeSaved});
}
function settle(a){
  const hit=a.pending[0];
  if(!hit || hit.due>a.tick)return null;
  assert.equal(hit.due,a.tick);
  a.pending.shift();
  const w=a.value[hit.bank], j=hit.j;
  w[j]=Math.max(-9,Math.min(9,Math.trunc(3*w[j]/4)+3*hit.timeSaved));
  return hit;
}
module.exports={create,choose,act,read,see,start,enqueue,settle,rest};
