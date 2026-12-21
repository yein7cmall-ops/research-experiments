'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const C = require('./circuit.js');
const L = require('./lab.js');
const W = require('../growth/world.js');
const eq = assert.deepStrictEqual;
const x = {a: 0, b: 1, c: 1};
const tick = (s, y, opts) => C.observe(s, () => x, () => y, opts);
const weights = s => s.sites.map(r => r.weights);
const active = pre => pre.flatMap((t, i) => t < 0 ? [] : [[C.labels[i], t]]);
const close = (a,b) => assert.ok(Math.abs(a-b) < 1e-12, `${a} != ${b}`);

test('八个地址：直线互斥，只有同时到达的两路激活对应树突', () => {
  for (let a of [0,1]) for (let b of [0,1]) for (let c of [0,1]) {
    const input = {a,b,c};
    const direct = [[`A${a}`,0],[`B${b}`,2],[`C${c}`,4]];
    const pairs = [[`A${a}·B${b}`,4],[`A${a}·C${c}`,4],[`B${b}·C${c}`,4]];
    eq(active(C.encode(input,true)), [...direct,...pairs]);
    eq(active(C.encode(input,false)), direct);
    eq(active(C.encode(input,true,[0,0,0])), direct);
    eq(active(C.encode(input,true,[4,1,0])), [...direct,pairs[1]]);
  }
  assert.throws(() => C.encode({...x,y:1},true));
  assert.throws(() => C.encode({...x,c:2},true));
});

test('先决胜再感知，反馈取得写入前的实际预测；运动全阻断无回调、无推进', () => {
  const s = C.init(); s.sites[2].weights[0] = 1024;
  const before = structuredClone(s);
  const idle = C.observe(s, assert.fail, assert.fail, {blockMotor:7});
  eq([idle.idle,idle.j,idle.motor.latencies], [true,null,Array(3).fill(C.quiet)]);
  eq(s,before);
  const expected = C.response(before,2,x);
  assert.ok(expected.p > .5);
  const calls = [];
  const row = C.observe(s, j => {
    eq(j,2); calls.push('sense'); return x;
  }, (j,p) => {
    eq(calls,['sense']); eq([j,p],[2,expected.p]); eq(s,before);
    calls.push('feedback'); return 0;
  }, {blockMotor:3});
  eq(calls,['sense','feedback']); eq(row.read,expected); eq(row.p,expected.p);
  eq(row.weights,before.sites[2].weights); assert.notDeepEqual(row.updated,row.weights);
});

test('三位开关独立控制疲劳抑制、树突与放电模型', () => {
  eq(C.init().flags,{homeo:true,dendrite:true,hh:true});
  assert.throws(() => C.init({hh:1})); assert.throws(() => C.init({other:true}));
  assert.throws(() => L.params({code:8}));
  for (let code=0; code<8; code++) {
    const s = C.init(L.flagBits(code));
    const homeo = !!(code&1), dendrite = !!(code&2), hh = !!(code&4);
    eq(s.flags,{homeo,dendrite,hh});
    s.sites[0].weights[7] = 1024; // A0·B1
    const first = tick(s,1);
    eq(first.p > .5,dendrite);
    eq(first.motor.latencies[0],C.times(hh)[10]);
    eq(first.read.latencies,first.read.drive.map(d => C.times(hh)[d]));
    eq(s.sites[0].fatigue > 0,homeo);
    eq(C.race(s).drive[0] < first.motor.drive[0],homeo);
  }
  assert.notEqual(C.times(true)[10],C.times(false)[10]);
});

test('稳态负反馈：快慢读出反向调节，双路共移；休息后疲劳衰减', () => {
  for (const bias of [-3,2]) {
    const s = C.init(); s.sites[0].outputBias = bias;
    const row = tick(s,1);
    eq(row.p,.5); eq(row.bias,bias + (bias<0 ? 1 : -1));
    const fatigue = s.sites[0].fatigue;
    tick(s,0,{blockMotor:1}); assert.ok(s.sites[0].fatigue < fatigue);
  }
  const s = C.init({homeo:false});
  s.sites[0].outputBias = 2; s.sites[0].fatigue = 100;
  const row = tick(s,1);
  eq(row.read.drive,[14,14]); eq(row.motor.drive,[10,10,10]); eq(row.bias,2);
});

