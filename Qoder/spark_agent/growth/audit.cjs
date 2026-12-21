// node audit.cjs lock  (once on untouched version); node audit.cjs  replays the original comparisons.
'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const B=require('./branch.js'),Brain=require('./brain.js'), Exam=require('./exam.js');
const home=s=>path.join(__dirname,s);
const sha=name=>crypto.createHash('sha256').update(fs.readFileSync(home(name))).digest('hex');
const sources=['brain.js','world.js','exam.js','branch.js','audit.cjs'];
const trials=48, modes=['active','even','fixed','frozen'];
const conditions=[['b','a^b'],['!a','a^b'],['b','a'],['!a','a']];
const spec={version:1,defaults:B.defaults,trials,seed:'7101..7148; same exogenous coordinates across conditions',modes,conditions,
  hypothesis:'一段受控经历能改变预测，同一组新证据又能推翻它。世界甲始终先学 A，乙中段学 B 或非 A。两者末段共同改为 A 与 B 不同，或共同回归 A。没有未来标签反馈。',
  outcome:'首要结果：共同末段前 96 步，每步动作前，在实验台 1 对全部八种线索的 Brier 误差求均值；每种条件内平均两条分支，再等权平均四个条件，每个种子给一个差。越低越好。独立考卷只是全状态读数，和训练状态有重叠，不是未见任务。',
  comparisons:'轮流分配+同学习器、同主动策略+不触发版本重建（仍有64条滚动窗口）为两项主对照；冻结学习仅作通路检查。配对重抽样种子 10000 次，随机种子2919，两项各取1.25%和98.75%分位；区间只反映合成种子。两个下界都超过0.01且非干预台终点平均误差各自不比轮流增加0.01以上才考虑继续验证。不是用户认可的价值阈值，不代表正式竞赛。',
  diagnostics:'披露分支期末及两个终点的差异；观察到不同 ≠ 变好。检查稳定台、不可预测台、重放、状态隔离、单事件可追溯。同种子内的分支、步骤及条件不算独立重复。工程门与研究门分开。',
  pins:Object.fromEntries(sources.map(s=>[s,sha(s)]))};
function put(name,data){const v=JSON.stringify(data,null,2)+'\n';if(fs.existsSync(home(name)))assert.equal(crypto.createHash('sha256').update(v).digest('hex'),sha(name),name+' differs');else fs.writeFileSync(home(name),v,{flag:'wx'});}
const mean=a=>a.reduce((x,y)=>x+y,0)/a.length;
function run(o){
  const {lives}=B.twins(o), [a,b]=lives.map(l=>l.rows), during=o.join-1;
  assert.deepEqual(a.slice(0,o.fork),b.slice(0,o.fork));
  const avg=f=>mean(lives.map((l,s)=>f(l,s)));
  const r={separation:B.distance(a[during],b[during]),remaining:B.distance(a.at(-1),b.at(-1)),
    former:avg((l,s)=>B.evaluate(l.rows[during],s===0?'a':o.alternative).brier),
    first:avg(l=>mean(l.rows.slice(during,during+96).map(z=>B.evaluate(z,o.future).brier))),
    last:avg(l=>B.evaluate(l.rows.at(-1),o.future).brier),
    stable:avg(l=>Exam.grade('b^c',x=>Brain.predict(l.end,1,x)).brier),
    noiseExcess:avg(l=>Exam.grade('noise',x=>Brain.predict(l.end,2,x)).excess),
    observations:avg(l=>l.rows.slice(o.join,o.join+96).filter(v=>v.j===0).length),
    revisions:avg(l=>l.end.sites[0].epoch)};
  for(const v of Object.values(r))assert(Number.isFinite(v));return r;
}
function reduce(rows){return Object.fromEntries(Object.keys(rows[0]).map(k=>[k,mean(rows.map(row=>row[k]))]));}
function interval(z){
  let state=2919;
  const next=()=>{state^=state<<13;state^=state>>>17;state^=state<<5;return (state>>>0)/4294967296;};
  const draw=Array.from({length:10000},()=>mean(z.map(()=>z[Math.floor(next()*z.length)]))).sort((a,b)=>a-b);
  return {gain:mean(z),lower:draw[124],upper:draw[9875],wins:z.filter(v=>v>0).length,ties:z.filter(v=>v===0).length,losses:z.filter(v=>v<0).length};
}
function audit(){
  assert.deepEqual(JSON.parse(fs.readFileSync(home('design.json'),'utf8')),spec);
  const raw=[];
  for(let seed=7101;seed<7101+trials;seed++)for(const [alternative,future] of conditions){
    const details={};for(const mode of modes)details[mode]=run(B.options({seed,mode,alternative,future}));
    raw.push({seed,alternative,future,details});
  }
  const group=rows=>Object.fromEntries(modes.map(m=>[m,reduce(rows.map(r=>r.details[m]))]));
  const total=group(raw),bySeed=Array.from({length:trials},(_,i)=>group(raw.filter(v=>v.seed===i+7101)));
  const strata=conditions.map(([x,y])=>({alternative:x,future:y,average:group(raw.filter(v=>v.alternative===x&&v.future===y))}));
  const gain=Object.fromEntries(['even','fixed'].map(m=>[m,interval(bySeed.map(k=>k[m].first-k.active.first))]));
  const gates={beatsBoth:Object.values(gain).every(z=>z.lower>.01),stable:total.active.stable-total.even.stable<=.01,noise:total.active.noiseExcess-total.even.noiseExcess<=.01};
  const out={protocol:sha('design.json'),total,strata,gain,gates,advance:Object.values(gates).every(Boolean),raw};
  put('audit.json',out);console.table(total);console.table(gain);console.log(gates,'advance?',out.advance,'sha256',sha('audit.json'));
}
if(process.argv[2]==='lock'){assert(!fs.existsSync(home('audit.json')));put('design.json',spec);console.log('design:',sha('design.json'));}
else audit();
