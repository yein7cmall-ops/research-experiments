const $=id=>document.getElementById(id);
const lawNames=['按 A','按 B','按 C','与 A 相反','与 B 相反','与 C 相反','A、B 不同时亮','A、C 不同时亮','B、C 不同时亮','随机信号'];
const pct=v=>(100*v).toFixed(1)+'%';
const digits=n=>n.toString(2).padStart(3,'0');
for(const key of ['alternative','future'])$(key).innerHTML=Branch.all.map((v,i)=>`<option value="${v}">${lawNames[i]}</option>`).join('');
let cfg,historyRows,snapshots,cursor,mask=4,flip=-1,timer,unchanged;
function stop(){clearInterval(timer);timer=null;$('play').textContent=cursor===384?'重新播放':'继续探索';}
function initialise(){
  snapshots=[Brain.create(),Brain.create()];historyRows=[[],[]];
  unchanged=flip<0?null:Branch.play(cfg,1,Brain.create(),384).rows;
}
function generate(limit){
  while(snapshots[0].time<limit){
    const t=snapshots[0].time;
    const first=Branch.next(cfg,snapshots[0],0);
    historyRows[0].push(first);
    if(t<cfg.fork){snapshots[1]=Brain.snapshot(snapshots[0]);historyRows[1].push(Brain.snapshot(first));}
    else historyRows[1].push(Branch.next(cfg,snapshots[1],1,t===flip));
    // Both histories share the prefix but retain separate copies of every mutable value.
  }
}
function seek(n){
  cursor=Math.min(384,Math.max(1,Math.round(n)));generate(cursor);
  if(cursor===384)stop();render();
}
function goto(n){stop();seek(n);}
function reset(){
  $('seed').value='42';$('alternative').value='b';$('future').value='a^b';$('mode').value='active';mask=4;cursor=192;
  $('hidden').value='a';contrast('wait');refresh();
}
function contrast(strategy){
  const v=Contrast.example('ab',$('hidden').value,strategy);
  for(const [key,m]of [['wait','wait'],['repeat','replay'],['explore','ask']])$(key).setAttribute('aria-pressed',String(m===strategy));
  const detail=v.query===-1?'未追加观察。':`追加 ABC = ${digits(v.query)}，实测${v.answer?'亮':'灭'}。`;
  const message=v.after.answers[2]===null?'A 和 B 都说得通，暂不判断。':`现有证据只支持 ${v.after.rules[0].toUpperCase()}，对 010 改判为${v.after.answers[2]?'亮':'灭'}。`;
  $('counter').textContent=`原算法对 010 给出 ${pct(v.old[2])} 亮灯概率。${detail}新检查：${message}`;
}
$('hidden').onchange=()=>contrast('wait');$('wait').onclick=()=>contrast('wait');$('repeat').onclick=()=>contrast('replay');$('explore').onclick=()=>contrast('ask');
function refresh(){
  stop();let next;
  try{next=Branch.options({seed:Number($('seed').value),alternative:$('alternative').value,future:$('future').value,mode:$('mode').value});}
  catch(e){$('alert').textContent='种子须是 1 到 2147483647 的整数。已还原上次设置。';$('seed').value=String(cfg.seed);return;}
  $('alert').textContent='';flip=-1;cfg=next;initialise();seek(cursor);
}
function plot(){
  const svg=$('timeline'),w=Math.max(260,Math.floor(svg.clientWidth||720)),start=35,width=w-start-12;
  const x=n=>start+width*n/384,y=v=>191-v*152;
  svg.setAttribute('viewBox',`0 0 ${w} 286`);
  const text=(xx,yy,s,col='#546371',anchor='middle')=>`<text x="${xx}" y="${yy}" text-anchor="${anchor}" font-size="11" fill="${col}">${s}</text>`;
  const line=(x1,y1,x2,y2,color='#d8dfe5',more='')=>`<path d="M${x1} ${y1}L${x2} ${y2}" stroke="${color}" ${more}/>`;
  let html=`<rect x="${x(72)}" y="25" width="${x(192)-x(72)}" height="235" fill="#f3effa"/>`;
  for(const [a,b,s] of [[0,72,w<460?'相同':'相同经历'],[72,192,w<460?'分岔':'乙改变经历'],[192,384,w<460?'同环境':'回到共同环境']])html+=text(x((a+b)/2),15,s);
  for(const [i,s] of [[0,'0'],[.5,'50%'],[1,'100%']])html+=line(start,y(i),w-12,y(i))+text(31,y(i)+4,s,'#546371','end');
  for(const k of [0,72,192,384])html+=line(x(k),25,x(k),261)+text(x(k),278,k);
  const colors=['#11685f','#6949a1'];
  for(const [i,rows]of historyRows.entries()){
    const pts=rows.slice(0,cursor).map((r,j)=>`${x(j+1).toFixed(2)},${y(r.probe[mask]).toFixed(2)}`).join(' ');
    html+=`<polyline id="path${i}" points="${pts}" fill="none" stroke="${colors[i]}" stroke-width="${i?1.8:2.5}" ${i?'stroke-dasharray="5 3"':''}/>`;
    const yy=210+i*30;html+=text(22,yy+8,i?'乙':'甲',colors[i]);
    for(let n=0;n<3;n++){
      html+=line(start,yy+n*6,w-12,yy+n*6,'#e3e7eb');
      const markers=rows.slice(0,cursor).flatMap((v,k)=>v.j===n?['M'+x(k+1).toFixed(2)+' '+(yy+n*6-2)+'v4']:[]);
      html+=`<path d="${markers.join(' ')}" stroke="${colors[i]}" stroke-width="${Math.max(1,width/450)}"/>`;
    }
  }
  if(flip>=0)html+=line(x(flip+1),25,x(flip+1),261,'#ac5b25','stroke-dasharray="3 3"');
  html+=line(x(cursor),25,x(cursor),261,'#7a8c98','stroke-dasharray="2 3"');
  historyRows.forEach((rows,i)=>{html+=`<circle cx="${x(cursor)}" cy="${y(rows[cursor-1].probe[mask])}" r="${i?3:5.5}" fill="${colors[i]}"/>`;});
  svg.innerHTML=html;
}
function render(){
  const t=cursor-1;const [a,b]=historyRows.map(rows=>rows[t]);
  $('tick').textContent=`第 ${cursor} 步`;$('slider').value=String(cursor);$('step').disabled=cursor>=cfg.end;
  $('play').textContent=timer!=null?'暂停':cursor===384?'重新播放':'继续探索';
  $('phase').textContent=cursor<=72?'共同经历':cursor<=192?'经历分岔':'共同环境';
  $('guide').textContent=cursor<=72?'甲乙此时共享状态，读数重合。点「192」看同一个体的两种经历。':cursor<=192?'试试把乙的中段经历设为「按 A」作为对照。若没有其他改动，两条线应完全重合。':'后段用同一个世界，不强制两者看同一台。观察它们会保留旧判断，还是随新证据改变。';
  $('compare').innerHTML=[a,b].map((r,i)=>`<div class="agent"><div class="data"><b class="${i?'purple':'teal'}">${i?'乙 · 干预':'甲 · 原经历'}</b><span class="soft">ABC = ${digits(mask)}</span></div><div class="num ${i?'purple':'teal'}">${pct(r.probe[mask])}</div><div>台 1 依赖：<b>${Brain.name(r.focus)}</b></div><p class="soft">现用 ${r.n} 条记录，重建 ${r.era} 次<br>选台次数 1 / 2 / 3：${r.counts.join(' / ')}</p></div>`).join('');
  for(let i=0;i<3;i++){const n=(mask>>(2-i))&1;const btn=$('x'+i);btn.textContent='ABC'[i]+' = '+n;btn.setAttribute('aria-pressed',String(!!n));}
  $('difference').textContent=`当前线索下相差 ${(Math.abs(a.probe[mask]-b.probe[mask])*100).toFixed(1)} 个百分点。8 种输入下平均绝对差 ${pct(Branch.distance(a,b))}。`;
  $('note').textContent=cursor<=72?'这里还是共同的过去。第 73 步之后才允许单独干预乙。':`第 ${cursor} 步乙选择台 ${b.j+1}，实际记录为${b.y?'亮':'灭'}。只翻转这一条，再从原始状态重放。`;
  $('change').disabled=cursor<=72||flip>=0;$('undo').disabled=flip===-1;
  const first=flip<0?-1:historyRows[1].slice(0,cursor).findIndex((row,i)=>row.j!==unchanged[i].j);
  $('effect').textContent=flip===-1?'一次只改一条。翻转后点「单步」看下一次选择。':`干预点：乙第 ${flip+1} 步。`+(first<0?'到当前步，选台尚无变化。':`乙首次换台在第 ${first+1} 步：原选台 ${unchanged[first].j+1}，现在选台 ${historyRows[1][first].j+1}。`);
  const list=[];
  for(let k=t;k>=Math.max(0,t-5);k--){const pair=historyRows.map(r=>r[k]);const notes=[];
    pair.forEach((r,j)=>{const actor=j?'乙':'甲';if(r.revision)notes.push(actor+' 台'+(r.j+1)+' 重建');else if(r.before!==r.after)notes.push(actor+' 台'+(r.j+1)+' 改用 '+Brain.name(r.after));else if(r.wrong)notes.push(actor+' 偏离预期');});
    if(k===flip)notes.push('乙的反馈翻转');
    list.push(`<tr><td><button data-n="${k+1}">${k+1}</button></td>`+pair.map(r=>`<td>台${r.j+1} · ${Math.round(100*r.p)}% → ${r.y?'亮':'灭'}<br><span class="soft">线索 ${digits(r.code)}</span></td>`).join('')+`<td>${notes.join('；')||'常规更新'}</td></tr>`);
  }
  $('log').innerHTML=list.join('');
  $('probes').innerHTML=a.probe.map((q,i)=>`<tr ${i===mask?'class="teal"':''}><td>${digits(i)}</td><td>${pct(q)}</td><td>${pct(b.probe[i])}</td><td>${pct(Math.abs(q-b.probe[i]))}</td></tr>`).join('');
  plot();
}
function flipOnce(when){stop();flip=when;initialise();seek(cursor);}
$('play').onclick=()=>{if(timer!=null){stop();return;}if(cursor===384)seek(1);timer=setInterval(()=>seek(cursor+1),85);$('play').textContent='暂停';};
$('step').onclick=()=>goto(cursor+1);$('reset').onclick=reset;
for(const [k,n]of Object.entries({start:1,fork:72,join:192,end:384}))$(k).onclick=()=>goto(n);
for(const k of ['mode','future','seed','alternative'])$(k).onchange=refresh;
for(let i=0;i<3;i++)$('x'+i).onclick=()=>{mask^=1<<(2-i);render();};
$('change').onclick=()=>flipOnce(cursor-1);$('undo').onclick=()=>flipOnce(-1);
$('slider').oninput=()=>goto(Number($('slider').value));
$('timeline').onclick=e=>{const b=$('timeline').getBoundingClientRect();goto((e.clientX-b.left-35)/(b.width-47)*384);};
$('log').onclick=e=>{const n=Number(e.target.dataset.n);if(Number.isInteger(n)&&n>0)goto(n);};
$('download').onclick=()=>{
  stop();const runs=[0,1].map(i=>Branch.play(cfg,i,Brain.create(),cursor,i?flip:-1));
  const blob=new Blob([JSON.stringify({cfg,flipAtStep:flip<0?null:flip+1,step:cursor,probe:digits(mask),runs})],{type:'application/json'});
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=`growth-${cfg.seed}-${cursor}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500);
};
window.addEventListener('resize',plot);
const results=report.total;
$('audit').innerHTML='<table><thead><tr><th>策略</th><th>前 96 步</th><th>台 2 末次</th><th>台 3 超额误差</th></tr></thead><tbody>'+[['active','主动'],['even','轮流'],['fixed','不重建'],['frozen','冻结学习']].map(([key,name])=>`<tr><td>${name}</td><td>${results[key].first.toFixed(5)}</td><td>${results[key].stable.toFixed(5)}</td><td>${results[key].noiseExcess.toFixed(5)}</td></tr>`).join('')+`</tbody></table><p class="sticky">${report.advance?'通过本次开发门槛':'未过研究门槛'}。与轮流相比，改善区间下界 ${report.gain.even.lower.toFixed(5)}；与不快速重建相比，下界 ${report.gain.fixed.lower.toFixed(5)}。两者均须超过 0.01，另检验两台副作用。这些是开发门槛，不是正确率。</p>`;
reset();
