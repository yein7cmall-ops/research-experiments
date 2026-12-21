'use strict';
const $=id=>document.getElementById(id),txt=(id,x)=>$(id).textContent=x,html=(id,x)=>$(id).innerHTML=x;
const pct=x=>(100*x).toFixed(2)+'%',num=x=>x.toLocaleString('en-US'),site=j=>'台 '+(j+1),fmt=v=>v.map(x=>Number(x.toFixed(1))).join(' / ');
const table=(cols,rows,focus=-1)=>'<table><thead><tr>'+cols.map(k=>`<th scope="col">${k}</th>`).join('')+'</tr></thead><tbody>'+rows.map((r,i)=>`<tr${i===focus?' class="chosen"':''}>`+r.map(v=>`<td>${v}</td>`).join('')+'</tr>').join('')+'</tbody></table>';
let timer=null,priceRows,priceDay=560,priceSeed=15101,order=1,day=192,seed=13105,edit=-1,base,changed,individual=Life.copy(DATA.end.state),latest=DATA.end.recent.at(-1),saved=null;
function stop(){if(timer!==null)clearInterval(timer);timer=null;txt('pricePlay','连续回放');txt('live','自主运行');}
function view(index){stop();txt('msg','');for(let i=0;i<5;i++){$('panel'+i).hidden=i!==index;$('nav'+i).setAttribute('aria-pressed',String(i===index));}}
for(let i=0;i<5;i++)$('nav'+i).onclick=()=>view(i);
function integer(id,min,max,old){stop();let x=Number($(id).value);if(!Number.isInteger(x)||x<min||x>max){txt('msg',`请使用 ${min}–${max} 的整数。已保留上一组。`);$(id).value=String(old);return old;}txt('msg','');return x;}
function priceAt(t){priceDay=t;$('slide').value=String(t);txt('at','第 '+t+' 步');$('priceStep').disabled=t===1536;
 const x=t=>30+556*t/1536,y=e=>188-5.25*e;
 const line=t=>`<line x1="${x(t)}" x2="${x(t)}" y1="20" y2="188" stroke="${t===512?'#904309':'#536677'}" stroke-dasharray="4 3"/>`;
 let graph=[0,16,32].map(e=>`<line x1="30" x2="586" y1="${y(e)}" y2="${y(e)}" stroke="#d8dfe5"/><text x="1" y="${y(e)+5}" font-size="14" fill="#546371">${e}</text>`).join('');
 graph+=line(512)+line(t)+`<text x="${x(512)-12}" y="14" fill="#904309" font-size="14">换价</text><text x="30" y="210" font-size="14">1</text><text x="545" y="210" font-size="14">1536</text>`;
 for(const [i,rows] of priceRows.entries()){
 const color=i?'#6949a1':'#11685f';graph+=`<polyline fill="none" stroke="${color}" stroke-width="1.5" ${i?'stroke-dasharray="4 2"':''} points="${rows.map((r,n)=>x(n+1).toFixed(2)+','+y(r.reward.energy)).join(' ')}"/><circle cx="${x(t)}" cy="${y(rows[t-1].reward.energy)}" r="3.5" fill="${color}"/>`;
 }
 html('balance',graph);const a=priceRows.map(r=>r[t-1]);
 html('history',table(['当步','继续学习','锁定记忆'],[['选择',...a.map(r=>site(r.j))],['首发微步',...a.map(r=>fmt(r.motor.latency))],['价格记忆',...a.map(r=>fmt(r.effort))],['实付',...a.map(r=>r.reward.cost)],['到账',...a.map(r=>r.reward.due)],['冲击',...a.map(r=>r.reward.event)],['额外扣费',...a.map(r=>r.reward.tax)],['余额',...a.map(r=>r.energy+' → '+r.reward.energy)]]));
}
function changePrice(){stop();order=Number($('prices').value);priceSeed=integer('priceSeed',15101,15228,priceSeed);
 priceRows=['plastic','locked'].map(arm=>{const q=Motivation.create(priceSeed);return Array.from({length:1536},()=>Motivation.step(q,arm,order));});
 const r=DATA.cost[order];html('reversal',['plastic','locked'].map((k,i)=>`<div class="top ${i?'b':'a'}"><b>${i?'锁定记忆 · 虚线':'继续学习 · 实线'}</b><strong class="big">${pct(r.byArm[k][1])}</strong><p>余额为零的步数占比</p><span class="rail"><i style="width:${100*r.byArm[k][1]}%"></i></span></div>`).join(''));
 txt('comparison',`上方是 128 个种子第 641–1536 步的平均值。继续学习组有 ${r.wins} 组归零更少，${r.losses} 组更多，${128-r.wins-r.losses} 组相同。下方只展示所选种子的完整轨迹。`);priceAt(priceDay);
}
html('prices',DATA.cost.map((r,i)=>`<option value="${i}">${r.price.join(' / ')}</option>`).join(''));$('prices').value='1';$('prices').onchange=changePrice;$('priceSeed').onchange=changePrice;
$('slide').oninput=()=>{stop();priceAt(+$('slide').value);};
for(const [id,t] of [['startPrice',512],['latePrice',641]])$(id).onclick=()=>{stop();priceAt(t);};$('priceStep').onclick=()=>{stop();priceAt(priceDay+1);};
$('pricePlay').onclick=()=>{if(timer!==null)return stop();if(priceDay===1536)priceAt(1);txt('pricePlay','暂停');timer=setInterval(()=>{priceAt(Math.min(1536,priceDay+4));if(priceDay===1536)stop();},85);};
function showTwins(){
 const t=day-1;txt('day',`第 ${day} 步`);$('time').value=String(day);$('advance').disabled=day>=384;$('flip').disabled=day<73;$('undo').disabled=edit<0;
 const branches=[base.branches[0],base.branches[1],changed.branches[1]],a=branches.map(v=>v.rows[t]);
 const probe=branches.map((v,i)=>{const q=Life.create(seed);Life.walk(q,day,i===0?0:1,Life.domains[0],{},i===2?edit:-1);return pct(Organism.probe(q.brain,0)[4]);});
 html('twins',table(['项目','甲','乙原经历','乙干预后'],[['行动',...a.map(x=>site(x.j))],['输入 ABC',...a.map(x=>x.id.toString(2).padStart(3,'0'))],['当步预测',...a.map(x=>pct(x.p))],['反馈',...a.map(x=>x.y)],['活跃权重',...a.map(x=>x.before+' → '+x.after)],['局部重建',...a.map(x=>x.revised?'是':'否')],['探针 100',...probe],['余额',...a.map(x=>x.reward.energy)]]));
 const first=base.branches[1].rows.findIndex((r,i)=>branches[2].rows[i].j!==r.j);
 txt('effect',edit<0?'尚未改动。第 73 步起可任选一次已发生的反馈翻转，系统会重算整段后续。':`翻转第 ${edit+1} 步乙的反馈，甲不变。${first<0?'直到第 384 步都未改变选台。':'第 '+(first+1)+' 步首次选台不同。'}`);
}
function loadSeed(){seed=integer('seed',13101,13228,seed);base=Life.twins(seed);changed=base;edit=-1;showTwins();}
$('seed').onchange=loadSeed;$('time').oninput=()=>{day=+$('time').value;showTwins();};$('advance').onclick=()=>{day++;showTwins();};
$('flip').onclick=()=>{edit=day-1;changed=Life.twins(seed,Life.domains[0],{},edit);showTwins();};$('undo').onclick=loadSeed;
$('miss').onclick=()=>{$('seed').value='13120';loadSeed();day=base.branches[1].rows.findIndex(x=>x.at>=72&&x.j===0)+1;$('flip').onclick();};
function transfer(){
 const [s,t]=$('sample').value==='1'?[13105,261]:[13101,91],st=Life.create(s);Life.walk(st,t-1);
 const cut=$('cut').checked,b=+$('bg').value,v=Life.transfer(st,Life.domains[0],cut),sel=v.paths.slice(b*2,b*2+2),r=sel[0],diff=v.diffs[b];
 txt('context',`第 ${t} 步交换${site(v.j)}的突触，第 ${r.at+1} 步重访同一台。输入 ${r.id.toString(2).padStart(3,'0')}，实际结果 ${r.y}。`);
 html('donors',sel.map((p,i)=>`<div class="top ${i?'b':'a'}"><b>${i?'亮灯':'未亮'}反馈形成的权重</b><strong class="big">${pct(p.p)}</strong><p>未亮 / 亮灯首发 ${fmt(p.latency)}，回传痕迹 ${p.trace}</p><div class="chips">${p.later.map((j,k)=>`<div class="chip ${j!==sel[1-i].later[k]?'diff':''}">${r.at+k+2}<b>${site(j)}</b></div>`).join('')}</div></div>`).join(''));
 txt('difference',(cut?'回传已切断。':'回传已接通。')+(diff<0?'重访后六步选台完全相同。':`第 ${r.at+2+diff} 步首次分开。`)+` 32 个种子共 9,408 个候选，严格匹配 4,085 个；13 个在两种背景下均改变行动，其中 6 个首次分歧不靠并列裁决。`);
}
for(const id of ['sample','bg','cut'])$(id).onchange=transfer;
function liveDraw(){const {brain:b,world:w}=individual;html('life',`<div class="pair space"><div class="a top">已运行<strong class="big">${num(b.t)} 步</strong></div><div class="b top">可用余额<strong class="big">${w.energy} / 32</strong></div></div>`+table(['台','访问次数','疲劳','误差痕迹','重建次数'],b.sites.map((r,j)=>[site(j),num(r.visits),r.load,r.trace,r.revisions]),latest.j)+`<p>最近选择${site(latest.j)}，首发微步 ${fmt(latest.motor.latency)}。预测 ${pct(latest.p)}，实际 ${latest.y}。在途回报：${w.pending.reduce((n,v)=>n+v.amount,0)}。</p>`);}
function grow(n){for(let i=0;i<n;i++)latest=Life.step(individual);liveDraw();}
$('live').onclick=()=>{if(timer!==null)return stop();txt('live','暂停运行');timer=setInterval(()=>grow(100),100);};$('one').onclick=()=>{stop();grow(1);};
$('restore').onclick=()=>{stop();individual=Life.copy(DATA.end.state);latest=DATA.end.recent.at(-1);liveDraw();};
$('stash').onclick=()=>{stop();saved=Life.copy({individual,latest});$('recall').disabled=false;txt('saved','临时存档：第 '+num(individual.world.t)+' 步。刷新页面后失效。');};
$('recall').onclick=()=>{stop();({individual,latest}=Life.copy(saved));liveDraw();};
$('download').onclick=()=>{stop();const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([JSON.stringify(individual)],{type:'application/json'}));link.download=`pc-state-${individual.world.t}.json`;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);};
const labels=['主动神经组','去掉置信调节','关闭快速修正','强制轮流','不接余额','切断误差回传','冻结学习','旧神经组','旧统计组','轮流无调节','轮流旧神经组'];
html('risk',table(['机制','适应前段','适应后段','稳定台','噪声超额'],Object.values(DATA.main.risks).map((v,i)=>[labels[i],...[v.early,v.late,v.stable,v.noise].map(x=>x.toFixed(5))]),0)+`<p class="warn">首轮没有通过全面改进条件。主动神经组对旧统计组只有 ${DATA.main.gain.priorTable.wins} 胜、${DATA.main.gain.priorTable.losses} 负。</p><p>128 个种子 × 4 种环境 × 2 条成长史。分数为学习前对全部八个输入的概率平方误差，越小越好。适应前段第 193–288 步，后段及后两列第 289–384 步。噪声扣除了不可消除的 0.25。</p>`);
html('costs',table(['实际费用','持续学习','锁定记忆','固定偏好','断开成本'],DATA.cost.map(r=>[r.price.join('/'),...['plastic','locked','fixed','disconnected'].map(k=>pct(r.byArm[k][1]))]))+'<p>每行是新一批相同的 128 个种子。显示第 641–1536 步余额为零的比例，越低越好。所有实验均在本机执行；这项是知道实付金额后的成本适应，不是自己发现了什么值得追求。</p>');
changePrice();loadSeed();transfer();liveDraw();view(0);
