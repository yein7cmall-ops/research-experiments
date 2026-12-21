'use strict';
const el=id=>document.getElementById(id);
const num=x=>x.toFixed(3).replace('-','−');
const percent=x=>(x*100).toFixed(2)+'%';
const pulse=i=> (ProbeModel.impulses[i]>0?'+':'')+String(ProbeModel.impulses[i]).replace('-','−');
const action=x=>x===1?'轻推（1）':'重推（2）';
const sources={direct:'直接行动',single:'最佳单测',pair:'每次都做正反差分',fixedGate:'按需固定差分',adaptive:'自动选择测法'};
const textPlan=p=>p.kind==='direct'?'直接行动':p.kind==='single'?'只测一次':'按条件复测';
const row=(a,b)=>'<div class="record"><span>'+a+'</span><strong>'+b+'</strong></div>';
const flow=(a,b)=>'<div class="flow"><h3>'+a+'</h3><p>'+b+'</p></div>';
const formula=s=>'<span class="formula">'+s+'</span>';
function tab(key){
  for(const button of el('tabs').querySelectorAll('button')){
    const selected=button.dataset.key===key;
    button.setAttribute('aria-pressed',String(selected));
    el(button.dataset.key).hidden=!selected;
  }
}
el('tabs').onclick=e=>{if(e.target.dataset.key)tab(e.target.dataset.key)};
for(let i=1;i<=72;i++)el('seed').add(new Option(String(i),String(i)));
let current=5,cacheKey,library,plans,seed;
function refresh(){
  seed=Number(el('seed').value);
  const price=Number(el('price').value);
  el('priceLabel').textContent=price.toFixed(2);
  const key=seed+'-'+el('train').value;
  if(key!==cacheKey){library=ProbeModel.train(seed,el('train').value);cacheKey=key}
  plans=ProbeModel.select(library,price);
  const p=plans.adaptive;
  let s='<div class="hero">'+textPlan(p)+'</div>';
  if(p.kind==='direct'){
    s+=flow('跳过测量','直接选择'+action(p.shot)+'。考虑测量费用后，这个方案在筛选集上的平均损失最低。');
  }else{
    s+=flow('先试推 '+pulse(p.first),'把读数记为 A。若 A 小于 '+num(p.firstRule.threshold)+'，初选'+action(p.firstRule.left)+'，否则选'+action(3-p.firstRule.left)+'。');
    if(p.kind==='pair'){
      const cond=Number.isFinite(p.band)?'当 A 到分界值的距离不超过 '+num(p.band)+' 时再测，否则采用初选动作。':'每辆车都再测一次。';
      s+=flow('决定是否再试推 '+pulse(p.second),cond);
      s+=flow('复测后，用第二个读数 B 重新决定',formula('Z = A '+p.op+' B')+'Z 小于 '+num(p.secondRule.threshold)+' 时选'+action(p.secondRule.left)+'，否则选'+action(3-p.secondRule.left)+'。');
    }else{s+=flow('执行','根据 A 直接选择正式动作。')}
  }
  el('program').innerHTML=s;
  const data=ProbeModel.test(seed,plans,price,el('test').value);
  el('table').innerHTML='<table><thead><tr><th>方案</th><th>失败率</th><th>平均试推</th><th>平均损失</th></tr></thead><tbody>'+
    ProbeModel.planNames.map(k=>'<tr class="'+(k==='adaptive'?'emphasis':'')+'"><td>'+sources[k]+'</td><td>'+percent(data[k].error)+'</td><td>'+data[k].mean.toFixed(2)+'</td><td>'+num(data[k].loss)+'</td></tr>').join('')+'</tbody></table>';
  drawSample();
}
function drawSample(){
  const world=ProbeModel.makeWorld(seed,1000+current,el('test').value);
  const p=plans.adaptive;
  const result=ProbeModel.decide(p,world.read);
  const success=world.attempt(result.shot),mass=world.reveal().mass;
  el('sampleLabel').textContent='测试车 '+(current+1)+' / 1200';
  el('prev').disabled=current===0;
  el('next').disabled=current===1199;
  let s='';
  if(result.count>0)s+=row('第一次读数 A',num(result.a));
  if(p.kind==='pair')s+=row('离首次分界值的距离',num(result.distance)+(result.count===2?' · 再测':' · 停止'));
  if(result.count===2){
    s+=row('第二次读数 B',num(result.b))+row('组合值 Z',num(result.value));
    s+=row('动作变化',result.firstShot===result.shot?'维持初选':action(result.firstShot)+' → '+action(result.shot));
  }
  s+=row('正式动作',action(result.shot));
  s+='<div class="hero '+(success?'':'bad')+'">'+(success?'到达目标':'偏离目标')+'</div><p class="small">动作完成后揭晓，质量为 '+mass+'，实际速度为 '+(result.shot/mass).toFixed(1)+'，目标为 1。此次共付出 '+(Number(!success)+Number(el('price').value)*result.count).toFixed(2)+' 的损失。</p>';
  el('sample').innerHTML=s;
}
function reset(){
  el('train').value='shared';el('test').value='shared';el('price').value='0.07';el('seed').value='28';current=5;refresh();
}
el('prev').onclick=()=>{current=Math.max(0,current-1);drawSample()};
el('next').onclick=()=>{current=Math.min(1199,current+1);drawSample()};
el('restore').onclick=reset;
for(const id of ['train','test','seed'])el(id).onchange=refresh;
el('price').oninput=refresh;
const streamLabels={initial:'原选择顺序',reverse:'并列方案反序选取',robust:'事先用扰动筛选',monitor:'失败积累后换用备用方案',fixedGate:'按需固定差分'};
function graph(){
  const phase=stored.stream[Number(el('period').value)];
  el('periodText').textContent='失败率越低越好。种子 25 至 48，每组在本阶段测试 '+phase.length+' 辆车。每次试推成本 0.07。';
  el('bars').innerHTML=Object.entries(phase.methods).map(([k,v])=>'<div class="chartline"><div class="top"><span>'+streamLabels[k]+'</span><b>'+percent(v.error)+'</b></div><div class="bar"><b style="width:'+v.error*100+'%;background:'+(k==='initial'?'#a85b33':k==='fixedGate'?'#315a79':'#16776b')+'"></b></div></div>').join('');
}
el('period').onchange=graph;
function comparisonTable(){
  const group=stored.experiment[el('comparisonPeriod').value];
  const titles={initial:'沿用原方案',robust:'事前扰动筛选',monitor:'出错后切换备用方案',live:'出错后加测比较',fixedGate:'按需固定差分'};
  el('comparison').innerHTML='<table><thead><tr><th>测法</th><th>失败率</th><th>平均试推</th><th>平均损失</th></tr></thead><tbody>'+
    ['initial','live','monitor','robust','fixedGate'].map(k=>{
      const r=group[k];
      return '<tr class="'+(k==='live'?'emphasis':'')+'"><td>'+titles[k]+'</td><td>'+percent(r.error)+'</td><td>'+(r.probes/r.n).toFixed(2)+'</td><td>'+num(r.loss)+'</td></tr>';
    }).join('')+'</tbody></table>';
  el('liveNote').textContent='所选阶段共 '+group.live.n.toLocaleString('zh-CN')+' 辆车，加测比较额外付出 '+group.live.extra.toLocaleString('zh-CN')+' 次测量。整个过程中，24 组有 '+stored.changes+' 组换了规则。偏差逐次变化时，预设正反差分的方案平均损失最低。';
}
el('comparisonPeriod').onchange=comparisonTable;
function initialTable(){
  const labels=['轻微噪声','同车固定偏差','固定偏差 → 每次变','每次偏差都变','固定偏差 + 高成本'];
  el('initial').innerHTML='<table><thead><tr><th>训练与使用环境</th><th>成本</th><th>失败率</th><th>平均试推</th></tr></thead><tbody>'+stored.tests.map((r,i)=>'<tr><td>'+labels[i]+'</td><td>'+r.price+'</td><td>'+percent(r.scores.adaptive.error)+'</td><td>'+r.scores.adaptive.mean.toFixed(2)+'</td></tr>').join('')+'</tbody></table>';
  const change=stored.stream[1].methods;
  el('conclusion').innerHTML='24 组里有 '+stored.switches.filter(Boolean).length+' 组切换了方案。偏差变化阶段，监测切换的失败率为 <b>'+percent(change.monitor.error)+'</b>，事先做扰动筛选为 <b>'+percent(change.robust.error)+'</b>。这个实验中，增加监测没有超过事先筛选。';
}
el('repeat').onclick=()=>{
  el('repeat').disabled=true;el('state').textContent='正在本地重算…';
  setTimeout(()=>{
    try{
      const first=ProbeModel.summarize(),second=ProbeModel.streamSummary();
      const third=ProbeModel.comparisonSummary();
      const computed={tests:first.results,stream:second.phases,switches:second.changes,experiment:third.overall,changes:third.switches};
      const close=(a,b)=>typeof a==='number'?Math.abs(a-b)<1e-10:
        a===null||typeof a!=='object'?a===b:Object.keys(a).every(k=>close(a[k],b[k]));
      el('state').textContent=close(stored,computed)?'已重算，汇总结果与存档一致。':'已重算，存在差异。当前页面显示存档。';
    }catch(err){el('state').textContent='计算未完成，'+err.message}
    finally{el('repeat').disabled=false}
  },60);
};
reset();graph();initialTable();comparisonTable();
