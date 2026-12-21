// Engineering gates. No statistical finding is an assertion in these tests.
'use strict';
const assert=require('node:assert/strict'),test=require('node:test');
const A=require('./brain'), W=require('./world'), B=require('./branch'), E=require('./exam');
const bitset=n=>({a:n>>2,b:(n>>1)&1,c:n&1});
const probe=Array.from({length:8},(_,n)=>bitset(n));
const fixed=B.options();
const quick=B.twins();

test('同一智能体重跑：包括每一次取证和概率均相同',()=>{
  assert.deepEqual(quick,B.twins());
  for(const n of [1,2,71,72,73,191,192,193,383]){
    const s=B.play(fixed,0,A.create(),n);
    const k=B.play(fixed,0,JSON.parse(JSON.stringify(s.state)),384);
    assert.deepEqual(k.state,quick.lives[0].end);assert.deepEqual([...s.rows,...k.rows],quick.lives[0].rows);
  }
});

test('空干预与等种子同规则是严格阴性对照',()=>{
  for(const mode of ['active','even','fixed','frozen']){
    const {lives}=B.twins({alternative:'a',mode});assert.deepEqual(lives[0],lives[1]);
  }
});

test('改变未到来的世界不能改变已有决定；相同历史第一步看不见新规则',()=>{
  const [l,r]=quick.lives;
  assert.deepEqual(l.rows.slice(0,72),r.rows.slice(0,72));
  for(const alt of B.all){
    const q=B.twins({future:alt});
    for(let life=0;life<2;life++){
      const saved=quick.lives[life];const now=q.lives[life];
      assert.deepEqual(saved.atJoin,now.atJoin);assert.deepEqual(saved.rows.slice(0,192),now.rows.slice(0,192));
      for(const field of ['j','code','p','levels'])assert.deepEqual(saved.rows[192][field],now.rows[192][field]);
    }
  }
});

test('A、B 两份快照完全分离，单次改写不能污染原件',()=>{
  const local=B.twins({seed:27});const original=JSON.stringify(local.lives[0]);
  local.lives[1].rows[0].levels[0]=-1;local.lives[1].atJoin.sites[0].rows[0]=999;
  local.lives[1].end.sites[1].rows.push(100);assert.equal(JSON.stringify(local.lives[0]),original);
  for(const at of [72,94,191,192,299,383]){
    const q=B.twins({},at);assert.deepEqual(q.lives[0],quick.lives[0]);
    const first=quick.lives[1].rows,second=q.lives[1].rows;
    assert.deepEqual(first.slice(0,at),second.slice(0,at));
    for(const field of ['j','code','p','levels'])assert.deepEqual(first[at][field],second[at][field]);
    assert.equal(first[at].y,1-second[at].y);
    for(let t=at+1;t<384;t++)assert.equal(second[t].y,W.outcome(42,t,second[t].j,B.law(fixed,1,t,second[t].j)));
  }
});

test('读数通道不能写回；探针覆盖八个输入；评分器和世界分别计算真值',()=>{
  const s=quick.lives[0].atJoin, before=JSON.stringify(s);
  for(const law of B.all){
    assert.deepEqual(E.grade(law,x=>A.predict(s,0,x)),B.evaluate(quick.lives[0].rows[191],law));
    if(law!=='noise')for(let t=0;t<32;t++){
      const obs=W.sense(3,t,0);const y=W.outcome(3,t,0,law);
      const m=E.grade(law,x=>x.a===obs.a&&x.b===obs.b&&x.c===obs.c?y:.5);
      assert.equal(m.brier,7/32);
    }
  }
  assert.equal(JSON.stringify(s),before);
});

test('只向选中台查询一次，先预测后揭示。未选台没有写入证据',()=>{
  const s=A.create();
  for(let k=0;k<128;k++){
    const calls=[]; const {j}=A.intent(s); const old=s.sites.map(r=>r.rows.slice());
    A.runOne(s,'active',ch=>{calls.push(ch);return bitset(k%8);},(ch,p)=>{assert.equal(p,A.predict(s,j,bitset(k%8)));calls.push(ch);return k%2;});
    assert.deepEqual(calls,[j,j]);for(let i=0;i<3;i++)if(i!==j)assert.deepEqual(s.sites[i].rows,old[i]);
  }
});