test('双路放电先后决定概率；单路阻断翻转方向，双静默中性且不写', () => {
  for (const hh of [true,false]) {
    const s = C.init({hh}); s.sites[0].weights[0] = 1024;
    const before = structuredClone(s);
    for (const mask of [0,1,2,3]) {
      const r = C.response(s,0,x,{blockReadout:mask});
      const [dark,light] = r.latencies;
      eq(dark===C.quiet,!!(mask&1)); eq(light===C.quiet,!!(mask&2));
      close(r.p,1/(1+Math.exp(6*(light-dark)/(dark+light))));
      close(C.decode([light,dark]),1-r.p);
      eq(Math.sign(r.p-.5),[1,1,-1,0][mask]);
    }
    eq(s,before);
    const row = tick(s,0,{blockReadout:3});
    eq(row.p,.5); eq(weights(s),weights(before)); eq(row.bias,0);
  }
});

test('只有获选站点的活跃突触按误差符号更新，输入、读出、施教断线可区分', () => {
  for (const y of [0,1]) {
    const s = C.init(); const row = tick(s,y);
    const live = [0,3,5,7,11,17];
    for (const [j,site] of s.sites.entries()) site.weights.forEach((w,i) => {
      eq(Math.sign(w),j===0 && live.includes(i) ? 2*y-1 : 0);
    });
    eq(row.updated,s.sites[0].weights);
  }
  for (const key of ['cutInput','cutRead','cutTeach','freeze']) {
    const s = C.init(); s.sites[0].weights[0] = 1024;
    const normal = C.response(s,0,x);
    const row = tick(s,0,{[key]:true});
    eq(row.read.pre,key==='cutInput' ? Array(18).fill(-1) : normal.pre);
    if (key==='cutRead' || key==='cutInput') eq(row.p,.5);
    else { eq(row.read,normal); eq(row.bias,0); }
    // 断读仅检验当前预测，不预设它也应禁止学习。
    if (key!=='cutRead') eq(row.updated,row.weights);
  }
});

test('冻结写入时，预测误差大小仍能经回传改变下一场竞争；断回传保留旧迹衰减', () => {
  const run = (y,cutReturn) => {
    const s = C.init(); s.sites[0].weights[0] = 2048; s.sites[0].curiosity = 16;
    const row = tick(s,y,{freeze:true,cutReturn});
    eq(row.updated,row.weights); eq(row.bias,0);
    eq(row.trace,s.sites[0].curiosity);
    return {row,motor:C.race(s)};
  };
  const wrong = run(0,false), right = run(1,false), cut = run(0,true);
  eq(wrong.row.read,right.row.read); eq(wrong.row.read,cut.row.read);
  assert.ok(wrong.row.p>.9); eq(cut.row.trace,12); eq(right.row.trace,12);
  assert.ok(wrong.row.trace>right.row.trace);
  assert.ok(wrong.motor.drive[0]>right.motor.drive[0]); eq(right.motor,cut.motor);
  assert.notEqual(wrong.motor.j,cut.motor.j);
});

const twin = L.run({},1);
const index = 122;
test('两个个体共享前72步，各自从快照逐步重放；分支、相邻快照及探针隔离', () => {
  const control = L.run({},0);
  eq(control.rows.slice(0,72),twin.rows.slice(0,72));
  eq(control.states.slice(0,73),twin.states.slice(0,73));
  assert.notDeepEqual(control.states[192],twin.states[192]);
  for (const run of [control,twin]) {
    eq([run.rows.length,run.states.length],[384,385]);
    const s = C.copy(run.states[72]);
    for (let t=72;t<384;t++) {
      const row = L.step(s,run.o,run.side);
      eq(s,run.states[t+1]);
      eq({...row,probe:L.probe(s,0)},run.rows[t]); eq(s,run.states[t+1]);
      eq(row.weights,run.states[t].sites[row.j].weights);
      if (row.j===0) {
        const law = t>=192 ? 'a^b' : run.side ? 'b' : 'a';
        eq(row.y,W.outcome(42,t,0,law));
      }
    }
  }
  const edited = L.run({},1,index);
  eq(edited.states.slice(0,index+1),twin.states.slice(0,index+1));
  eq(edited.rows[index].read,twin.rows[index].read);
  eq(edited.rows[index].y,1-twin.rows[index].y);
  assert.notDeepEqual(edited.states[index+1],twin.states[index+1]);
  const before = structuredClone(twin.states[72]);
  control.states[72].sites[0].weights[0]++; edited.states[72].sites[0].weights[1]++;
  eq(twin.states[72],before); eq(control.states[71],twin.states[71]);
});

