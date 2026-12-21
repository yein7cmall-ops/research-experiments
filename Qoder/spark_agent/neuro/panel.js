'use strict';
const $=id=>document.getElementById(id), text=(id,s)=>{$(id).textContent=s;}, html=(id,s)=>{$(id).innerHTML=s;};
const pct=p=>(p*100).toFixed(1)+'%',lamp=y=>y?'亮':'未亮',site=j=>'台 '+(j+1),times=t=>t.map(v=>v===Circuit.quiet?'未发放':v).join(' / ');
const names=['未亮组','亮灯组'],colors=['a','b'];
function table(headers,rows){return '<table><thead><tr>'+headers.map(h=>`<th scope="col">${h}</th>`).join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(v=>`<td>${v}</td>`).join('')+'</tr>').join('')+'</tbody></table>';}
let control,twin,tick,cursor,frame,choice,paths;
function renderRace(k){
  choice=k;const rows=paths.map(x=>x.later[k]);
  text('picked',`第 ${rows[0].at+1} 步 · 行动竞争`);
  $('prev').disabled=k===0;$('next').disabled=k===5;
  for(let i=0;i<6;i++)$('k'+i).setAttribute('aria-pressed',i===k?'true':'false');
  const scale=Math.max(...rows.flatMap(r=>r.motor.latencies));
  html('races',rows.map((r,i)=>`<div class="${colors[i]}"><h3>${names[i]}选择${site(r.j)}</h3><div class="race">`+r.motor.latencies.map((t,j)=>`<span>${site(j)}</span><span class="track"><i style="width:${100*t/scale}%"></i></span><b class="${r.j===j?'win':''}">${t}${r.j===j?' · 胜出':''}</b>`).join('')+'</div></div>').join(''));
  const ties=names.filter((_,i)=>Trace.tied(rows[i]));
  text('tie',ties.length?`${ties.join('和')}有并列第一，选择受轮转规则影响。`:'本步两组都有唯一最早放电的行动神经元。');
}
function renderSwap(keep=false){
  const cut=$('cut').checked,agency=Number($('recipient').value),raw=twin.rows[tick-1];
  frame=Trace.stream(twin,tick,cut);paths=null;
  text('setup',`第 ${tick} 步，乙选了${site(raw.j)}，线索 ${raw.x}。假设这一次分别得到“未亮”和“亮灯”，再把两份突触放到相同的状态中。`);
  $('detail').hidden=$('weightBox').hidden=!frame.match;$('empty').hidden=frame.match;
  text('match',frame.match?'四条路径重访条件相同':'不纳入严格对照');
  if(!frame.match){text('empty','四条路径没有在 12 步内沿同一序列重访并看到相同的输入和结果。不能把差异归给突触。请用上面的按钮选择其他步。');return;}
  paths=frame.paths.slice(agency*2,agency*2+2);
  const rev=paths[0].revisit,at=rev.at+1;
  text('probe',`第 ${at} 步 · 再到${site(rev.j)}，输入 ${rev.x}，实际${lamp(rev.y)}`);
  html('donors',paths.map(({revisit:r},i)=>`<div class="donor ${colors[i]}"><b>${names[i]}突触 · 亮灯预测</b><strong>${pct(r.p)}</strong><p>未亮 / 亮灯首发：${times(r.read.latencies)}</p><p>反馈后该台的误差痕迹：${r.trace}</p></div>`).join(''));
  for(let k=0;k<6;k++){
    const id='k'+k,acts=paths.map(x=>site(x.later[k].j));
    $(id).className=acts[0]===acts[1]?'':'different';
    $(id).setAttribute('aria-label',`第 ${at+1+k} 步，未亮组${acts[0]}，亮灯组${acts[1]}`);
    html(id,`<span>${at+1+k}</span><b class="a">${acts[0]}</b><b class="b">${acts[1]}</b>`);
  }
  const diff=frame.trial.diffs[agency];
  const ends=diff===-1?'六步内选择完全相同。':`第 ${at+diff+1} 步首次分开：未亮组选${site(paths[0].later[diff].j)}，亮灯组选${site(paths[1].later[diff].j)}。`;
  const note=cut?'已切断重访误差回传。':frame.trial.useful?'两种背景都满足分歧条件。':'未满足两种背景都分歧且预测同向变化的条件。';
  text('verdict',ends+note);
  const [d0,d1]=frame.donors;
  const changed=Circuit.labels.flatMap((v,i)=>d0.updated[i]===d1.updated[i]?[]:[[v,raw.weights[i],d0.updated[i],d1.updated[i]]]);
  html('weights',`<p>第 ${tick} 步更新前，两组预测都是 ${pct(raw.p)}。两份权重只在 ${changed.length} 条连接上不同。下表只列差异项。</p>`+table(['线索','更新前','未亮后','亮灯后'],changed));
  renderRace(keep?choice:Math.max(0,diff));
}
function chooseEvent(t){
  tick=t; $('tick').value=String(t);$('cut').checked=false;text('warning','');
  renderSwap();showOriginal(t);
}
function search(useful){
  for(let n=1;n<=294;n++){
    const t=73+(tick-73+n)%294,v=Lab.crossover(twin,t-1);
    if(!Trace.exact(v))continue;
    if(useful?v.useful:v.diffs.every(d=>d<0)&&v.matrix[0].p!==v.matrix[1].p){
      chooseEvent(t);if(n===294)text('warning','该条件下只有当前这个例子。');return;
    }
  }
  text('warning','当前种子和机制组合没有符合该条件的例子。原来的步数保留。');
}
function curve(row){
  const hh=twin.states[0].flags.hh,vs=row.read.drive.map(d=>Circuit.curve(hh,d));
  const limit=Math.max(...vs.map(x=>x.length-1)),lo=hh?-70:0,threshold=hh?0:10,hi=Math.max(threshold,...vs.flat());
  const x=i=>35+342*i/limit,y=v=>14+126*(hi-v)/(hi-lo);
  const line=(a,b,c,d,style='')=>`<line x1="${a}" y1="${b}" x2="${c}" y2="${d}" stroke="#b6c4cc" ${style}/>`;
  const label=(a,b,t,anchor='end')=>`<text x="${a}" y="${b}" text-anchor="${anchor}" fill="#546371" font-size="12">${t}</text>`;
  let graph=line(35,14,35,140)+line(35,140,377,140)+line(35,y(threshold),377,y(threshold),'stroke-dasharray="3 4"')+label(29,144,lo)+label(29,y(threshold)+4,threshold)+label(35,159,0)+label(377,159,limit)+label(203,159,'积分微步','middle');
  vs.forEach((values,i)=>{
    const color=['#11685f','#6949a1'][i],last=values.length-1;
    const coords=values.map((v,k)=>x(k).toFixed(2)+','+y(v).toFixed(2)).join(' ');
    graph+=`<polyline points="${coords}" stroke="${color}" stroke-width="2.4" ${i?'stroke-dasharray="6 4"':''} fill="none"/>`;
    if(row.read.latencies[i]!==Circuit.quiet)graph+=`<circle cx="${x(last)}" cy="${y(values[last])}" r="3.5" fill="${color}"/>`;
  });
  html('curve',graph);
  text('readout',`纵轴为模型膜电位，阈值 ${threshold}。未亮 / 亮灯驱动：${row.read.drive.join(' / ')}，首发微步：${times(row.read.latencies)}。曲线重合表示两路相同。`);
  text('contacts','本步参与的输入：'+row.read.pre.flatMap((t,i)=>t<0?[]:[Circuit.labels[i]]).join('、')+'。');
}
const notes={read:'阻断读取只让当次预测失去突触信息，不阻止反馈改写权重。',input:'阻断所有输入脉冲，没有活跃的突触可供更新。',feedback:'阻断本次权重与读出兴奋性更新，误差仍可回传给行动神经元。',return:'不新增本次误差痕迹，已有痕迹仍会衰减，突触仍能更新。',delay:'只把补偿时延改为零。树突已关闭时，本项不再产生额外作用。',light:'只阻断“亮灯”的输出神经元，不是把真实答案改成未亮。',action:'原获胜行动被阻断，可能观察到不同线索与结果，不能当作相同输入的预测对照。'};
function showOriginal(t){
  cursor=t; $('slider').value=String(t);text('time',`第 ${t} 步`);
  const i=t-1,a=control.rows[i],b=twin.rows[i],how=$('isolation').value,d=Lab.isolate(twin,i,how);
  const count=r=>r.updated.filter((w,j)=>w!==r.weights[j]).length;
  html('history',`<p>步后只读探针 · 给台 1 同样的 100：<b class="a">甲 ${pct(a.probe[4])}</b>　<b class="b">乙 ${pct(b.probe[4])}</b></p>`);
  html('comparison',table(['当步记录','甲','乙','乙 · 拆线'],[
    ['选择',... [a,b,d.row].map(r=>site(r.j))],['线索',a.x,b.x,d.row.x],['步前预测',...[a,b,d.row].map(r=>pct(r.p))],['结果',...[a,b,d.row].map(r=>lamp(r.y))],['权重变化数',...[a,b,d.row].map(count)],['误差痕迹',a.trace,b.trace,d.row.trace],['下次竞争',site(Circuit.race(control.states[t]).j),site(Circuit.race(twin.states[t]).j),site(d.next)]
  ]));
  text('isolateNote',notes[how] + (t===384?' 末步的下次竞争仅为状态读数，未继续采样。':''));curve(b);
}
function run(){
  const seed=Number($('seed').value);
  if(!Number.isInteger(seed)||seed<1||seed>2147483647){$('seed').value=String(twin.o.seed);text('warning','请输入 1 至 2147483647 之间的整数。已恢复原种子。');return;}
  const code=Number($('homeo').checked)+2*Number($('dendrite').checked)+4*Number($('hh').checked);
  twin=Lab.run({seed,code},1);control=Lab.run({seed,code},0);
  text('mode',`当前：${code&4?'简化 HH':'LIF'} 胞体 · 组合 ${code} · 更改后从头重算`);
  chooseEvent(tick);
}
function reset(){
  $('seed').value='42';$('recipient').value='0';$('isolation').value='read';tick=123;
  for(const key of ['homeo','dendrite','hh'])$(key).checked=true;
  run();
}
function results(){
  const {average,old,diagnostic:d,repeat:r}=audit;
  const data=average.map((v,i)=>[[i&4?'HH':'LIF',i&1?'稳态':'',i&2?'树突':''].filter(Boolean).join(' + '),...[v.free,v.matched,v.stable,v.noise].map(n=>n.toFixed(4))]);
  data.push(['旧算法',old.toFixed(4),'—','—','—']);
  html('audit',`<p>以下数字来自固定实验，不随上方控件变化。8101–8148 共 48 个种子，每个种子 4 种情形、2 条经历。第 193–288 步，每次学习前对台 1 的八种线索计算概率平方误差，越小越好。轮流采样列强制三台轮换；稳定台、噪声台取末步读数，噪声列已扣除不可约的 0.25。</p>`+table(['机制','自由选台','轮流采样','稳定台','噪声超额'],data)+
  `<p class="warn">完整组合对旧算法为 ${audit.comparisons.old.wins} 胜 ${audit.comparisons.old.losses} 负；噪声台超额误差相对基础 LIF 增加 ${(average[7].noise-average[0].noise).toFixed(4)}，预设上限 0.01。未通过。不等于 HH 有独立优势。</p>
  <p>最初的事后检查：默认种子 42，共 ${d.tested} 个候选，${d.matched} 个匹配，在最多六步内有 ${d.bothWithinSix} 个符合分歧条件，下一步就分歧的有 ${d.bothImmediate} 个。此处原始窗口可能不足六步。</p>
  <p>另用 9101–9148 做机制复查：每个种子检查第 73–366 步，要求完整六步和相同重访路径。${r.tested} 个候选中 ${r.matched} 个匹配，${r.changed} 个满足条件，${r.immediate} 个在重访后紧接的一步就满足。切断回传后仍有行动差异的匹配点：${r.cutChanges}。${r.withChange}/${r.seeds} 个种子至少有一处符合条件。窗口重叠，不能把每一步当作独立样本，不能由此推断选择更好。</p>`);
}
for(const c of ['seed','homeo','dendrite','hh'])$(c).onchange=run;
$('reset').onclick=reset;$('tick').onchange=()=>{
  const t=Number($('tick').value);
  if(!Number.isInteger(t)||t<73||t>366){$('tick').value=String(tick);text('warning','干预步必须是 73 至 366 之间的整数，给重访和后续行动留出完整窗口。');return;}
  chooseEvent(t);
};
$('different').onclick=()=>search(true);$('same').onclick=()=>search(false);
$('cut').onchange=()=>renderSwap(true);$('recipient').onchange=()=>renderSwap(true);
for(let i=0;i<6;i++)$('k'+i).onclick=()=>renderRace(i);
$('prev').onclick=()=>renderRace(choice-1);$('next').onclick=()=>renderRace(choice+1);
$('sync').onclick=()=>showOriginal(tick);$('slider').oninput=()=>showOriginal(Number($('slider').value));
for(const [id,t] of Object.entries({fork:72,join:192,again:193,end:384}))$(id).onclick=()=>showOriginal(t);
$('isolation').onchange=()=>showOriginal(cursor);results();reset();
