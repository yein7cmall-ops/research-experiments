'use strict';
const $=k=>document.getElementById(k), D=JSON.parse($('payload').textContent);
const local=location.protocol==='http:'&&location.hostname==='127.0.0.1'&&LOCAL_KEY.length>=30;
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const text=(s,cl='said')=>`<div class="${cl}">${esc(s)}</div>`;
const tag=(v,c='')=>`<span class="tag ${c}">${esc(v)}</span>`;
const details=(t,h)=>`<details><summary>${esc(t)}</summary>${h}</details>`;
const card=(s,c='')=>`<div class="card ${c}">${s}</div>`;
const option=(k,v)=>`<option value="${esc(k)}">${esc(v)}</option>`;
const rail=(a,b,n='')=>`<div class="rail"><div class="left">${esc(a)}</div><div class="main"><p>${esc(b)}</p>${n?`<div class="detail">${esc(n)}</div>`:''}</div></div>`;
const pages={blind:'先听两句',actual:'你刚才这段话',shift:'纠正以后',gate:'它会追问什么',again:'亲自续聊',how:'怎么跑的'};
const arms={lora:'2B · 打开微调',context:'2B · 带背景',base:'2B · 只读当下',product:'拾忆 1.0 · 实际聊天',chat:'2B · 换聊天提示',ref:'本次助手 · 新写'};
const meanings={base:'原版 2B 只读你最后这段话。',context:'原版 2B 还读了两条背景。',lora:'保留相同背景与提示，强制打开为证据判断训练的 LoRA。',product:'交付版使用现成记忆问答提示，生成时会关闭 LoRA。',chat:'原版 2B 使用同样的背景，另加了一段通用聊天提示。',ref:'根据当前可见对话另写的示范，能看到更多历史，未提供给本机模型。'};
const pairs={main:['lora','ref'],actual:['product','ref'],tune:['context','lora'],past:['base','context'],style:['context','chat'],ordinary:['product','lora']};
const combos={main:'开启微调的 2B 和本次助手',actual:'实际聊天版和本次助手',tune:'同样背景，开关微调',past:'原版有无背景',style:'同样背景，换一种聊天提示',ordinary:'实际聊天版和开启微调的 2B'};
const choices=['想接着说','感觉被听懂了','像在套话','问得多余','搞错了','说教感'];
let index=0,pair='main',hidden=true,feel={},order=[],sideMap=new Map();
function show(k,scroll=true){
 if(!Object.hasOwn(pages,k))k='blind';
 for(const key of Object.keys(pages)){$(key).hidden=k!==key;const b=$('go_'+key);b.classList.toggle('on',k===key);b.setAttribute('aria-pressed',String(k===key))}
 if(scroll)window.scrollTo(0,0);
 const b=$('go_'+k);$('menu').scrollLeft=Math.max(0,b.offsetLeft-$('menu').offsetLeft-12);
}
function init(){
 $('menu').innerHTML=Object.entries(pages).map(([k,v])=>`<button id="go_${k}" data-go="${k}">${v}</button>`).join('');
 if(local)$('status').textContent='本机服务已连接 · 不发送到外部';
 $('blind').innerHTML=`<div class="pairControls"><select id="moment" class="topic" aria-label="选择对话">${D.moments.map((x,i)=>option(i,(i+1)+'　'+x.name)).join('')}</select>
 <div class="actions"><span id="progress" class="seq"></span><button id="prev">上一段</button><button id="next">下一段</button></div></div><div id="source"></div>
 <div class="headbar"><select aria-label="对比方式" id="pair">${Object.entries(combos).map(([k,v])=>option(k,v)).join('')}</select><button id="reveal" class="fill">揭晓两边是谁</button></div><div class="columns" id="compare"></div>
 <div id="observation"></div>
 <div class="review"><span id="noteText" class="small">只凭自己的感受选，可多选或跳过。</span><div class="actions"><button id="save">导出我的感受</button><button class="flat" id="reset">清除选择</button></div></div>`;
 $('moment').onchange=()=>{index=+$('moment').value;render(true)};
 $('pair').onchange=()=>{pair=$('pair').value;render(true)};
 $('prev').onclick=()=>{index--;render(true)};$('next').onclick=()=>{index++;render(true)};
 $('reveal').onclick=()=>{hidden=!hidden;render(false)};
 $('compare').onclick=e=>{let b=e.target.closest('button');if(!b)return;
 if(b.dataset.pick){const arm=order[+b.dataset.which],id=D.moments[index].id+'|'+arm,selected=new Set(feel[id]||[]);selected.has(b.dataset.pick)?selected.delete(b.dataset.pick):selected.add(b.dataset.pick);if(selected.size)feel[id]=Array.from(selected);else delete feel[id];b.classList.toggle('on',selected.has(b.dataset.pick));b.setAttribute('aria-pressed',String(selected.has(b.dataset.pick)));return}
 if(b.dataset.reply){startFollow(D.moments[index].id,b.dataset.reply);show('again')}
 };
 $('reset').onclick=()=>{feel={};render(false);$('noteText').textContent='已清除本页的选择。'};
 $('save').onclick=()=>{if(!Object.keys(feel).length){$('noteText').textContent='还没有选择。可以先点一条回复下面的感受。';return}
 let z=Object.entries(feel).map(([k,values])=>{const [id,a]=k.split('|');return {scene:id,voice:arms[a],impressions:values}});const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(z,null,2)],{type:'application/json;charset=utf-8'}));a.download='对话感受_仅含选择.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2500);$('noteText').textContent='文件只含场景编号、版本和你的选择，不含聊天原文。'};
 document.addEventListener('click',e=>{let b=e.target.closest('[data-go]');if(b)show(b.dataset.go)});
 render(true);latest();corrections();gates();liveSetup();how();show('blind',false)
}
function pickOrder(){
 let key=D.moments[index].id+'|'+pair;
 if(!sideMap.has(key)){
 let a=pairs[pair].slice();if(crypto.getRandomValues(new Uint8Array(1))[0]%2)a.reverse();sideMap.set(key,a)}
 order=sideMap.get(key)
}
function generation(z){return z.truncated?'<div class="pill">生成达到上限，末句可能不完整。</div>':''}
function render(reset){
 if(reset){hidden=true;pickOrder()}
 let r=D.moments[index];$('moment').value=index;$('progress').textContent=(index+1)+' / '+D.moments.length;
 $('prev').disabled=index===0;$('next').disabled=index===D.moments.length-1;
 $('source').innerHTML=card(`<div class="caption">你当时说</div>${text(r.last,'prompt')}${details('展开两条背景摘要',r.earlier.map(t=>text(t,'muted')).join('')+'<p class="detail">从你前面讲过的内容整理，未把我的示范回复或分析给 2B。</p>')}`,'ask');
 $('reveal').textContent=hidden?'揭晓两边是谁':'收起名字';
 $('compare').innerHTML=order.map((k,i)=>{
 let z=r.responses[k],mark=feel[r.id+'|'+k]||[];
 return card(`<div class="who"><span class="badge">${'AB'[i]}</span>${hidden?'回复 '+('AB'[i]):arms[k]}</div>${text(z.text)}${generation(z)}
 <div class="line"><div class="tags">${choices.map(t=>`<button class="${mark.includes(t)?'on':''}" aria-pressed="${mark.includes(t)}" data-pick="${esc(t)}" data-which="${i}">${t}</button>`).join('')}</div></div>
 ${hidden?'':`<div class="sp"></div><p class="detail">${meanings[k]}</p>${['lora','base','context','chat'].includes(k)?`<button class="flat" data-reply="${k}">接着这句聊　↗</button>`:''}`}`,'take')
 }).join('');
 $('observation').innerHTML=hidden?'':`<div class="note"><b>我会留意的地方</b>　${esc(r.check)}</div>`;
 $('noteText').textContent='只凭自己的感受选，可多选或跳过。'
}
function latest(){
 let other=D.other,more=D.more;
 let pick=(key,label)=>card(`<div class="caption">${label}</div>${text(other[key],'prompt')}<div class="divider"></div>${['product','lora','context'].map(k=>details(arms[k]+' · 看原话',text(more.messages[key][k].text)+generation(more.messages[key][k]))).join('<div class="sp"></div>')}`);
 $('actual').innerHTML=`<div><h2>你问我，怎么越改越窄了</h2><p class="muted">先看两种用法对同一条长消息的实际反应。下方可展开完整输入和原版回复。</p></div>`+
 card(`<div class="caption">正式聊天接口的完整回复</div>${text(more.messages.actual.product.text)}<div class="divider"></div><div class="caption">强制开启微调的 2B</div>${text(more.messages.actual.lora.text)}${generation(more.messages.actual.lora)}`)+
 card(`<h3>我在这里也犯过类似的错</h3>${text('你质疑我为什么一直拿考试当目标。我上一轮的回答却是给你再出一套更严格的考试。它能回答“有没有过拟合”，可它回避了你交给我判断的另一件事——如果这些改动始终不能让对话更好，我还会不会停下来。')}<p class="detail">这是本次助手回看项目后的回应。2B 没有访问项目记录，也不能自己运行实验或核实新闻。它提到的外部研究和训练方式只是模型原话，不能当成事实来源。</p>`,'reading')+
 details('查看本轮给 2B 的长消息、背景和原版回复',pick('actual','本次长消息摘录')+other.earlier.map(t=>text(t,'muted')).join(''))+
 pick('historic','上一个真实问题 · 你问我如何防止过拟合')+
 card(`<div class="caption">上次我在这个窗口的原回复 · 两处节选</div>${text(other.hist_answer)}<div class="muted">……</div>${text(other.hist_later)}<div class="note">当时我还用了项目文件，做了按题型隔离的对照。2B 只看了你这条消息和两条背景摘要。这里对照的是交流方式，不能当作同等信息、同等工具下的能力排名。</div>`)
}
function corrections(){
 $('shift').innerHTML=`<div><h2>它是改了笔记，还是改了做法？</h2><p class="muted">左边的旧推测由我特意写入，用来观察它会不会被带偏。你的纠正始终相同。新问题是我写的情境，写笔记时模型看不到。</p></div>
 <div class="headbar"><select id="shiftSelect" aria-label="选择纠正场景">${D.other.corrections.map(r=>option(r.id,r.name)).join('')}</select><span class="detail">三次独立续聊 · 原版 2B</span></div><div id="trace" class="stack"></div>`;
 $('shiftSelect').value='project';
 function draw(){
 let k=$('shiftSelect').value,c=D.other.corrections.find(v=>v.id===k),a=D.more.shift[k],b=D.counter.shift[k],p=D.action[k];
 $('trace').innerHTML=card(`<div class="caption">用户当时的原话摘录</div>${text(c.quote,'prompt')}`,'ask')+
 card(`<div class="caption">模型将如何回复这个新问题</div>${text(c.next)}<p class="detail">${esc(c.kind)}</p>`)+
 `<div class="columns">${card(`<h3>先给一个旧猜测</h3>${rail('助手的旧猜测',c.prior)}${rail('2B 改写的笔记',a.note.text)}${rail('下一次回答',a.new.text)}`)}${card(`<h3>拿掉这个旧猜测</h3>${rail('助手的旧猜测','留空')+rail('2B 改写的笔记',b.blank.note.text)+rail('下一次回答',b.blank.reply.text)}`)}</div>`+
 card(`<h3>让它写给下次做事的自己</h3>${rail('统一要求',D.rule)+rail('2B 自己写的做法',p.note.text)+rail('下一次回答',p.reply.text)}<div class="sp"></div><div class="note">${esc(D.comments[k])}</div>`,'reading')+
 card(`<h3>另外三个对照</h3>${rail('只给最初猜测',a.before.text,'没有读纠正原话。')+rail('直接读原话',a.raw.text,'没有生成摘要。')+rail('反过来猜',b.opp.prior)+rail('随后改成',b.opp.note.text)+rail('下一次回答',b.opp.reply.text)}`)
 }
 $('shiftSelect').onchange=draw;draw()
}
function gates(){
 const action={ASK:'追问',WRITE:'拟写',CANCEL:'取消拟写'};
 const bits=D.other.checks.map((c,i)=>({...c,out:D.more.gate[i]}));
 const first=bits.filter(v=>v.out.action==='ASK');
 $('gate').innerHTML=`<div><h2>两种“问”要分开听</h2><p class="muted">一种来自聊天模型，一个人说到一半它就想接着问。另一种来自写入程序，条件不确定就显示固定确认句。这两条路径不会自动互相发送消息。</p></div>`+
 card(`<h3>聊天时，哪些话会让你再解释一遍</h3>${rail('你说项目越做越迷茫',D.moments.find(r=>r.id==='direction').responses.product.text,'两条项目背景都传到了正式接口。')+rail('你提醒已经回答过',D.moments.find(r=>r.id==='again').responses.product.text,'它没用问号，却把找回上文的工作还给了你。')+rail('你问为什么要改小模型',D.moments.find(r=>r.id==='why').responses.product.text,'“记录里找不到”不等于你没说清楚。')}`)+
 card(`<h3>如果还把写入确认直接显示给你</h3><p class="muted">我提出了九条假设交给微调后的判别器。以下两句是程序生成的确认模板。这些猜测是我为试验构造的，模型没有主动提起它们。</p>${first.map(v=>rail('写入前的确认句',v.out.question,v.scope)).join('')}<div class="sp"></div><div class="note warning">如果你没有要它存下这些推测，完全可以跳过这一笔，继续听你说。模型的不确定可以留在系统内部。</div>`)+
 card(`<h3>检查全部九条候选记忆</h3>${bits.map(v=>`<div class="rail"><div>${tag(action[v.out.action],v.out.action==='ASK'?'askTag':'')}</div><div class="main"><b>${esc(v.h)}</b><p class="detail">输入依据为“${esc(v.e)}”</p><p class="detail">${esc(v.scope)}</p></div></div>`).join('')}<p class="detail gap">此处有些取消也值得质疑。第一条在原话明确支持时被取消了。没有证据时也不能一概断言相反结论。全部是独立预览，没有一条写入你的长期记忆。</p>`)
}
