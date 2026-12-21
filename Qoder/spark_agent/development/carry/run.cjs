'use strict';
// node run.cjs pilot | lock | run | verify    (only the local computer)
const W=require('./world.cjs'), A=require('../archive.cjs'), assert=require('node:assert/strict');
const fs=require('node:fs'),zlib=require('node:zlib');
const src=['carry/actor.cjs','carry/world.cjs','carry/run.cjs','carry/check.py','agency.js','habitat.js','credit.js','student.js','school.js','english.js','check_inquiry.js','scientist.js','inquiry_world.js','retention.js','transfer.js','plastic.js','../neuro/circuit.js'];
const pre=730101, pilotN=32, bases=[741001,751001];
const spec={
  scope:'电脑副本，非 FPGA。新建的两种用途任务，不是英语理解或自由产生目标的证明。',
  samples:'每个环境先导 32 对。主试、竞争环境复验各用一批全新种子；按先导主效应标准差取较大值，目标区间半宽 0.035；向上取整为 64 的倍数，最低 256，最高 1024。不提前停止或剔除失败个体。',
  clock:'首次强制接触前用 habitat.condition 建立 4 种历史。0、1 两个首次猜测均在揭晓前锁定。每个分支有 24 次自主接触；其后永远关闭原始信号直达选择的通路。每场 64 次机会；所有位置机会均等，含绕行。最后 32 次的目标站自选率为主指标。',
  tasks:'感知器事先提取形状，具体二元含义逐种子随机；测试换装饰，不声称学会新形状。3个站任意选或绕行。到达耗时1，走错3，绕行2；所有成本按同一规则折算为比绕行省的时间，两次选择后入账。练习不付报酬。第一场仅实际到达才看到对应货架上的新工具提示；第二场所有人都有同样的工具选择。场景和动机规则由程序提供。',
  controls:'用不同种子复验时增加一个真实竞争通道。相同开放方向、代价及图形频数，打乱图形与方向的对应；临时阻断目标或无关读取；屏蔽货架；原样及乱序回放实际省时序列；工具继续有效或失效。',
  endpoints:'主分析：正向校准且首次猜对。有信号减中性的后期重返率，在有用条件与打乱条件之差（DID）。所有对照都按配对个体计数。其余历史和猜错不用于挑选方向。报告配对差均值及均值±1.96个标准误，区间为描述性，不把多项指标当独立显著性检验。',
  gates:'两环境须分别满足。方向：早期正向史猜对效应下限>0、猜错上限<0，反向史相反；无关史猜对绝对均差<2次，空白史两组完全相同。C1：换装饰识别率差下限>0.02；有用比遮挡目标每步多省时间下限>0.05。C2：DID 下限>0.03，目标遮挡和乱序回放相对完整的差异缩小量下限>0.03，无关遮挡差异的区间在±0.08内。C3：第二表技能差下限>0.02、工具DID下限>0.03、移走第一用途使此DID下降的下限>0、无新观察则差为零、失效后重返下降下限>0.03。若原样回放仍完全复制选择，拒绝已理解自身因果作用的强结论。',
  trace:'每行一个种子。head.raw 为25字节，首个强制接触和24次练习：低2位站号、猜测位、真值位、高4位形状。其余 raw 为每步4字节，第一字节为站号、动作、真值、实际省时+1、收到反馈+1（各2/1/1/2/2位）；第二形状，第三为有货架观察时的128+标签×32+形状，第四阻断掩码。base64。每个分支含起止状态摘要；完整刺激可由种子重建。'
};
function simulate(seed,variant,example=false){
  const w=W.world(seed,variant), r={seed,variant,target:w.target,rival:w.rival,tape:W.digest(w),arms:{}};
  for(const h of W.histories){
    const credit=W.credits(w,h), block=r.arms[h]={};
    for(const guess of [0,1]){
      const pair={};
      for(const s of [false,true]){
        const detail=h==='positive', log=[];
        const result=W.branch(w,credit,guess,s,detail,example&&s&&detail?e=>log.push(e):null);
        pair[s?'on':'off']=result;
        if(example&&s&&detail&&result.head.right)r.example=log;
      }
      assert.equal(pair.on.head.right,pair.off.head.right);
      if(h==='blank')assert.deepEqual(pair.on,pair.off);
      const key=pair.on.head.right?'right':'wrong';assert(!block[key]);block[key]=pair;
    }
  }
  return r;
}
function stats(arr){
  const m=A.mean(arr),sd=Math.sqrt(arr.reduce((v,x)=>v+(x-m)**2,0)/(arr.length-1)),d=1.96*sd/Math.sqrt(arr.length);
  return {...A.paired(arr),sd,lo:m-d,hi:m+d};
}
function summarize(rows){
  const by=fn=>stats(rows.map(fn)),s={};
  for(const h of W.histories)for(const k of ['right','wrong']){
    const col=(key,f,d=1)=>by(r=>{const t=r.arms[h][k];return (t.on[key][f]-t.off[key][f])/d});
    s[h+'_'+k]={practice:col('head','visits'),skill:col('head','skill'),
      did:by(r=>{const {on,off}=r.arms[h][k];return ((on.use.late-off.use.late)-(on.shuffle.late-off.shuffle.late))/(W.N/2)})};
  }
  const metric=fn=>by(r=>{const {on,off}=r.arms.positive.right;return fn(on,off)});
  const diff=(a,b,k)=>a[k].late/a[k].offered-b[k].late/b[k].offered;
  const gaps=(k,l)=>metric((a,b)=>diff(a,b,k)-diff(a,b,l));
  const primary=s.positive_right;
  const tests={skill:primary.skill, time:metric(a=>(a.use.total-a.cut.total)/W.N),
    route:primary.did, cut:gaps('use','cut'), sham:gaps('use','sham'),yoke:gaps('use','yoked'),
    shelf:metric((a,b)=>a.use.toolSkill-b.use.toolSkill),tools:gaps('tools','decoyTools'),
    path:metric((a,b)=>diff(a,b,'tools')-diff(a,b,'decoyTools')-diff(a,b,'fromShuffle')+diff(a,b,'bothShuffle')),
    noLesson:metric((a,b)=>diff(a,b,'noLesson')),cutTools:gaps('tools','cutTools'),shamTools:gaps('tools','shamTools'),
    removal:metric(a=>a.kept.late/a.kept.offered-a.removed.late/a.removed.offered)};
  const table={};
  for(const k of Object.keys(rows[0].arms.positive.right.on).filter(k=>!['head','replaySame'].includes(k))){
    const v=arm=>A.mean(rows.map(r=>{const z=r.arms.positive.right[arm][k];return z.late/z.offered}));
    table[k]={signal:v('on'),neutral:v('off'),delta:metric((a,b)=>diff(a,b,k))};
  }
  const exact=rows.filter(r=>r.arms.positive.right.on.replaySame&&r.arms.positive.right.off.replaySame).length;
  const g=tests;
  const gates={direction:primary.practice.lo>0&&s.positive_wrong.practice.hi<0&&s.reverse_right.practice.hi<0&&s.reverse_wrong.practice.lo>0&&Math.abs(s.unrelated_right.practice.mean)<2&&s.blank_right.practice.equal===rows.length,
    C1:g.skill.lo>.02&&g.time.lo>.05,
    C2:g.route.lo>.03&&g.cut.lo>.03&&g.yoke.lo>.03&&g.sham.lo>-.08&&g.sham.hi<.08,
    C3:g.shelf.lo>.02&&g.tools.lo>.03&&g.path.lo>0&&g.noLesson.equal===rows.length&&g.removal.lo>.03};
  return {n:rows.length,history:s,table,tests,exactReplayIdenticalPairs:exact,gates};
}
function conduct(start,n,v){
  const t=Date.now(),rows=[];
  for(let i=0;i<n;i++){
    rows.push(simulate(start+i,v,!i));
    if((i+1)%128===0)console.log('environment',v,'pairs',i+1,'/',n,((Date.now()-t)/1000).toFixed(1),'s');
  }
  const summary=summarize(rows);
  console.log(v,n,summary.gates, 'exact',summary.exactReplayIdenticalPairs,'ms',Date.now()-t);
  console.table(Object.fromEntries(Object.entries(summary.tests).map(([k,v])=>[k,[v.mean,v.lo,v.hi].map(n=>+n.toFixed(4))])));
  return {rows,summary};
}
function archive(name,sets,mode){
  const summaries=sets.map(x=>x.summary),logs=sets.map(x=>x.rows),buf=Buffer.from(JSON.stringify(logs));
  const p=A.file('carry/'+name+'.json.gz');
  if(!fs.existsSync(p)&&mode!=='verify')fs.writeFileSync(p,zlib.gzipSync(buf),{flag:'wx'});
  assert.equal(A.hash(zlib.gunzipSync(fs.readFileSync(p))),A.hash(buf));
  const evidence={source:'CPU only / synthetic',file:name+'.json.gz',rawSHA:A.hash(buf),summaries,
    reproduced:Object.fromEntries(Object.keys(summaries[0].gates).map(k=>[k,summaries.every(s=>s.gates[k])])),
    agency:'Not established. Replayed feedback tests synchronization, not subjective motivation or self-authored goals.'};
  if(mode==='verify'){
    assert.deepEqual(A.json('carry/'+name+'_results.json'),{plan:A.digest('carry/'+name+'_plan.json'),...evidence});
    console.log('Replayed every branch, exact match:',A.hash(buf));
  }else A.save('carry/'+name,evidence);
}
function main(mode){
  assert(['pilot','lock','run','verify'].includes(mode),'pilot | lock | run | verify');
  const pilotPins=['carry/actor.cjs','carry/world.cjs',...src.slice(4),'archive.cjs'];
  const pilot={source:'exploratory CPU only',start:[pre,pre+100],n:pilotN,
    pins:Object.fromEntries(pilotPins.map(f=>[f,A.digest(f)]))};
  if(mode==='pilot'){
    A.retain('carry/pilot_plan.json',pilot);
    archive('pilot',pilot.start.map((s,i)=>conduct(s,pilotN,i)),mode);return;
  }
  assert.deepEqual(A.json('carry/pilot_plan.json'),pilot);
  const p=A.json('carry/pilot_results.json');assert.equal(p.plan,A.digest('carry/pilot_plan.json'));
  const sd=Math.max(...p.summaries.map(x=>x.tests.route.sd));
  const n=Math.min(1024,Math.max(256,64*Math.ceil((1.96*sd/.035)**2/64)));
  const design={...spec,firstSeed:bases,n,pilotSHA:A.digest('carry/pilot_results.json')};
  console.log('planned n per environment',n);
  if(!A.plan('carry/confirm',src,design))return;
  archive('confirm',bases.map((s,i)=>conduct(s,n,i)),mode);
}
if(require.main===module)main(process.argv[2]);
module.exports={simulate,summarize};
