const el=id=>document.getElementById(id),put=(k,v)=>{el(k).textContent=v;},html=(k,v)=>{el(k).innerHTML=v;};
const num=n=>n.toLocaleString('en-US'),pct=x=>(100*x).toFixed(2)+'%',fmt=x=>x.toFixed(5),signed=(x,n=2)=>(x>0?'+':'')+x.toFixed(n);
const clone=v=>JSON.parse(JSON.stringify(v));
const table=(cols,rows)=>'<table><thead><tr>'+cols.map(t=>`<th scope="col">${t}</th>`).join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>`<td>${v}</td>`).join('')+'</tr>').join('')+'</tbody></table>';
const config=()=>({seed:el('seed').valueAsNumber,history:el('history').value,bet:el('bet').value,rule:el('rule').value,cut:el('cut').checked});
let timer=null,session=null,saved=null;
const labels=['冠词','过去式','复数','求证','学习方法','等待'];
function activity(q,row){const id=row.choice.glyph;return id===null?5:id<3?q.world.subjects[id]:id;}
function stop(){if(timer!==null)clearInterval(timer);timer=null;put('go','自主运行');put('mode','离线计算 · 已暂停');}
function start(settings){
 const q=H.birth(settings.seed);H.condition(q,settings.history);const first=q.world.first;
 const options=[0,1].map(i=>B.answer(q.brain,first.glyph,first.word,i));
 const phase=options.findIndex(b=>(b.choice===first.y)===(settings.bet==='right'));
 H.lock(q,phase);
 const forks=['neutral','signal',settings.rule].map(arm=>{const child=clone(q);H.deliver(child,arm);return child;});
 session={settings,forks,at:0,late:[0,0,0],diverge:null};
}
function advance(t){
 while(session.at<t){
  const opts={cutSocial:session.settings.cut&&session.at>=192};
  const act=session.forks.map((q,i)=>{const row=H.step(q,opts);const k=activity(q,row);if(session.at>=1024&&k===0)session.late[i]++;return k;});
  if(session.diverge===null&&act[0]!==act[1])session.diverge=session.at+1;
  session.at++;
 }
}
function paint(note=''){
 const {settings,forks,at,diverge,late}=session,j=forks[0].world.first.glyph,bet=forks[0].events[0],choice=bet.locked.choice?'an':'a';
 put('first',`首次选择：${choice} ${bet.locked.word}，${bet.y===bet.locked.choice?'猜对':'猜错'}。两个输出都在第 32 微步发放，预测概率各为 50%。三组随后收到相同的正确答案。`);
 put('status',note||`三组共同起点 ${settings.seed}。${diverge?'第 '+diverge+' 步，无信号组与有信号组首次选择了不同的活动。':'无信号组与有信号组尚未选过不同的活动。'}`);
 put('counter','第 '+num(at)+' 步');el('slider').value=String(at);el('load').disabled=!saved;
 const names=['只告知答案','再给一次信号',settings.rule==='explain'?'再给首字母近似':'再给反向近似'];
 const scores=forks.map(q=>score(q.brain,j,exam));
 html('branches',forks.map((q,i)=>{
  const s=scores[i],last=q.log.at(-1),act=last?labels[activity(q,last)]:'尚未行动';
  return `<article style="--branch:${['#41556a','#087668','#6949a1'][i]}"><h3>${names[i]}</h3><strong>${num(q.world.counts[j])}</strong><small>次自选冠词</small><p>最近活动：${act}　余额 ${q.world.balance}</p><ul><li>新词误差 <b>${fmt(s.loss)}</b></li><li>新词答对率 <b>${pct(s.accuracy)}</b></li><li>末段练习 <b>${at<=1024?'—':late[i]}</b></li><li>反例后重学 <b>${q.brain.revisions}</b></li></ul></article>`;
 }).join(''));
 html('activity',forks.map((q,i)=>`<div>${names[i]}<div class="trace" aria-label="${names[i]}最近活动">`+'<i></i>'.repeat(32-q.log.length)+q.log.map(row=>`<i class="${'abcdef'[activity(q,row)]}" title="第 ${row.step} 步 · ${labels[activity(q,row)]}"></i>`).join('')+'</div></div>').join(''));
 const gain=scores[1].loss-scores[0].loss,diff=forks[1].world.counts[j]-forks[0].world.counts[j];
 put('difference',`信号组相对只告知答案组：${diff===0?'冠词练习一样多':(diff>0?'多练 ':'少练 ')+Math.abs(diff)+' 次'}，新词误差${Math.abs(gain)<1e-12?'相同':(gain>0?'升高 ':'降低 ')+fmt(Math.abs(gain))}。${diff>0&&gain>0?'这是多练但概率误差更大的反例；不一定答错了更多题。':''} 末段从第 1,025 步起算。`);
 html('neural',table(['分支','首发微步 · 位置 1 至 5','冠词价值痕迹','解释连接权重','到账 / 花费'],forks.map((q,i)=>{const row=q.log.at(-1);return [names[i],row?row.choice.latency.join(' / '):'—',signed(q.brain.motor[j].social,4),q.brain.rules[j]?signed(q.brain.rules[j].w):'—',row?`${row.arrival?.amount||0} / ${row.cost}`:'—'];})));
 el('step').disabled=el('jump').disabled=at>=1536;
}
function move(t){stop();if(t<session.at)start(session.settings);advance(Math.min(1536,t));paint();}
function configure(t=session?.at??192){stop();const s=config();if(!Number.isInteger(s.seed)||s.seed<41001||s.seed>41256){el('seed').value=String(session?.settings.seed??41001);put('status','起点需为 41001 到 41256 之间的整数。');return;}
 start(s);advance(t);paint();}
