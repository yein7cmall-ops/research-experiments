;(()=>{
'use strict';
const el=id=>document.getElementById(id),text=(id,v)=>{el(id).textContent=v;},html=(id,v)=>{el(id).innerHTML=v;};
const fmt=n=>n.toFixed(5),pct=n=>(100*n).toFixed(2)+'%',num=n=>n.toLocaleString('en-US');
function table(header,rows){return '<table><thead><tr>'+header.map(h=>`<th scope="col">${h}</th>`).join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(x=>`<td>${x}</td>`).join('')+'</tr>').join('')+'</tbody></table>';}
let timer=null,saved,pair,first,top;
const clone=q=>JSON.parse(JSON.stringify(q));
function stop(){if(timer!==null)clearInterval(timer);timer=null;text('play','自主运行');}
const panels=['feedbackPane','live','probe','external','method','preference'];
function select(k){stop();panels.forEach((id,i)=>{el(id).hidden=i!==k;el('nav'+i).setAttribute('aria-pressed',String(i===k));});}
panels.forEach((_,i)=>el('nav'+i).onclick=()=>select(i));
const labels=['英语','求证','学习方法'];
function paint(message=''){
 const summary=pair.map(Resident.stats);
 html('pair',pair.map((q,i)=>`<div class="stat"><b>${i?'乙':'甲'} · ${labels[q.log.at(-1).race.j]}</b><strong>${num(q.t)} 步</strong><div class="steps">${q.log.map(x=>`<i title="${x.step} · ${labels[x.race.j]}" class="s${x.race.j}"></i>`).join('')}</div><p>首发微步 ${q.log.at(-1).race.latency.join(' / ')}　余额 ${q.world.energy}</p></div>`).join(''));
 text('liveNote',`${message} ${first?'第 '+num(first)+' 步首次出现英语练习内容差异。':'尚未看到英语练习差异。'} ${top?'第 '+num(top)+' 步首次改变顶层活动。':'顶层活动选择尚未分开。'}`);
 const row=(key,cb)=>[key,...summary.map(cb)];html('facts',table(['状态','甲','乙'],[row('各活动访问',s=>s.visits.join(' / ')),row('冠词累计练习',s=>num(s.topics[s.target])),row('主动测量',s=>num(s.queries)),row('开启新传感器',s=>num(s.opened)),row('撤回旧方法',s=>num(s.reconsidered)),row('学习率调节',s=>s.gains.map(v=>v.toFixed(2)).join(' · '))]));
}
function snap(){return clone({pair,first,top});}
function reset(){stop();pair=[clone(data.snapshot),clone(data.snapshot)];first=top=null;saved=snap();paint('已加载第 32,768 步。');}
function forward(n){for(let i=0;i<n;i++){
 const [a,b]=pair.map(q=>Resident.step(q));
 if(!top&&a.race.j!==b.race.j)top=a.step;
 if(!first&&(a.item.event==='word'||b.item.event==='word')&&(a.item.word!==b.item.word||a.item.topic!==b.item.topic))first=a.step;
 }paint();}
el('apply').onclick=()=>{stop();if(pair[1].applied.length>=32){paint('本次最多干预 32 次。');return;}Resident.feedbackEvent(pair[1],el('event').value);paint('已在第 '+pair[1].t+' 步后给乙一次经历。');};
el('record').onclick=()=>{stop();saved=snap();paint('已保存会话内快照。');};
el('back').onclick=()=>{stop();({pair,first,top}=clone(saved));paint('已恢复快照。');};
el('reset').onclick=reset;el('next').onclick=()=>{stop();forward(1);};el('many').onclick=()=>{stop();forward(256);};
el('play').onclick=()=>{if(timer!==null)return stop();text('play','暂停');timer=setInterval(()=>forward(32),125);};
el('export').onclick=()=>{stop();const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([JSON.stringify(snap())],{type:'application/json'}));link.download='twins-'+pair[0].t+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);};
const summary=data.probe.summary,h=summary.hidden;
html('inquiryTable',table(['隐藏线索世界','12 点时','反转前','再学后'],['active','random','sequence','always','blind','locked'].map((key,i)=>[['主动选择','随机选条件','顺序选条件','直接开 D','禁止开 D','不改旧判断'][i],...['early','pre','final'].map(k=>fmt(h[key][k]))])));
text('noise',`主动组在反转前没有超过随机组或顺序组。256 组里，有隐藏因素时 ${Math.round(256*h.active.opened)} 组开了 D，纯噪声时也有 ${Math.round(256*summary.noise.active.opened)} 组开了 D。开之前无法仅凭现有观测可靠地区分两种世界。`);
function question(){const rows=data.probe.examples[el('kind').value].rows;html('probeRows',table(['已花费','输入','预测','结果','状态'],rows.map(r=>r.open?[r.spent,'购买 D','—','−3 点','扩展感知']:[r.spent,r.x.toString(2).padStart(r.width,'0'),pct(r.p),r.y,r.reset?'修正':r.suspect?'存疑':r.spent===20?'环境反转':'观测'])));}
el('kind').onchange=question;
html('advice',table(['来源','平均询问','不问','按需','全听'],['local','spelling'].map((key,i)=>{const r=data.advice[key];return [i?'首字母近似':'本地模型',r.asked.toFixed(2),pct(r.own),pct(r.selective),pct(r.always)];})));
const e=data.explain[0];html('explain',table(['初猜正确 '+e.n+' 例','当场误差','第 8 步','第 96 步'],['answer','signal','explanation','inverse','noEvidence'].map((key,i)=>[['只告知正误','加已习得信号','给出规则','给出反向规则','反向且禁修正'][i],fmt(e[key].immediate),fmt(e[key].early),fmt(e[key].final)])));
html('transfer',table(['题型','不迁移','直接沿用','先验证','平均更新数'],data.transfer.map((r,i)=>[['相同线索','改换线索','混合','带噪','新双因素'][i],fmt(r.fixed),fmt(r.direct),fmt(r.cautious),r.work.toFixed(2)])));
html('recursive',table(['改动尝试次数','自调提案误差','固定提案误差'],data.recursive.curve.map(r=>[r.n,fmt(r.adaptive),fmt(r.fixed)])));
text('verdict',`24 轮后自调提案相对固定提案的误差减少 ${data.recursive.recursive.mean.toFixed(6)}，预设要求大于 0.005。新双因素任务相对未调整组误差增加 ${(-data.recursive.by[3]).toFixed(5)}。没有证明递归改进有效。`);
html('ageTable',table(['干预前步数','英语内容改变','顶层活动改变','回报金额改变','持续偏好'],data.timing.map(r=>[num(r.age),r.word+'/64',r.top+'/64',r.paid+'/64',r.sustained?'有':'未通过'])));
html('crossTable',table(['接收状态和词语记忆','顶层活动改变','回报金额改变','前 24 次练习误差'],['early','late','lateWithEarly','earlyWithLate','changedAlphabet'].map((k,i)=>{const r=data.cross[k];return [['早期','晚期','晚期，换回早期权重','早期，换入晚期权重','晚期，重新编码字形'][i],r.top+'/64',r.pay+'/64',fmt(r.neutralError)];})));
const points=r=>(100*r.mean).toFixed(2);
html('bindingTable',table(['回报取决于','训练位置','正常','断活动连接','断位置连接','明确零回报'],data.binding.map(r=>[r.environment==='stimulus'?'活动':'位置',r.exposure==='rotating'?'轮换':'固定',points(r.intact),points(r.cutFeature),points(r.cutPlace),points(r.extinguish)])));
const signed=v=>(v>0?'+':'')+v.toFixed(2);
html('creditCompare',table(['以往标记与正误的关联','猜对时增加次数','猜错时增加次数','两者差 · 前 24 步','两者差 · 后 96 步'],['reliable','reversed','irrelevant'].map((key,i)=>{const c=data.credit[key];return [['答对后预示收益','答错后预示收益','无关'][i],signed(c.right),signed(c.wrong),signed(c.early.mean),signed(c.late.mean)];})));
const full=data.integrated[0];
text('integratedResult',`另 128 个新起点，每次可从英语、求证、学习方法中任选。正关联史下，猜对后有信号与无信号相比，前 96 步冠词练习次数差为 ${signed(full.early.right.mean)}。第 192 步有 ${full.short.right.down} 组留出误差更低，到第 1536 步只剩 ${full.final.right.down} 组，另 ${full.final.right.up} 组变差。最后 512 步练习差为 ${signed(full.late.right.mean)} 次。`);
const learn=data.information.predictive;
html('buy',table(['策略','有用时开启','噪声时开启','超额误差','综合代价'],[learn.learned,learn.always,learn.never,learn.swapped,data.information.irrelevant.learned].map((x,i)=>[['按经历决定','始终开启','从不开启','交换线索','无关线索'][i],pct(x.helpful),pct(x.noise),fmt(x.risk),fmt(x.cost)])));
question();reset();select(0);
})();
