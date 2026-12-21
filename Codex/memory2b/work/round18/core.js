'use strict';
const D=JSON.parse(document.getElementById('payload').textContent),R=D.retrieval,W=D.writes,E=D.exam,Q=D.qa;
const $=id=>document.getElementById(id);
const names={home:'先看结论',exam:'原卷 192 题',read:'长对话检索',answer:'2B 最终回答',write:'误写与漏写',mix:'强模型复核',cases:'逐题回查',importer:'其他模型交卷',method:'实验与口径'};
const kinds={'single-session-user':'用户事实','single-session-assistant':'助手说过的话','single-session-preference':'个人偏好','knowledge-update':'信息更新','multi-session':'跨会话拼接','temporal-reasoning':'时间与先后'};
const cat={explicit:'直接肯定',synonym:'同义肯定',denied:'明确否定',similar:'相似事项',precondition:'只完成前一步',unknown:'暂不确定',relay_other:'转述他人的事',relay_self:'别人转述目标的事',self_to_listener:'向听众说自己的事',denial:'明确否定',direct_and_relay:'直接证据与转述共存',unsure:'指代不清',joint:'两人都做过',other_exact:'转述他人 · 原词',other_paraphrase:'转述他人 · 同义',speaker_self:'向听众说自己的事',target_reported:'别人转述目标的事',target_denied:'明确否定',both:'直接证据与转述共存','zh-zh':'中文 → 中文','en-en':'英文 → 英文','zh-en':'中文 → 英文','en-zh':'英文 → 中文'};
const armNames={direct:'2B 裸判',base:'原版 1.0',guard:'第一轮筛选',static:'宽泛拦截',bridge:'新版桥接',verify:'按归属复核',isolate:'仅取目标记录',bare:'单记录加阈值',me:'本次助手',mixed:'低置信复核',random:'随机复核',special:'限定转述规则'};
const setNames={old:'原卷 · 192 题',reread:'原卷重读 · 192 题',probe:'澄清对照 · 48 题',review:'证据推断 · 226 题',natural:'双对象 · 256 题',x:'公开改编 A · 240 题',x2:'公开改编 B · 226 题',special:'转述第一批 · 192 题',patch:'转述第二批 · 180 题',search:'公开检索 · 350 题',qa:'2B 回答 · 350 题'};
const action={ASK:'追问',CANCEL:'取消',WRITE:'拟写',DEFER:'无权操作',T:'支持',F:'反驳',U:'不足'};
const rel={WRITE:'支持',CANCEL:'反驳',ASK:'证据不足'};
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=x=>Number.isFinite(x)?x.toLocaleString('zh-CN'):'—',pct=(x,n,d=1)=>n?(100*x/n).toFixed(d)+'%':'—',ratio=(x,n)=>`${x}/${n}`;
const num=(x,n='')=>`<span class="number">${x}${n!==''?`<sub> / ${n}</sub>`:''}</span>`;
const step=(a,b)=>`${a}<span class="arrow">→</span>${b}`;
const pill=(s,c='')=>`<span class="pill ${c}">${s}</span>`;
const intro=(e,h,p)=>`<div class="intro"><div class="eyebrow">${e}</div><h1>${h}</h1><p>${p}</p></div>`;
const head=(h,p='',r='')=>`<div class="head"><div><h2>${h}</h2>${p?`<p class="small">${p}</p>`:''}</div>${r}</div>`;
const go=(name,text)=>`<button class="link" data-go="${name}">${text}　↗</button>`;
const card=(h,cl='')=>`<div class="card ${cl}">${h}</div>`;
const note=(s,amber=false)=>`<div class="hint ${amber?'amber':''}">${s}</div>`;
const foot=s=>`<p class="footnote">${s}</p>`;
const stat=(label,value,caption,to='',cta='查看细节')=>card(`<div class="label">${label}</div>${value}<small>${caption}</small>${to?go(to,cta):''}`,'stat');
const table=(cols,rows,mark=[])=>`<div class="scroller"><table><thead><tr>${cols.map(c=>`<th>${c}</th>`).join('')}</tr></thead><tbody>${rows.map((r,i)=>`<tr class="${mark.includes(i)?'focus':''}">${r.map(t=>`<td>${t}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
const bar=(label,x,n,c='',suffix='')=>`<div class="barrow"><div class="barmeta"><span>${label}</span><b>${x} / ${n}　${suffix||pct(x,n)}</b></div><div class="indicator ${c}"><i style="width:${Math.max(0,Math.min(100,100*x/n))}%"></i></div></div>`;
const rail=(count,h,p)=>`<div class="rail"><span class="count">${count}</span><div><strong>${h}</strong><p>${p}</p></div></div>`;
const tabs=(id,items,picked)=>`<div class="tabs" id="${id}">${items.map(([k,v])=>`<button data-key="${k}" class="${String(k)===String(picked)?'on':''}" aria-pressed="${String(k)===String(picked)}">${v}</button>`).join('')}</div>`;
function bindTabs(id,fn){$(id).onclick=e=>{const t=e.target.closest('button');if(!t)return;for(const b of $(id).querySelectorAll('button')){b.classList.toggle('on',b===t);b.setAttribute('aria-pressed',String(b===t))}fn(t.dataset.key)}}
function option(k,v){return `<option value="${esc(k)}">${esc(v)}</option>`}
const opts=o=>Object.entries(o).map(([k,v])=>option(k,v)).join('');
const btnCase=(set,filter,text,id='')=>`<button class="link" data-set="${set}" data-filter="${filter}" data-id="${id}">${text}　↗</button>`;
function plot(labels,lines,lo,hi,denominator=350){
 const x=i=>52+i*476/(labels.length-1),y=n=>24+(hi-n)*172/(hi-lo);
 let body='';for(let i=0;i<=4;i++){let a=lo+(hi-lo)*i/4;body+=`<line x1="50" x2="537" y1="${y(a)}" y2="${y(a)}" stroke="#dde7df"/><text x="39" y="${y(a)+5}" text-anchor="end">${Math.round(a)}</text>`}
 labels.forEach((l,i)=>{body+=`<text x="${x(i)}" y="226" text-anchor="middle">${l}</text>`});
 lines.forEach(([label,values,color],j)=>{body+=`<polyline points="${values.map((n,i)=>x(i)+','+y(n)).join(' ')}" stroke="${color}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" fill="none"/>`;values.forEach((v,i)=>{body+=`<circle r="4" cx="${x(i)}" cy="${y(v)}" fill="white" stroke="${color}" stroke-width="2.5"><title>${label} · ${labels[i]}　${v}/${denominator}</title></circle>`;if(j===lines.length-1)body+=`<text class="value" x="${x(i)}" y="${y(v)-10}" text-anchor="middle">${v}</text>`})});
 return `<div class="legend">${lines.map(([l,v,c])=>`<span style="--dot:${c}">${l}</span>`).join('')}</div><svg class="plot" viewBox="0 0 580 240" role="img" aria-label="${esc(lines.map(([l,v])=>l+' '+v.join('、')).join('。'))}">${body}</svg>`
}
function show(name,scroll=true){
 if(!Object.hasOwn(names,name))name='home';
 for(let key of Object.keys(names)){$('s_'+key).hidden=key!==name;let b=$('nav_'+key);if(key===name)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')}
 if(location.hash.slice(1)!==name)history.replaceState(null,'','#'+name);
 if(scroll)window.scrollTo({top:0,behavior:'instant'});
 if(innerWidth<=850){const b=$('nav_'+name),nav=$('nav');nav.scrollLeft=b.offsetLeft-nav.offsetLeft-15}
}
function home(){
 const direct=W.x2.totals.direct,me=W.x2.totals.me,fast=W.x2.totals.mixed,st=R.dense.test.arms.selected,patch=W.patch.totals;
 const recent=Q.all.focused||Q.all.selected;
 $('s_home').innerHTML=intro('01　/　结论','192 分之后，还能怎么测？','先分清三个动作。系统要选对证据、理解证据，再决定是否改动记录。满分只说明那张卷子的题都答对了。')+
 `<div class="stack">${card(`<div><span class="stamp">本次助手亲答 · 先交卷，再看标签</span><h2>给出证据，我能判断对多少？</h2><div class="metric">${me.ok}<em> / ${me.n}　${pct(me.ok,me.n)}</em></div><p>这 226 道新题来自中英 XNLI。我的 26 道错题中，有 21 道把有结论的情况判成了证据不足。</p></div><div class="barlist">${bar('2B 单独判断',direct.ok,226,'muted')}${bar('复核最犹豫的 56 题',fast.ok,226)}${bar('本次助手全部作答',me.ok,226)}<span class="small">三种方案看到相同的单条证据。复核为离线模拟。</span></div>`,'hero')}
 <div class="three">
 ${stat('原卷 · 操作全对才得分',num(E.stats.full.ok,192),'2B 复测 163，二次判断回测 168。历史 Codex 为 192/192。','exam','看多拿 5 分的代价')}
 ${stat('长对话 · 前 5 段找齐证据',num(st.ok[2],350),'混合检索回测 92.9%。同题公开参考为 341/350，尚差 16 题。','read','比较检索预算')}
 ${stat('转述专项 · 误写次数',num(step(patch.base.bad,patch.special.bad)),'新编 180 条。应写的 90 条全保留，仍有 35 次误写。','write','看改法和代价')}
 </div>
 <div class="split">
 ${card(head('长对话里，答案有跟着变好吗？','本机原版 2B 生成，按规范化文字严格匹配')+`<div class="barlist">${bar('基础检索',Q.all.base.exact,350,'muted')}${bar('第一轮检索',Q.all.selected.exact,350,'blue')}${Q.all.hybrid?bar('混合检索',Q.all.hybrid.exact,350):''}${Q.all.focused?bar('混合检索＋逐条摘取',recent.exact,350):''}${bar('直接提供标注片段',Q.all.oracle.exact,350,'gold')}</div>`+foot('同义改写也可能被判错。此处仅用于比较同一模型，不能当作官方语义问答分。')+'<div class="space"></div>'+go('answer','查看短答案与拒答'))}
 ${card(head('可以称为 SOTA 吗？','目前没有证据支持这一结论。')+`<div class="railList">${rail('01','看同一道任务','操作正确率、证据找全率和最终回答分开比。')+rail('02','看同样的限制','固定题目、可用信息、阅读条数、评分方式，再说明成本差别。')+rail('03','看开放挑战','比较公开逐题记录，复查改进能否在新题和更多干扰里保留。')}</div><div class="space"></div>`+go('method','查看原始出处'))}
 </div>
 ${card(head('实际应用怎么选')+`<div class="flow"><strong>日程与代办</strong><p>保留旧版解析，先预览再提交。对象和时间清楚时按记录键取证。当前通用拦截器会额外漏写，不建议自动切换。</p></div><div class="flow"><strong>项目交接</strong><p>按项目限定允许读取的记录，再检索证据。需要拼多个时间点时优先展示来源，避免只凭一条记录下结论。</p></div><div class="flow"><strong>长期聊天</strong><p>检索能辅助找回旧话。是否真的理解了一个人、关系和情绪，本轮没有测。真实偏好仍需确认和可撤回。</p></div><div class="flow"><strong>省大模型用量</strong><p>先让 2B 排出不确定的条目，再安排复核。复核比例可调，调用成本还需另计。</p></div><div class="space"></div><div class="actions">${go('mix','拖动复核比例')}${go('importer','让其他模型参加同卷测试')}</div>`)}
 ${note('旧卷历史记录仅标为 Codex。无法独立核验具体模型版本，也不能用这份答卷推算 GPT‑6.3 在跨窗口长期记忆上的上限。')}
 </div>`;
}
