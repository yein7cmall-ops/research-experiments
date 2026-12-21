const $=k=>document.getElementById(k),{stats,rows}=JSON.parse($('payload').textContent),esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),fmt=x=>x.toLocaleString('zh-CN');
const sets={release:'新请求 · 144',interactive:'上轮逐条回放 · 120',dialogue:'口语改口与字段 · 96',structured:'独立记录 · 2,304',transfer:'策略调试 · 864',development:'校准数据 · 360',archive:'上轮批量回放 · 120'};
const descriptions={
release:'最后 24 个新场景，中英文各 12 组。每组 6 条。基线为上轮全文判断加取消复核。比较时实际把允许的候选写入临时 SQLite，再撤回。',
interactive:'使用第 16 轮的 120 个留出请求。基础判断来自本机逐条推理，补充目标句的分数按相同输入复用。这批没有用于拟合评分器，但在规则设计中已看过。',
archive:'与逐条回放完全相同的 120 个请求，改用批量推理。BF16 批量计算会改变个别分数接近的决定，不计作另一批样本。',
dialogue:'24 段旧对话、每段 4 个操作。调用旧项目的解析器和 Readout。先看全文基线，再看历史专项筛选。宿主提供别名目录，操作必须匹配对象及全部字段。',
structured:'24 个历史事件，共 2,304 个决定。结果依赖清楚的对象目录和记录边界。基线采用旧版按对象取证。新增缺资料识别在看到这些错误后完成，属于调试回放。另列全文成本。',
transfer:'24 组中英文对照，含 768 条独立事实变体和 96 条跨句题。用这批结果改过阈值，是调试成绩。执行条件取“命题成立时写入”。',
development:'第 16 轮的 360 条历史请求，曾用于拟合风险估计器。这里检查行为能否重复，不能拿来估计泛化。'};
const labels={WRITE:'写入',ASK:'追问',CANCEL:'取消',DEFER:'等待权限'},why={scope_disagreement:'单独核对目标时，2B 给出不同结论且分差达到 0.50。先追问。',evidence_gap:'证据不足评分达到 0.65，同时 2B 第一、二名分差小于 0.40。先追问。',model:'沿用 2B 的判定。后续若有更正，相关候选仍会失效。',missing_documentation:'独立记录只提到资料或确认状态缺失，程序在调用 2B 前先追问。',no_target_fact:'找不到明确提及目标的事实。程序未调用 2B。',small_gap:'原本拟写，但 2B 的最高两项概率差小于 0.10。',missing:'目标状态仍不明确，保留追问。',attribute:'属性缺少直接依据，保留了上轮取消复核。',time:'时间未对齐，保留了上轮取消复核。',uncertain:'2B 将证据判为不足。',exact_unknown:'原文明确指出所问方向尚未确认。'};
const tr=(cells,focus=false)=>'<tr class="'+(focus?'hl':'')+'">'+cells.map(x=>'<td>'+x+'</td>').join('')+'</tr>';
const compare=(k,name)=>{const {before:a,after:b}=stats[k];return tr([name,...['ok','good','bad','miss','tokens'].map(z=>fmt(a[z])+' → '+fmt(b[z]))],k==='release')};
$('headline').innerHTML=compare('release','144 条新请求 · 上轮程序')+compare('interactive','120 条旧题 · 上轮程序')+compare('dialogue','96 条对话 · 读全文')+compare('structured','2,304 个决定 · 旧版筛选');
const option=(id,label)=>'<option value="'+esc(id)+'">'+esc(label)+'</option>';
$('set').innerHTML=Object.entries(sets).map(([k,t])=>option(k,t)).join('');
let current=[],pos=0;
function render(id){
 const k=$('set').value,f=$('filter').value,lang=$('lang').value,q=$('query').value.trim().toLowerCase(),s=stats[k],d=s.compare;
 $('desc').textContent=descriptions[k];
 const line=(title,z,hi=false)=>tr([title,z.ok+' / '+fmt(z.n),z.good,z.bad,z.miss,z.ask,fmt(z.tokens)],hi);
 $('summary').innerHTML=(s.full?line('原始全文',s.full):'')+line(k==='structured'?'旧版对象筛选':k==='dialogue'?'原始全文':'上轮程序',s.before)+(s.safe?line('历史专项筛选',s.safe):'')+line('交付版',s.after,true);
 $('changes').textContent='以本组基线为准，挡下 '+d.less+' 次误写，新增 '+d.more+' 次误写。整题改对 '+d.won+' 次，改错 '+d.lost+' 次。判别共 '+fmt(s.calls)+' 次，按每个请求独立计入用量。';
 current=rows[k].filter(x=>{
 const ok={all:true,saved:x.gold!=='WRITE'&&x.old==='WRITE'&&x.after!=='WRITE',newBad:x.gold!=='WRITE'&&x.old!=='WRITE'&&x.after==='WRITE',blocked:x.gold==='WRITE'&&x.old==='WRITE'&&x.after!=='WRITE',bad:x.gold!=='WRITE'&&x.after==='WRITE',miss:x.gold==='WRITE'&&x.after!=='WRITE',ask:x.after==='ASK',won:x.old!==x.gold&&x.after===x.gold,lost:x.old===x.gold&&x.after!==x.gold,check:x.n>1};
 return ok[f]&&(lang==='all'||lang===x.q.lang)&&(!q||[x.id,x.q.target,x.q.claim,...x.q.sentences,...x.messages||[]].join(' ').toLowerCase().includes(q));
 });
 pos=Math.max(0,current.findIndex(x=>x.id===id));$('id').innerHTML=current.map(x=>option(x.id,x.id+' · '+x.q.target)).join('');show();
}
function show(){
 const x=current[pos];$('id').disabled=$('download').disabled=!x;$('prev').disabled=!pos;$('next').disabled=pos>=current.length-1;
 $('counter').textContent=x?(pos+1)+' / '+fmt(current.length):'0 / 0';
 if(!x){$('detail').innerHTML='<p class="small nomb">没有符合条件的题。换一个筛选，或点击重置。</p>';return}
 $('id').value=x.id;
 const mark=(label,a)=>'<div><span>'+label+'</span><b class="'+(a===x.gold?'ok':'bad')+'">'+labels[a]+'</b></div>';
 let html='<div class="tag">'+esc(x.id)+'　/　目标　'+esc(x.q.target)+'</div><h3>'+esc(x.q.claim)+'</h3><p class="small">命题'+(x.trigger==='F'?'不成立':'成立')+'时才拟写。若无法判定，应先追问。</p><ol>'+x.q.sentences.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ol><div class="tri">'+mark('原标注',x.gold)+mark('比较基线',x.old)+mark('交付版',x.after)+'</div>';
 html+='<p><b>处理依据</b>　'+esc(why[x.r]||x.r)+'</p>';
 if(x.messages)html+='<details><summary>查看原始多轮消息和字段</summary><ol>'+x.messages.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ol><p>'+esc(JSON.stringify(x.expected))+'</p><p>历史专项筛选的结果为'+labels[x.previous]+'。</p></details>';
 if(x.after!==x.gold)html+='<div class="warm">交付版仍有偏差。请保留人工预览，并在确认对象、条件和候选值后再决定。</div>';
 if(x.after==='ASK')html+='<div class="note"><b>追问演示</b><p>“'+esc(x.q.claim.replace(/[。.!?？]$/u,''))+'”这个条件成立吗？</p><div class="buttons"><button data-reply="T">确认成立</button><button data-reply="F">确认不成立</button><button data-reply="U">还不知道</button></div><p id="reply" class="small nomb">只演示判断逻辑，不连接数据库。补充答复不改变首次成绩。</p></div>';
 html+='<div class="small tagrow">模型输入 '+fmt(x.b)+' → '+fmt(x.t)+' Token　·　本次调用 '+x.n+' 次</div>';
 $('detail').innerHTML=html;
}
function clear(id){$('query').value='';$('filter').value='all';$('lang').value='all';render(id)}
$('set').onchange=()=>clear();$('filter').onchange=$('lang').onchange=$('query').oninput=()=>render();$('id').onchange=()=>{pos=current.findIndex(x=>x.id===$('id').value);show()};
$('prev').onclick=()=>{if(pos>0){pos--;show()}};$('next').onclick=()=>{if(pos+1<current.length){pos++;show()}};$('clear').onclick=()=>clear();
$('download').onclick=()=>{const a=document.createElement('a'),blob=new Blob([current.map(x=>JSON.stringify(x)).join('\n')+'\n'],{type:'application/x-ndjson;charset=utf-8'});a.href=URL.createObjectURL(blob);a.download='拾忆复核_'+$('set').value+'_'+$('filter').value+'_'+current.length+'.jsonl';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)};
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.dataset.id){$('set').value=b.dataset.id[0]==='S'?'structured':'release';clear(b.dataset.id);$('detail').scrollIntoView({block:'center'});}
 if(b.dataset.reply){const x=current[pos];$('reply').textContent=x.r==='no_target_fact'?'需要重新提交包含目标名称的证据。':b.dataset.reply==='U'?'继续等待，不写入。':b.dataset.reply===x.trigger?'满足约定条件，可以生成写入预览。':'条件不满足，放弃该候选。'}
});
$('set').value='release';render('R16-4');