test('实验室七种拆线均从原行动前重放，不污染参考个体', () => {
  const saved = structuredClone(twin);
  const ref = twin.rows[index];
  const cuts = {input:{cutInput:true},read:{cutRead:true},feedback:{cutTeach:true},
    action:{blockMotor:1<<ref.j},delay:{delay:[0,0,0]},light:{blockReadout:2},return:{cutReturn:true}};
  for (const [how,opts] of Object.entries(cuts)) {
    const s = structuredClone(saved.states[index]);
    const row = C.observe(s,j=>W.sense(42,index,j),j=>W.outcome(42,index,j,['b','b^c','noise'][j]),opts);
    const result = L.isolate(twin,index,how);
    eq(result,{row,state:s,next:C.race(s).j,probe:L.probe(s,ref.j)});
    if (how==='action') assert.notEqual(row.j,ref.j);
    else eq([row.j,row.x,row.y],[ref.j,ref.x,ref.y]);
    if (how==='feedback') eq(row.updated,ref.weights);
    if (how==='light') assert.ok(row.p<.5);
  }
  const i = twin.rows.findIndex(r=>Math.abs(r.y-r.p)>.9);
  assert.ok(i>=0);
  const cut = L.isolate(twin,i,'return').row;
  eq(cut.updated,twin.rows[i].updated); assert.ok(cut.trace<twin.rows[i].trace);
  eq(twin,saved);
});

test('默认第123步全交叉：第126步首次重访，第128步行动分离；只切重访回传即消失', () => {
  const saved = structuredClone(twin);
  eq(L.event(twin),index);
  const site = twin.rows[index].j;
  // 独立构造两个受体，直接使用世界的默认分支规则，不依赖 crossover 的判定。
  const siblings = [0,1].map(y => {
    const s = structuredClone(saved.states[index]);
    const row = C.observe(s,j=>W.sense(42,index,j),()=>y);
    eq([row.j,row.p],[site,twin.rows[index].p]); return s;
  });
  assert.notEqual(siblings[0].sites[site].curiosity,siblings[1].sites[site].curiosity);
  const open = L.crossover(twin,index), cut = L.crossover(twin,index,true);
  for (const result of [open,cut]) {
    eq(result.matrix.length,4);
    for (const agency of [0,1]) for (const learned of [0,1]) {
      const s = structuredClone(siblings[agency]);
      s.sites[site].weights = siblings[learned].sites[site].weights.slice();
      const fixed = structuredClone(weights(s));
      const replay = (t,cutReturn) => C.observe(s,j=>W.sense(42,t,j),
        j=>W.outcome(42,t,j,['b','b^c','noise'][j]),{freeze:true,cutReturn});
      const visits = [replay(123,false).j,replay(124,false).j];
      assert.ok(!visits.includes(site));
      const r = replay(125,result===cut); eq(r.j,site);
      const later = Array.from({length:6},(_,k)=>replay(126+k,true).j);
      eq(weights(s),fixed);
      eq(result.matrix[2*agency+learned],{agency,learned,visits:[...visits,site],at:125,
        j:site,x:r.x,p:r.p,y:r.y,times:r.read.latencies,later});
    }
    for (const m of result.matrix) eq([m.x,m.y],[result.matrix[0].x,result.matrix[0].y]);
    for (const i of [0,2]) {
      const [a,b] = result.matrix.slice(i,i+2);
      assert.ok(b.p>a.p); eq(a.later[0],b.later[0]);
      if (result===open) assert.notEqual(a.later[1],b.later[1]);
      else eq(a.later,b.later);
    }
    eq(result.match,true); eq(result.useful,result===open);
    eq(result.diffs,result===open ? [1,1] : [-1,-1]);
  }
  eq(twin,saved);
});
