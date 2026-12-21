'use strict';
const M=require('./motivation'),L=require('./life'),assert=require('node:assert/strict'),test=require('node:test');
const eq=assert.deepStrictEqual;
test('实际收费前无信息泄漏；未选活动的成本记忆不动',()=>{
 const a=M.create(13960);a.world.energy=6;
 const b=L.copy(a);const x=M.step(a,'plastic',0,0),y=M.step(b,'plastic',1,0);
 eq(x.j,y.j);eq(x.p,y.p);eq(x.motor,y.motor);eq(x.out,y.out);eq(a.brain,b.brain);
 eq(x.j,0);
 for(let t=1;t<128;t++){
  const old=a.effort.slice();const r=M.step(a,'plastic',1,0);
  for(let k=0;k<3;k++)eq(a.effort[k],k===r.j?(old[k]+r.reward.cost)/2:old[k]);
 }
});
test('固定成本对照重放 1024 步，除规定的成本压力外神经状态与第一轮一致',()=>{
 const s=M.create(13118),a=L.create(13118);
 for(let t=0;t<1024;t++){
  const r=M.step(s,'fixed',0),v=L.step(a);a.world.energy=Math.max(0,a.world.energy-t%2);
  eq(s.world,a.world);eq(s.brain,a.brain);eq(r.p,v.p);
 }
});
test('同源、成本切换、锁定旧成本、切断连接及存档还原',()=>{
 const a=M.create(15003),b=M.create(15003);
 for(let i=0;i<512;i++){eq(M.step(a,'plastic',1),M.step(b,'locked',1));}
 eq(a,b);const c=L.copy(a),prior=b.effort.slice();
 for(let k=0;k<512;k++){
  eq(M.step(a,'plastic',1),M.step(c,'plastic',1));M.step(b,'locked',1);eq(b.effort,prior);
 }
 eq(a,c);assert(a.effort[1]>2.95&&a.effort[2]<1.05);
 const x=L.copy(a),y=L.copy(a);x.world.energy=0;y.world.energy=0;y.effort=[1,2,3];
 eq(M.step(x,'disconnected',1).motor,M.step(y,'disconnected',1).motor);
});
test('改变一笔价格记忆，在相同余额下导致另一颗运动神经元胜出',()=>{
 const a=M.create(15006),b=L.copy(a);a.world.energy=b.world.energy=0;a.effort=[2,1,3];b.effort=[2,3,1];
 const r=M.step(a),s=M.step(b);eq([r.j,s.j],[1,2]);assert(r.motor.latency[1]<r.motor.latency[2]&&s.motor.latency[1]>s.motor.latency[2]);
});
