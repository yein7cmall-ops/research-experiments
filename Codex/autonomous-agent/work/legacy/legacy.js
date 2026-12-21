/* 在浏览器中直接加载，或用 Node.js 执行本文件。零依赖。 */
'use strict';
const ProbeModel = (() => {
  const impulses = [-1, -0.5, 0, 0.5, 1];
  const operators = ['−', '+', '×'];
  const widths = [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.65, 0.8, 1, 1.2, Infinity];
  const planNames = ['adaptive','direct','single','pair','fixedGate'];
  function randomSource(seed) {
    let state = seed >>> 0;
    return () => {
      state = (state + 0x6d2b79f5) >>> 0;
      let t = state;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  // 环境。每次试探后小车复位。隐藏质量及传感器偏移不交给拟合器。
  function makeWorld(seed, index, regime = 'shared', amplitude = 0.55) {
    const random = randomSource(Math.imul(seed, 372701) + Math.imul(index, 917573));
    const mass = random() < 0.5 ? 1 : 2;
    const common = (random() * 2 - 1) * amplitude;
    const readings = impulses.map(force => {
      const independent = (random() * 2 - 1) * amplitude;
      const jitter = (random() * 2 - 1) * 0.04;
      const bias = regime === 'clean' ? 0 : regime === 'independent' ? independent : common;
      return force / mass + bias + jitter;
    });
    return {
      read: i => readings[i],
      attempt: shot => Math.abs(shot / mass - 1) < 0.12,
      randomShot: random() < 0.5 ? 1 : 2,
      reveal: () => ({mass, readings, common: regime === 'shared' ? common : null})
    };
  }
  function trainingData(seed, start, count, regime, amplitude) {
    return Array.from({length:count}, (_, i) => {
      const world = makeWorld(seed, start + i, regime, amplitude);
      const shot = world.randomShot;
      // 这个极简世界中两个正式动作恰有一个成功，因此失败可反推出另一个动作。
      const label = world.attempt(shot) ? shot : 3 - shot;
      return {x:impulses.map((_,j) => world.read(j)), label};
    });
  }
  function combine(a, b, op) {
    if (op === '−') return a - b;
    if (op === '+') return a + b;
    if (op === '×') return a * b;
    throw new Error('未知运算');
  }
  function classify(rule, x) {
    return x < rule.threshold ? rule.left : 3 - rule.left;
  }
  // 从样本中枚举阈值和方向。每侧需有训练支持，空模型单独参加选择。
  function fitRule(rows, feature) {
    const pairs = rows.map(row=>[feature(row.x),row.label]).sort((a,b)=>a[0]-b[0]);
    const n = pairs.length;
    const ones = pairs.reduce((s,p)=>s+(p[1]===1),0);
    let best = {errors:Infinity};
    let leftOnes = 0;
    for(let k=1;k<n;k++){
      if(pairs[k-1][1]===1) leftOnes++;
      if(k<8 || n-k<8 || pairs[k-1][0]===pairs[k][0]) continue;
      const wrong = k - leftOnes + ones - leftOnes;
      const errors = Math.min(wrong, n-wrong);
      if(errors < best.errors){
        best = {threshold:(pairs[k-1][0]+pairs[k][0])/2, left:wrong<=n-wrong?1:2, errors};
      }
    }
    if(!Number.isFinite(best.threshold)) throw new Error('样本缺少可区分读数');
    return best;
  }
  // 实际执行时，模型仅可请求传感器读数。先检查停止条件，再决定是否访问第二个值。
  function decide(plan, read) {
    if(plan.kind==='direct') return {shot:plan.shot, count:0};
    const a = read(plan.first);
    const firstShot = classify(plan.firstRule,a);
    const distance = Math.abs(a-plan.firstRule.threshold);
    if(plan.kind==='single' || distance > plan.band) return {shot:firstShot,count:1,a,distance};
    const b = read(plan.second);
    const value = combine(a,b,plan.op);
    return {shot:classify(plan.secondRule,value),count:2,a,b,distance,value,firstShot};
  }
  function candidateLibrary(train, validation) {
    const countOnes = train.reduce((s,r)=>s+(r.label===1),0);
    const candidates = [];
    const direct={kind:'direct',shot:countOnes*2>=train.length?1:2};
    function add(plan, errors, probes) {
      candidates.push({...plan,errorRate:errors/validation.length,meanProbes:probes/validation.length});
    }
    add(direct,validation.filter(r=>r.label!==direct.shot).length,0);
    const firstRules=impulses.map((_,i)=>fitRule(train,x=>x[i]));
    for (const [first,firstRule] of firstRules.entries()) {
      const basic={first,firstRule};
      const initial=validation.map(row=>({
        value:row.x[first],
        distance:Math.abs(row.x[first]-firstRule.threshold),
        error:Number(classify(firstRule,row.x[first])!==row.label)
      }));
      const firstErrors=initial.reduce((sum,r)=>sum+r.error,0);
      add({...basic,kind:'single'},firstErrors,validation.length);
      for (const second of impulses.keys()) {
        if(first===second) continue;
        for (const op of operators) {
          const feature=x=>combine(x[first],x[second],op);
          const secondRule=fitRule(train,feature);
          const deltas = widths.map(()=>0);
          const extra = widths.map(()=>0);
          for (const [i,row] of validation.entries()) {
            const bandIndex=widths.findIndex(w=>initial[i].distance<=w);
            deltas[bandIndex]+=Number(classify(secondRule,feature(row.x))!==row.label)-initial[i].error;
            extra[bandIndex]++;
          }
          let errors=firstErrors,probes=validation.length;
          for (const [i,band] of widths.entries()) {
            errors+=deltas[i];
            probes+=extra[i];
            add({...basic,kind:'pair',second,op,band,secondRule},errors,probes);
          }
        }
      }
    }
    return candidates;
  }
  function train(seed=1, regime='shared', amplitude=0.55) {
    const fit=trainingData(seed,0,600,regime,amplitude);
    const validation=trainingData(seed,600,400,regime,amplitude);
    return candidateLibrary(fit,validation);
  }
  function select(candidates, price) {
    function best(eligible){
      let winner, minimum=Infinity;
      for(const plan of candidates){
        if(!eligible(plan)) continue;
        const loss=plan.errorRate+price*plan.meanProbes;
        if(loss<minimum-1e-12 || (Math.abs(loss-minimum)<1e-12 && plan.meanProbes<winner.meanProbes)){
          winner=plan;
          minimum=loss;
        }
      }
      return winner;
    }
    const fixed = p=>p.kind==='pair' && p.first===4 && p.second===0 && p.op==='−';
    return {
      adaptive:best(()=>true),
      direct:best(p=>p.kind==='direct'),
      single:best(p=>p.kind==='single'),
      pair:best(p=>fixed(p) && p.band===Infinity),
      fixedGate:best(p=>fixed(p)||p.kind==='direct'||(p.kind==='single'&&p.first===4))
    };
  }
  function test(seed, plans, price, regime='shared', amplitude=0.55, n=1200) {
    const results = {};
    for(const key of planNames) results[key]={misses:0,probes:0,twice:0};
    for(let i=0;i<n;i++){
      const world=makeWorld(seed,1000+i,regime,amplitude);
      for(const key of planNames){
        const decision=decide(plans[key],world.read);
        const row=results[key];
        row.misses+=Number(!world.attempt(decision.shot));
        row.probes+=decision.count;
        row.twice+=Number(decision.count===2);
      }
    }
    for(const row of Object.values(results)){
      row.error=row.misses/n;
      row.mean=row.probes/n;
      row.loss=(row.misses+price*row.probes)/n;
    }
    return results;
  }
  function summarize(seeds=24) {
    const tasks=[
      ['clean','clean',0.07],['shared','shared',0.07],['shared','independent',0.07],
      ['independent','independent',0.07],['shared','shared',0.35]
    ];
    const runs=[];
    for(let seed=1;seed<=seeds;seed++){
      const libraries={};
      for(const [training,testing,price] of tasks){
        libraries[training]??=train(seed,training);
        const plans=select(libraries[training],price);
        const metrics=test(seed,plans,price,testing);
        runs.push({seed,training,testing,price,selected:plans.adaptive,metrics});
      }
    }
    const mean=values=>values.reduce((a,b)=>a+b,0)/values.length;
    return {seeds,fit:600,validation:400,test:1200,results:tasks.map(([training,testing,price])=>{
      const subset=runs.filter(r=>r.training===training && r.testing===testing && r.price===price);
      const scores={};
      for(const key of planNames){
        const all=subset.map(r=>r.metrics[key]);
        scores[key]=Object.fromEntries(['error','mean','loss'].map(k=>[k,mean(all.map(row=>row[k]))]));
      }
      const gap=subset.map(r=>r.metrics.adaptive.loss-r.metrics.fixedGate.loss);
      const types={};
      for(const {selected:p} of subset){
        const name=p.kind==='pair'?p.op:p.kind;
        types[name]=(types[name]||0)+1;
      }
      return {training,testing,price,types,scores,pairedDifferenceToFixedGate:mean(gap),
        runsBetterThanFixed:gap.filter(x=>x< -1e-10).length,runsWorseThanFixed:gap.filter(x=>x>1e-10).length};
    }),runs};
  }
  // 在选择集上成绩完全相同时，保留行为不同的并列方案。扰动复核只用既有记录。
  function alternatives(seed, price=0.07) {
    const library=train(seed);
    const {adaptive:initial,fixedGate}=select(library,price);
    const cost=p=>p.errorRate+price*p.meanProbes;
    const peers=library.filter(p=>Math.abs(cost(p)-cost(initial))<1e-12
      && Math.abs(p.meanProbes-initial.meanProbes)<1e-12);
    const rows=trainingData(seed,600,400,'shared',0.55);
    const random=randomSource(7831 * seed + 4711);
    const stressed=[];
    for (let pass=0;pass<4;pass++) {
      for(const row of rows) stressed.push({
        x:row.x.map(v=>v+(2*random()-1)*0.15),label:row.label
      });
    }
    function stressCost(plan) {
      let total=0;
      for(const row of stressed){
        const decision=decide(plan,j=>row.x[j]);
        total+=Number(decision.shot!==row.label)+price*decision.count;
      }
      return total/stressed.length;
    }
    const sorted=peers.map(plan=>({plan,cost:stressCost(plan)})).sort((a,b)=>a.cost-b.cost);
    return {initial,reverse:peers.at(-1),robust:sorted[0].plan,fixedGate,peers:peers.length,candidates:peers};
  }
  // 监测器只读已执行动作的成败，无法访问世界类型、时间表或第二套传感器。
  function monitor(initial, backup) {
    const window=[];
    let active=initial;
    let changeAfter=null;
    let step=0;
    return {
      get plan(){return active},
      get changeAfter(){return changeAfter},
      observe(failure) {
        step++;
        window.push(Number(failure));
        if(window.length>24)window.shift();
        if(active!==backup && window.reduce((x,y)=>x+y,0)>=3){
          active=backup;
          changeAfter=step;
        }
      }
    };
  }
  function stream(seed,price=0.07) {
    const options=alternatives(seed,price);
    const watch=monitor(options.initial,options.robust);
    const methods=['initial','reverse','robust','monitor','fixedGate'];
    const phases=[{name:'start',length:240},{name:'shift',length:480},{name:'return',length:240}];
    let step=0;
    for(const phase of phases){
      const totals=Object.fromEntries(methods.map(m=>[m,{miss:0,probes:0}]));
      for(let i=0;i<phase.length;i++){
        const world=makeWorld(seed,3000+step,phase.name==='shift'?'independent':'shared');
        for(const m of methods){
          const answer=decide(m==='monitor'?watch.plan:options[m],world.read);
          const miss=!world.attempt(answer.shot);
          totals[m].miss+=Number(miss);
          totals[m].probes+=answer.count;
          if(m==='monitor')watch.observe(miss);
        }
        step++;
      }
      for(const v of Object.values(totals)){
        v.error=v.miss/phase.length;
        v.loss=(v.miss+v.probes*price)/phase.length;
      }
      phase.totals=totals;
    }
    return {seed,phases,options,changeAfter:watch.changeAfter};
  }
  function streamSummary(start=25,count=24) {
    const runs=Array.from({length:count},(_,i)=>stream(start+i));
    const phases=runs[0].phases.map(({name,length,totals},i)=>{
      const methods={};
      for(const key of Object.keys(totals)) {
        const group=runs.map(r=>r.phases[i].totals[key]);
        methods[key]={error:group.reduce((s,v)=>s+v.miss,0)/(count*length),
          loss:group.reduce((s,v)=>s+v.loss,0)/count};
      }
      return {name,length,methods};
    });
    return {start,count,phases,changes:runs.map(r=>r.changeAfter),runs};
  }
  // 第三批。每辆车至多多读一次。先锁定本次行动，候选的预测只用于下一辆车。
  function liveComparison(options) {
    const initial=options.initial;
    const rivals=options.candidates.filter(p=>p!==initial && p.kind==='pair' &&
      p.first===initial.first && p.band===initial.band)
      .map(plan=>({plan,attempts:0,disagreements:0,advantage:0}));
    let current=initial, mode='watch', turn=0, index=0, alert=null, finished=null;
    const recent=[];
    function step(world){
      turn++;
      const observed=new Map();
      function read(i){
        if(!observed.has(i)) observed.set(i,world.read(i));
        return observed.get(i);
      }
      const main=decide(current,read);
      let rival, alternative;
      if(mode==='compare' && main.count===2){
        rival=rivals[index%rivals.length];
        alternative=decide(rival.plan,read);
        index++;
      }
      const failure=!world.attempt(main.shot);
      if(mode==='watch'){
        recent.push(Number(failure));
        if(recent.length>24) recent.shift();
        if(rivals.length && recent.reduce((a,b)=>a+b,0)>=3){
          mode='compare';alert=turn;
        }
      } else if(rival) {
        rival.attempts++;
        if(alternative.shot!==main.shot){
          rival.disagreements++;
          // 两个动作恰有一个成功。意见相反时，当前动作失败即说明对方正确。
          rival.advantage+=failure?1:-1;
        }
        if(index===12*rivals.length){
          const top=rivals.reduce((a,b)=>a.advantage>=b.advantage?a:b);
          if(top.advantage>=2)current=top.plan;
          mode='closed';finished=turn;
        }
      }
      return {failure,probes:observed.size,extra:observed.size-main.count};
    }
    return {step,report:()=>({alert,finished,switched:current!==initial,rivals,
      selected:current})};
  }
  function comparisonSummary(start=49,count=24){
    const price=0.07;
    const names=['initial','robust','fixedGate','monitor','live'];
    const stages=['start','shift','return','all'];
    function newTotals(){
      return Object.fromEntries(stages.map(s=>[s,Object.fromEntries(names.map(k=>[k,
        {n:0,miss:0,probes:0,extra:0}]))]));
    }
    const overall=newTotals(),runs=[];
    for(let seed=start;seed<start+count;seed++){
      const options=alternatives(seed,price);
      const watch=monitor(options.initial,options.robust);
      const live=liveComparison(options), totals=newTotals();
      for(let i=0;i<960;i++){
        const stage=i<240?'start':i<720?'shift':'return';
        const world=makeWorld(seed,3000+i,stage==='shift'?'independent':'shared');
        for(const name of names){
          let outcome;
          if(name==='live') outcome=live.step(world);
          else {
            const decision=decide(name==='monitor'?watch.plan:options[name],world.read);
            outcome={failure:!world.attempt(decision.shot),probes:decision.count,extra:0};
            if(name==='monitor')watch.observe(outcome.failure);
          }
          for(const collection of [totals,overall]){
            for(const part of [stage,'all']){
              const record=collection[part][name];
              record.n++;
              record.miss+=Number(outcome.failure);
              record.probes+=outcome.probes;
              record.extra+=outcome.extra;
            }
          }
        }
      }
      runs.push({seed,totals,evidence:live.report()});
    }
    for(const stage of stages)for(const name of names){
      const record=overall[stage][name];
      record.loss=(record.miss+price*record.probes)/record.n;
      record.error=record.miss/record.n;
    }
    return {start,count,overall,switches:runs.filter(r=>r.evidence.switched).length,runs};
  }
  return {train,select,makeWorld,decide,test,summarize,impulses,planNames,alternatives,monitor,stream,streamSummary,liveComparison,comparisonSummary};
})();
if(typeof module!=='undefined' && module.exports){
  module.exports=ProbeModel;
  if(require.main===module){
    const results=ProbeModel.summarize();
    const detail=process.argv.includes('--details');
    const online=ProbeModel.streamSummary();
    const comparison=ProbeModel.comparisonSummary();
    const summary={tests:results.results,stream:online.phases,switches:online.changes,
      experiment:comparison.overall,changes:comparison.switches};
    console.log(JSON.stringify(detail?{results,online,comparison}:summary,(_,v)=>v===Infinity?'always':v,2));
  }
}
