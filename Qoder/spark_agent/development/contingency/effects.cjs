'use strict';
// Read only. The external assessor, not the learner, enumerates interventions.
const {forecast}=require('./agent.cjs'), {array}=require('./bench.cjs');
const mean=a=>a.reduce((x,y)=>x+y,0)/a.length;
function effects(s,w,live){
  const p=s.panels[live],gate=w.pins[6];
  let base=0,err=0,split=0,joint=0,hit=0;
  const byMove=array(16,m=>array(8,i=>mean(w.outcomes[m].map(y=>y>>i&1))));
  for(let m=0;m<16;m++)for(let i=0;i<8;i++){
    const y=byMove[m][i],f=forecast(p,m,i)/16,b=forecast(p,m,i,'blind')/16;
    base+=(y-b)**2;err+=(y-f)**2;
    if(i===gate){split+=(y-forecast(p,m,i,'split')/16)**2;joint+=(y-f)**2;}
    if(y!==.5)hit+=+(f!==.5 && (f>.5)===(y>.5));
  }
  const spread=[];
  for(const [id,x] of Object.entries(s.panels))if(+id!==live){
    for(let i=0;i<8;i++){
      const f=array(16,m=>forecast(x,m,i)/16),avg=mean(f);
      spread.push(mean(f.map(q=>(q-avg)**2)));
    }
  }
  return {improve:(base-err)/128,combo:(split-joint)/16,hit:hit/112,spurious:Math.sqrt(mean(spread))};
}
module.exports=effects;