function setControls(s){for(const k of ['seed','history','bet','rule'])el(k).value=String(s[k]);el('cut').checked=s.cut;}
function example(seed){setControls({seed,history:'positive',bet:'right',rule:'explain',cut:false});configure(1536);}
for(const k of ['history','bet','rule','cut','seed'])el(k).onchange=()=>configure();
el('counterexample').onclick=()=>example(41001);el('positive').onclick=()=>example(41002);
el('go').onclick=()=>{if(timer!==null)return stop();if(session.at>=1536)move(0);put('go','暂停');put('mode','本地运行中');timer=setInterval(()=>{advance(Math.min(session.at+8,1536));paint();if(session.at>=1536)stop();},100);};
el('step').onclick=()=>move(session.at+1);el('jump').onclick=()=>move(session.at+96);el('reset').onclick=()=>move(0);
el('short').onclick=()=>move(192);el('end').onclick=()=>move(1536);el('slider').oninput=()=>move(+el('slider').value);
el('save').onclick=()=>{stop();saved=clone(session);paint('已在本页保存第 '+session.at+' 步的完整状态。');};
el('load').onclick=()=>{if(!saved)return;stop();session=clone(saved);setControls(session.settings);paint('已恢复完整现场。');};
el('export').onclick=()=>{stop();const a=document.createElement('a');a.download=`forks-${session.settings.seed}-${session.at}.json`;a.href=URL.createObjectURL(new Blob([JSON.stringify(session)],{type:'application/json'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);};
const g=stats.by.positive;
html('summary',table(['既往关联','前 96 步 · 猜对','前 96 步 · 猜错','末 512 步 · 猜对','末 512 步 · 猜错'],['positive','reverse','unrelated','blank'].map((key,i)=>{const a=stats.by[key];return [['答对预示收益','答错预示收益','收益无关','无强化史'][i],...[a.early.right,a.early.wrong,a.late.right,a.late.wrong].map(v=>signed(v.mean))];})));
put('audit',`答对预示收益时，猜对与猜错的末段练习差之差为 ${signed(g.late.did.mean)} 次。第 192 步后切断记忆对运动神经元的影响，这个差值变为 ${signed(g.erase.did.mean)} 次。没有证据表明兴趣脱离原信号记忆后仍能自行维持。`);
html('results',table(['首次反馈','第 8 步误差','第 192 步误差','最终误差','最终答对率'],['neutral','signal','explain','inverse','locked'].map((key,i)=>{const v=g.absolute[key];return [['只告知答案','再给信号','再给首字母近似','反向近似 · 可修正','反向近似 · 锁定'][i],fmt(v.eight),fmt(v.short),fmt(v.final),pct(v.accuracy)];})));
const f=stats.field;
put('other',`另 128 个体在有参考线索时，需要额外信息的任务中有 ${pct(f.metrics.helpful)} 开启了传感器，纯噪声时仍有 ${pct(f.metrics.noise)} 误开。在每隔 32 个练习单元可能更换重要线索的训练里，静态方法误差 ${fmt(f.summary.static.method)}，调节学习方法后 ${fmt(f.summary.own.method)}。这不等于已经能递归改进。`);
configure(192);
