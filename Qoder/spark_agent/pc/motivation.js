// Independent follow-up: a plastic cost-to-motor connection, not a site label or price feed.
const Motivation=((O,L,F)=>{
  'use strict';
  const prices=[[2,1,3],[2,3,1],[3,2,1],[3,1,2],[1,2,3],[1,3,2]];
  const create=seed=>({...L.create(seed),effort:[2,2,2]});
  function circuit(brain,effort,energy,getInput,reveal,arm='plastic',lock=false){
    if(!['plastic','fixed','disconnected','locked'].includes(arm))throw Error('invalid cost arm');
    const pressure=Math.max(0,14-energy);
    const intrinsic=brain.sites.map(r=>r.load);
    const applied=arm==='fixed'?[2,1,3]:arm==='disconnected'?[2,2,2]:effort.slice();
    // Temporary dendritic current enters the SAME three motor neurons before their race.
    // Preserve their intrinsic fatigue separately: the input is not long-term fatigue.
    for(let k=0;k<3;k++)brain.sites[k].load+=16*pressure*.44*(applied[k]-2);
    let debit;
    const row=O.observe(brain,energy,getInput,(j,p)=>{
      const observed=reveal(j,p);debit=observed.cost;
      if(!Number.isInteger(debit)||debit<1||debit>3)throw Error('invalid incurred debit');
      return observed.y;
    },{noEnergy:true});
    for(let k=0;k<3;k++)brain.sites[k].load=Math.round(intrinsic[k]*7/8)+(k===row.j?48:0);
    // No result except the selected action's incurred debit is available to this synapse.
    if(arm!=='locked'||!lock)effort[row.j]+=.5*(debit-effort[row.j]);
    return {...row,effort:applied,priceDrive:pressure,effectiveCost:debit};
  }
  function step(state,arm='plastic',order=0,switchAt=512){
    const {world,brain,effort}=state;
    if(world.t!==brain.t||!prices[order])throw Error('bad state');
    const energy=world.energy,t=world.t;
    let receipt;
    const r=circuit(brain,effort,energy,j=>F.sense(world,j),j=>{
      const f=F.settle(world,j,L.law(j,t,1,L.domains[0]));
      // The external price schedule is private to the world; debit is charged after the decision.
      const cost=prices[t<switchAt?0:order][j],tax=t%2;
      world.energy=Math.max(0,Math.min(32,energy+1-cost+f.due+f.event)-tax);
      receipt={...f,energy:world.energy,cost,tax};
      return {y:f.y,cost};
    },arm,t>=switchAt);
    return {...r,energy,reward:receipt};
  }
  return {create,step,circuit,prices};
})(typeof module==='undefined'?Organism:require('./organism'),typeof module==='undefined'?Life:require('./life'),typeof module==='undefined'?Field:require('./field'));
if(typeof module!=='undefined')module.exports=Motivation;
