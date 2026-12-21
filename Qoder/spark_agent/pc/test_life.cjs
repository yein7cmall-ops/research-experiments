'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),crypto=require('node:crypto'),fs=require('node:fs'),p=require('node:path');
const O=require('./organism'),L=require('./life'),F=require('./field');
const eq=assert.deepStrictEqual;
test('行动锁定后才感知，预测锁定后才回传，运动全部沉默不猜行动',()=>{
 const s=O.create(),before=O.copy(s),order=[];
 const idle=O.observe(s,5,assert.fail,assert.fail,{blockMotor:7});assert(idle.idle);eq(s,before);
 const r=O.observe(s,5,j=>{eq(j,O.race(before,5).j);order.push('sense');return O.codes[7];},(j,p)=>{eq(s,before);order.push('reveal');assert.equal(p,.5);return 1;});
 eq(order,['sense','reveal']);assert.equal(r.j,1);assert.equal(s.sites[r.j].w[7],1);
});
test('树突的全部八种组合；屏蔽写入、阻断读取、取消时延',()=>{
 for(const [i,x] of O.codes.entries()){eq(O.branch(x),i);eq(O.branch(x,[0,0,0]),-1);}
 const q=L.create(12321);L.walk(q,192);const s=q.brain;const probe=O.probe(s,1);assert(probe.some(v=>v!==.5));
 eq(O.probe(s,1,{cutRead:true}),Array(8).fill(.5));
 for(const opt of [{delay:[0,0,0]},{freeze:true},{blockReadout:3},{cutInput:true}]){
  let a=O.copy(s);const r=O.observe(a,20,j=>O.codes[0],()=>0,opt);
  eq(a.sites.map(z=>z.w),s.sites.map(z=>z.w));if(!opt.freeze)eq(r.p,.5);
 }
});
test('共同经历相同，编辑乙不影响甲，编辑只能改变锁定预测之后的数据',()=>{
 for(let seed=13101;seed<=13108;seed++){
 const base=L.twins(seed),t=base.branches[1].rows.findIndex(r=>r.at>=72&&r.j===0);
 const changed=L.twins(seed,L.domains[0],{},t);
 eq(base.branches[0],changed.branches[0]);const [a,b]=[base,changed].map(x=>x.branches[1].rows);
 eq(a.slice(0,t),b.slice(0,t));eq(a[t].out,b[t].out);eq(a[t].motor,b[t].motor);eq(a[t].y,1-b[t].y);
 eq(base.branches[0].rows.slice(0,72),b.slice(0,72));
 const copy=L.copy(base.common);eq(L.walk(copy,384,1),a.slice(72));eq(copy,base.branches[1].state);
 }
});
test('同次感知同一台，未到期余额不可偷看；余额实际改变运动竞争',()=>{
 const a=L.create(13101);a.world.energy=9;
 const b=L.copy(a);b.world.pending.push({at:2,amount:3});
 for(let t=0;t<=2;t++){
  const x=L.step(a),y=L.step(b);eq(x.motor,y.motor);eq(x.p,y.p);eq(a.brain,b.brain);
  if(t<2)eq(x.reward,y.reward);else eq(b.world.energy-a.world.energy,3);
 }
 const s=O.create();eq(O.race(s,0).j,1);eq(O.race(s,32).j,0);eq(O.race(s,0,{noEnergy:true}),O.race(s,32));
});
test('共同输入反例：始终 A=B 时未见组合保持中性；重复不能消除歧义',()=>{
 const a=O.create();for(let t=0;t<48;t++){const code=[0,1,6,7][t%4];O.observe(a,24,()=>O.codes[code],()=>code>>2,{forced:0});}
 const pr=O.probe(a,0);eq(pr.slice(2,6),[.5,.5,.5,.5]);assert(pr[0]<.1&&pr[7]>.9);
});
test('固定种子全部阳性与阴性样例重放，切断回传后只保留预测差',()=>{
 let pos=0,neg=0;
 for(let seed=13101;seed<=13132;seed++){
 const item=require('./trial/'+seed+'.json').fork;
 for(const [kind,example] of [['pos',item.swapSample],['neg',item.neg]]){
 if(!example)continue;const q=L.create(seed);L.walk(q,example.step-1);const state=L.copy(q);
 const s=L.transfer(q),cut=L.transfer(q,L.domains[0],true);eq(q,state);eq(cut.diffs,[-1,-1]);eq(cut.paths.map(r=>r.p),s.paths.map(r=>r.p));
 if(kind==='pos'){assert(s.unique);pos++;}else{assert(s.shifted&&!s.effect&&s.diffs.every(n=>n<0));neg++;}
 }}assert(pos&&neg);
});
test('长程运行全程再现，每个分段都校验；终态由磁盘重载可再前进',()=>{
 const file=f=>fs.readFileSync(p.join(__dirname,'endurance',f),'utf8');
 const {seed}=JSON.parse(file('plan.json')),q=L.create(seed),logs=file('chunks.jsonl').trim().split('\n').map(JSON.parse);
 const hash=s=>crypto.createHash('sha256').update(JSON.stringify(s)).digest('hex');
 assert.equal(logs.length,256);
 for(const [i,log] of logs.entries()){
  const counts=[0,0,0];assert.equal(log.step,4096*(i+1));
  for(let k=0;k<4096;k++){const r=L.step(q);counts[r.j]++;}
  eq(hash(q),log.digest);eq(counts,log.counts);
 }
 const a=JSON.parse(file('current.json'));eq(q,a.state);eq(L.walk(q,1048676),L.walk(a.state,1048676));eq(q,a.state);
});
