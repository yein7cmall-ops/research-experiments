'use strict';
const data=require('./audit.cjs'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const {strict,frames,summary}=data;
assert.equal(strict.length,14);assert.equal(strict.filter(a=>a.oldBit!==a.ex.bit).length,5);assert.equal(strict.filter(a=>a.oldBit!==a.ex.bit&&!a.writeRandom).length,0);
assert.equal(strict.filter(a=>a.ex.opposite===a.ex.mode).length,5);assert.equal(strict.filter(a=>a.ex.opposite===2).length,2);
assert.equal(strict.filter(a=>frames[a.ex.seed][a.ex.read-1].rows[a.ex.reader][23]).length,2);
function viewer(D){
 const $=id=>document.getElementById(id),num=n=>String(n).padStart(3,'0'),act=['向左','向右','等待'],tool=['不操作','拿取','放下','写 0','写 1','切换接线','发 0','发 1'];
 let a,x,h,t,timer;
 function stop(){clearInterval(timer);timer=null;$('play').textContent='播放'}
 function frame(n){
  t=Math.min(240,Math.max(1,+n));const f=h[t-1],rows=f.rows;
  $('time').textContent='T '+num(t)+' / 240';$('slider').value=t;$('prev').disabled=t===1;$('next').disabled=t===240;
  $('scene').textContent=(t===x.written?'甲写入':t===x.read?'乙读取并行动':t<x.written?'写入前':t<x.read?'部件留在原格':'读取后')+'　·　风偏 '+f.wind;
  $('grid').innerHTML=f.board.map(([id,bit,wire],k)=>`<div class="cell ${k===x.pos?'target':''}"><small>格 ${k}</small><div class="item">${id<0?'—':'D'+id+'<br><b>'+(bit<0?'空':bit)+'</b> '+(wire?'接':'断')}</div>${rows.map((r,j)=>r[1]===k?`<strong class="p${j}">${name(j)}</strong>`:'').join('')}</div>`).join('');
  $('people').innerHTML=rows.map((r,j)=>`<tr><th>${name(j)} · ${j}</th><td>${r[0]} → ${r[1]}</td><td>${r[15]<0?'—':r[15]}</td><td>${act[r[5]]}${r[28]?' · 探索':''}</td><td>${tool[r[21]]}${r[21]&&r[29]?' · 随机':''}</td><td>${r[7]<0?'—':r[7]+' / '+r[4]}</td><td>${r[2]} → ${r[3]}</td><td>${r[20]<0?'—':'D'+r[20]}</td></tr>`).join('');
  if(t===240||t===x.read)stop();
 }
 function name(j){return j===x.author?'甲':j===x.reader?'乙':'丙'}
 function seek(n){stop();frame(n)}
 function choose(i){
  a=D.strict[i];x=a.ex;h=D.frames[x.seed];$('pick').value=i;
  let w=h[x.written-1].rows[x.author],r=h[x.read-1].rows[x.reader],visits=h.slice(x.written,x.read-1).filter(f=>f.rows[x.author][0]===x.pos).length;
  $('origin').textContent=x.seed===D.seed?'原档逐字段吻合 · events.gz':'独立重算轨迹 · 事件与 local.json 一致';
  $('story').textContent=`T${x.written} 甲在格 ${x.pos} 将 D${x.device} ${a.oldBit===x.bit?'同值重写为 '+x.bit+'（内容未变）':'从 '+a.oldBit+' 改为 '+x.bit}，T${a.departure} 步末离开。T${x.read} 乙读到 ${x.bit}，甲在格 ${x.authorAtRead}。`;
  $('caveat').textContent=`写后至读取前，甲有 ${visits} 步从原格出发。部件未被搬走或重写。甲写入${a.writeRandom?'处于随机探索':'未开探索（可能随机破平）'}，能量 ${w[2]} → ${w[3]}；乙移动非探索，副动作${tool[r[21]]}（${a.readRandom?'随机分支':'估值分支'}），费用 ${r[22]}。`;
  $('write').textContent='写入 '+x.written;$('leave').textContent='离开 '+a.departure;$('read').textContent='读取 '+x.read;
  $('compare').innerHTML=a.options.map((o,k)=>{
   let m=o.mode,y=m===2?-1:x.y^x.mode^m,hit=y===x.demand,dest=m===2?x.pos:Math.max(0,Math.min(7,x.pos+2*m-1+a.wind));
   return `<tr class="${k===0?'actual':''}"><th>${['实读 '+x.bit,'撤读','反读 '+(1-x.bit)][k]}</th><td>${o.q.join(' / ')}</td><td>${o.lat.join(' / ')}</td><td>${act[m]}${o.tie?' · 随机破平':''}</td><td>${dest}</td><td>${y<0?'无':y+(hit?' · 命中':' · 未中')}</td></tr>`
  }).join('');
  $('result').textContent=`T${x.read} · 乙需要 ${x.demand}，${x.benefit?'实读改善':'实读伤害'}。出发格冷却 ${a.stock}，实际${r[23]?'领到 4 点':'未领取'}，能量 ${r[2]} → ${r[3]}。`;
  $('why').textContent=`冻结乙的位置、能量、需求、私人状态及随机数 ${r[41]}。时延较小者优先，同值取该随机数的第 6 位（从 0 起）。风偏 ${a.wind} 影响落点，不改变出发格的结果位。仅重算当步，不接续假想未来。`;
  $('learn').textContent='乙对此位的私人残差从零起步，读取前的更新：'+a.learning.map(([t,b,m,old,v])=>`T${t} ${act[m]} ${old} → ${v}`).join('；');
  seek(x.read);
 }
 $('pick').onchange=()=>choose(+$('pick').value);$('slider').oninput=()=>seek($('slider').value);
 $('write').onclick=()=>seek(x.written);$('leave').onclick=()=>seek(a.departure);$('read').onclick=()=>seek(x.read);
 $('prev').onclick=()=>seek(t-1);$('next').onclick=()=>seek(t+1);
 $('play').onclick=()=>{if(timer)return stop();if(t>=x.read)frame(x.written);$('play').textContent='暂停';timer=setInterval(()=>frame(t+1),450)};
 choose(0);
}
const page=`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"><title>S-001.2 · 工具物证回放</title><style>
*{box-sizing:border-box}body{margin:auto;max-width:1120px;padding:24px;background:#f5f7f8;color:#202a32;font:14px/1.6 system-ui,'Microsoft YaHei',sans-serif;font-variant-numeric:tabular-nums}h1,h2,p{margin:0 0 10px}h1{font-size:24px}h2{font-size:17px}section,details{background:white;border:1px solid #d8dfe5;border-radius:8px;padding:18px;margin:12px 0}small,.sub{color:#546371;font-size:13px}b,summary,header{color:#11685f}summary,button,select,input{cursor:pointer}button,select{font:inherit;background:white;border:1px solid #bccacb;color:inherit;border-radius:6px;padding:6px 12px;max-width:100%}button:hover,.actual,.target{background:#e7f3f1}button:disabled{opacity:.5}#play{background:#11685f;color:white;min-width:72px}:focus-visible{outline:3px solid #4086cb;outline-offset:2px}.row,header{display:flex;flex-wrap:wrap;align-items:center;gap:8px}header{justify-content:space-between;font-weight:600}#grid{display:grid;grid-template-columns:repeat(8,1fr);margin:10px 0;border:1px solid #d8dfe5;border-radius:6px;overflow:hidden}.cell{text-align:center;padding:6px 0;min-height:116px;border-left:1px solid #d8dfe5}.target{box-shadow:inset 0 -3px #11685f}.item{height:48px;font-size:13px}.item b{font-size:16px}strong{display:inline-block;padding:1px 7px;border-radius:5px;color:white;background:#11685f;margin:1px}.p1{background:#79602d}.p2{background:#4a5988}input{flex:1;accent-color:#11685f;min-width:120px}table{border-collapse:collapse;width:100%;text-align:left;white-space:nowrap}td,th{border-bottom:1px solid #e0e6ea;padding:7px 10px}.scroll{overflow:auto;margin:8px 0}.warn{color:#874817}#story{font-size:17px;font-weight:600;margin:12px 0 4px}pre{white-space:pre-wrap;overflow-wrap:anywhere}#scene{margin-left:auto}summary{font-weight:600}@media(max-width:680px){body{padding:10px}section,details{padding:10px}.item,.cell small{font-size:11px}#slider{flex-basis:100%}strong{padding:1px 4px}button{padding:6px 8px}}
</style><body><header>S-001.2　/　工具世界　 ·　 本地证据验收 <span>48 个种子　×　5 分支　×　240 步</span></header>
<h1>撤掉部件读数，乙会改选吗？</h1><p>永久禁通信下，1,361 次候选中有 <b>14 次改选</b>，分布在 9 个世界。相对撤读，10 次命中改善、4 次受损。仅 5 次真的改了位值，且这 5 次写入都走随机分支。</p>
<section><div class="row"><label for="pick">证据片段</label><select id="pick">${strict.map(({ex:x,oldBit},i)=>`<option value="${i}">${i+1} · ${x.seed} / T${x.read} · ${oldBit===x.bit?'同值':'改位'} · ${x.benefit?'改善':'伤害'}</option>`).join('')}</select><small id="origin"></small></div>
<p id="story"></p><p id="caveat" class="sub"></p><div class="row"><button id="write"></button><button id="leave"></button><button id="read"></button><b id="scene"></b></div><div id="grid"></div>
<div class="row"><button id="play">播放</button><button id="prev">上一步</button><button id="next">下一步</button><input id="slider" aria-label="世界步数" type="range" min="1" max="240"><b id="time"></b></div>
<div class="scroll"><table><thead><tr><th>角色 · 编号</th><th>出发 → 落点</th><th>读数</th><th>移动</th><th>副动作</th><th>结果 / 需求</th><th>能量</th><th>手持</th></tr></thead><tbody id="people"></tbody></table></div><small>地图显示步末，读数取自步初。高亮为写入格，D 为部件编号，接 / 断为接线状态。甲乙按事件分配。播放从写入或当前早期帧走到读取。</small></section>
<section><h2>读取时刻 · 固定对照</h2><b id="result"></b><div class="scroll"><table><thead><tr><th>输入</th><th>分数 左 / 右</th><th>时延 左 / 右</th><th>选择</th><th>落点</th><th>结果位</th></tr></thead><tbody id="compare"></tbody></table></div><p class="sub" id="why"></p><div id="learn"></div></section>
<section><h2>验收边界 · 局部改选成立，整体收益未证实</h2><p class="warn">14 次中 9 次是同值重写；实读有 2 次靠随机破平，非探索不等于无随机。反读有 5 次保持原方向、7 次换向、2 次等待。仅 2 次实际领到补给。没有“非随机写入且位值改变”的完整例子。</p>
<p>可看 31035 / T134：位值改变、实读和撤读均无平局、实际领到补给；31036 / T176 则是改位后受损。首例按计划取最小种子最早时间，不按收益筛选。</p>
<div class="scroll"><table><thead><tr><th>分支</th><th>移动</th><th>命中</th><th>领取</th><th>操作成本</th><th>候选</th><th>改善 / 伤害</th></tr></thead><tbody>${Object.values(summary.arms).map((s,i)=>[s,i]).sort(([a],[b])=>0).map(([s,i])=>`<tr><th>${({erased:'屏蔽',flipped:'按格翻转',offline:'永久禁通信',open:'前 80 步可发信',solo:'独处'})[Object.keys(summary.arms)[i]]}</th><td>${s.moves}</td><td>${s.hits}</td><td>${s.claims}</td><td>${s.cost}</td><td>${s.soloReads}</td><td>${s.good} / ${s.bad}</td></tr>`).join('')}</tbody></table></div>
<p>禁通信相对整段屏蔽：命中 +77、领取 +1、成本 −25；按 48 个配对世界计算，每人步命中差 +0.223 个百分点，标准误 0.325 个百分点。整段轨迹会分叉，不等于当步撤读。独处只有一人。发信引起 6 次改选，不据此认定主动求证。</p>
<p class="sub">预设：自动读取、私人残差更新、左右结果规则、风、共享冷却、轮转优先、操作费 1、移动费 4、领取返 4。第 121 步局部规则翻转。不能据此认定有意教导、合作或发明工具；也未隔离写入者身份的因果作用。</p></section>
<details><summary>数据来源与复算指纹</summary><p>只用 S-001.2 的五份本地输入。events.gz 为 gzip 压缩的单个 JSON，仅种子 31013 有原轨迹。独立 Node 标量复算 31001–31048；核对 1,200 个原档分支步、分段统计、配对差及两份终态摘要。未验证云机、原 F01 等价、短跑摘要、归档外部真实性或浏览器渲染。</p><pre>${JSON.stringify(data.hashes,null,2)}\n全批终态 ${summary.sha}</pre></details>
<script id="data" type="application/json">${JSON.stringify(data).replaceAll('<','\\u003c')}</script><script>(${viewer.toString()})(JSON.parse(document.getElementById('data').textContent))</script></body></html>`;
function test(html){
 const nodes=Object.fromEntries([...html.matchAll(/ id="(\w+)"/g)].map(m=>[m[1],{}]));nodes.data.textContent=html.match(/application\/json">(.*?)<\/script>/s)[1];assert.deepEqual(JSON.parse(nodes.data.textContent),JSON.parse(JSON.stringify(data)));
 let tick;vm.runInNewContext(html.match(/<script>(.*?)<\/script>/s)[1],{document:{getElementById:id=>nodes[id]},setInterval:fn=>{tick=fn;return 1},clearInterval:()=>tick=null});
 for(let [i,{ex:x}] of strict.entries()){
  nodes.pick.value=i;nodes.pick.onchange();assert.equal(nodes.slider.value,x.read);assert(nodes.compare.innerHTML.includes(x.raw.join(' / ')));assert(nodes.compare.innerHTML.includes(x.score.join(' / ')));
  nodes.play.onclick();assert.equal(nodes.slider.value,x.written);nodes.play.onclick();assert(!tick);nodes.play.onclick();for(let k=x.written;k<x.read;k++)tick();assert(!tick);assert.equal(nodes.slider.value,x.read);
  nodes.leave.onclick();assert.equal(nodes.slider.value,strict[i].departure);nodes.write.onclick();nodes.read.onclick();nodes.prev.onclick();assert.equal(nodes.slider.value,x.read-1);nodes.next.onclick();assert.equal(nodes.slider.value,x.read);
  for(let n=1;n<=240;n++){nodes.slider.value=String(n);nodes.slider.oninput();assert.equal(nodes.slider.value,n);assert.equal(nodes.grid.innerHTML.match(/class="cell/g).length,8);assert(!/undefined|NaN/.test(nodes.grid.innerHTML+nodes.people.innerHTML+nodes.compare.innerHTML));assert.equal(nodes.prev.disabled,n===1);assert.equal(nodes.next.disabled,n===240)}
 }
}
test(page);const out=path.join(__dirname,'replay.html');if(fs.existsSync(out))assert.equal(fs.readFileSync(out,'utf8'),page);else fs.writeFileSync(out,page,{flag:'wx'});console.log('PASS: 14 cases, 3360 frame renders, controls, payload, HTML',out);
