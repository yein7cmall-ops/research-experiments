'use strict';
const M=require('./motivation'),L=require('./life'),fs=require('node:fs'),p=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const path=k=>p.resolve(__dirname,k),digest=k=>crypto.createHash('sha256').update(fs.readFileSync(path(k))).digest('hex');
const spec={pins:Object.fromEntries(['cost_study.cjs','motivation.js','field.js','life.js','organism.js','../growth/exam.js','../neuro/circuit.js'].map(k=>[k,digest(k)])),
  seeds:[15101,15228],orders:M.prices,arms:['plastic','locked','fixed','disconnected'],change:512,end:1536,
  rationale:'Follow-up on new seeds, not a replacement for the first two studies. Same hidden laws and alternating surcharge as scarce pressure; all start with [2,1,3] then use each of 6 price orders. Only the realized debit for one action is supplied after the prediction. No price list enters plastic. Fixed uses original effort; locked learns 512 steps then blocks price updates only. Disconnected removes cost-to-action drive.',
  primary:'For each price order after switch, compare steps 641..1536 on fraction of post-settlement zero balances and fraction selecting the cheapest action. Paired by seed. Claim cost adaptation only if plastic beats disconnected on both means in all six AND beats locked on both in the four changed-cheapest orders, with more wins than losses on zero balance in those four. Also report the first 128 steps. No general intelligence or unrestricted transfer claim.'};
function save(k,o){const t=JSON.stringify(o,null,2)+'\n';if(fs.existsSync(path(k)))assert.equal(fs.readFileSync(path(k),'utf8'),t);else fs.writeFileSync(path(k),t,{flag:'wx'});}
function measure(seed,arm,order){
 const s=M.create(seed);let early=0,empty=0,cheap=0,total=0,err=0,n=0;
 for(let i=0;i<spec.end;i++){
  const r=M.step(s,arm,order,spec.change);
  if(i<spec.change)continue;
  if(i<spec.change+128){early+=+(s.world.energy===0);continue;}
  empty+=+(s.world.energy===0);cheap+=+(r.effectiveCost===1);total+=s.world.energy;
  if(r.j===0){err+=(r.p-r.y)**2;n++;}
 }
 assert(n>0);return [early/128,empty/896,cheap/896,total/896,err/n];
}
const avg=a=>a.reduce((s,v)=>s+v,0)/a.length;
if(process.argv[2]==='lock')save('cost_plan.json',spec);
else {
 assert.deepEqual(require('./cost_plan.json'),spec);
 const records=[];
 for(let seed=spec.seeds[0];seed<=spec.seeds[1];seed++)records.push({seed,data:M.prices.map((_,i)=>spec.arms.map(arm=>measure(seed,arm,i)))});
 const summary=spec.orders.map((price,i)=>{
  const byArm=Object.fromEntries(spec.arms.map((arm,k)=>[arm,Array.from({length:5},(_,j)=>avg(records.map(x=>x.data[i][k][j])))]));
  const wins=records.filter(r=>r.data[i][0][1]<r.data[i][1][1]).length,losses=records.filter(r=>r.data[i][0][1]>r.data[i][1][1]).length;
  const beats=b=>byArm.plastic[1]<b[1]&&byArm.plastic[2]>b[2];
  return {price,byArm,wins,losses,pass:beats(byArm.disconnected)&&(price[1]===1||(beats(byArm.locked)&&wins>losses))};
 });
 const passed=summary.every(v=>v.pass);
 save('cost_results.json',{plan:digest('cost_plan.json'),columns:['firstEmpty','empty','cheap','energy','chosenSite0Brier'],summary,passed,records});
 console.table(summary.map(({price,byArm:a,wins,losses,pass})=>({price:price.join('/'),zero:a.plastic[1],fixed:a.fixed[1],locked:a.locked[1],off:a.disconnected[1],cheap:a.plastic[2],wins,losses,pass})));console.log({passed});
}