test('超界参数、带答案的感知、伪造动作、过期动作都拒绝',()=>{
  for(const bad of [{seed:0},{seed:1.1},{fork:192},{join:384},{end:4097},{alternative:'z'},{mode:'boss'}])assert.throws(()=>B.options(bad));
  assert.throws(()=>B.twins({},71));assert.throws(()=>B.twins({},384));
  const s=A.create(),act=A.intent(s),copy=A.snapshot(s);
  for(const bad of [{...probe[0],law:'a'},null,{a:1,b:0,c:2},{a:1,c:0}])assert.throws(()=>A.commit(s,act,bad,0));
  assert.throws(()=>A.commit(s,{...act,j:2},probe[0],0));assert.throws(()=>A.commit(s,act,probe[0],2));assert.deepEqual(s,copy);
  A.commit(s,act,probe[0],0);assert.throws(()=>A.commit(s,act,probe[0],0));
});

test('冻结学习保持机会水平；固定访问顺序不受反馈诱导',()=>{
  const z=B.twins({mode:'frozen'});
  for(const life of z.lives)for(const row of life.rows)assert.deepEqual(row.probe,Array(8).fill(.5));
  const q=B.twins({mode:'even'});
  for(let i=0;i<384;i++)for(const l of q.lives)assert.equal(l.rows[i].j,i%3);
});

test('闭环重放和状态交换可定位差异：只交换学习状态，下一次决定也随之重放',()=>{
  const data=B.twins({seed:42});
  for(const i of [0,1]){
    const moved=B.play(data.o,1-i,A.snapshot(data.lives[i].atJoin),384);
    assert.deepEqual(moved.rows,data.lives[i].rows.slice(192));
    assert.deepEqual(moved.state,data.lives[i].end);
  }
});

test('长测：各台有机会被访问，状态有界、无非法概率、无非数值，无外部大模型',()=>{
  for(const seed of [1,12097,0x7fffffff]){
    const o=B.options({seed,end:4096});const s=A.create();
    for(let i=0;i<o.end;i++){
      const r=B.next(o,s,1);
      assert.equal(r.counts.reduce((a,b)=>a+b),i+1);assert(r.probe.every(p=>p>=0&&p<=1));
      for(const c of s.sites){assert(c.rows.length<=64&&c.rows.every(x=>x>=0&&x<=15));assert(c.v<512&&c.v>=0&&c.wait<64);}
    }
    assert(s.sites.every(c=>c.n>0));
  }
});

test('同线索重复校准：单次意外不清空，短期内第二次反例才重建，并保留其他台',()=>{
  const s=A.create();
  for(let i=0;i<64;i++){const x=probe[i%8];A.commit(s,A.intent(s,'hold'),x,x.a);}
  assert.equal(s.sites[0].mask,4);
  const saved=JSON.stringify(s.sites[0].rows);
  const first=A.commit(s,A.intent(s,'hold'),probe[0],1);assert(first.wrong&&!first.revision);assert.equal(first.epoch,0);
  const again=A.commit(s,A.intent(s,'hold'),probe[0],1);assert(again.wrong&&again.revision);assert.equal(again.epoch,1);
  assert.deepEqual(s.sites[0].rows,[1,1]);assert.equal(JSON.parse(saved).length,64);
  for(let i=1;i<3;i++)assert.equal(s.sites[i].rows.length,0);
});

test('日志中所有预测按当时可见的历史独立还原，不读取未来',()=>{
  const s=A.create();
  for(const row of quick.lives[1].rows){
    const a=A.intent(s);const x=probe[row.code];assert.equal(row.j,a.j);assert.equal(row.p,A.predict(s,a.j,x));
    A.commit(s,a,x,row.y);assert.deepEqual(A.probe(s,0),row.probe);
  }
  assert.deepEqual(s,quick.lives[1].end);
});
