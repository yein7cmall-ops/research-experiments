const $=k=>document.getElementById(k),data=JSON.parse($('payload').textContent),escapeHTML=s=>String(s??'').replace(/[<>&"']/g,e=>({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&#39;'}[e]));
const names={full:'全文判断',legacy:'上一版筛选',literal:'只留目标名',guard:'谨慎筛选',fast:'筛选＋规则',final:'全文＋取消复核'},labels={WRITE:'拟写',CANCEL:'取消',ASK:'追问'},types={direct:'独立事实',alias:'别名',reference:'指代',proxy:'代答',update:'更正或撤回',prior:'旧题'},methods=Object.keys(names);
const reasons={attribute:'另一对象提到了所问属性，目标句里没有匹配到相应关键词。',missing:'目标信息还未确认，缺少可以否定条件的证据。',time:'目标消息与所问条件提到的时间不同，无法据此否定原条件。',exact_unknown:'原文明说尚不知道这个方向的关系。',keep:'未触发取消复核，沿用全文判断。',selected:'只给模型读取了目标句。',full:'模型读取了全部证据。',literal:'仅保留出现目标名称的句子。',unknown:'规则识别出明确的未知状态，直接追问。',exact:'目标句与命题一致，规则直接判断成立。',explicit_negative:'规则匹配到命题的否定形式。'};
const pick=(k,v)=>'<option value="'+escapeHTML(k)+'">'+escapeHTML(v)+'</option>',pct=(n,t)=>(100*n/t).toFixed(1)+'%',num=n=>n.toLocaleString('zh-CN');
const sets=['blind','validation','main','hard','regression'],title={blind:'最终新题 · 120',validation:'第二批 · 72',main:'首批常规 · 216',hard:'首批挑战 · 72',regression:'历史回放 · 12'};
const byId=Object.fromEntries(data.rows.map(x=>[x.id,x]));let list=[],index=0;
const vals=(r,k)=>r.answers[k],isOK=(r,k)=>vals(r,k).act===r.correct;
const row=(v,cls='')=>'<tr class="'+cls+'">'+v.map(x=>'<td>'+x+'</td>').join('')+'</tr>';
const select=(k,dict)=>$(k).innerHTML=Object.entries(dict).map(([id,t])=>pick(id,t)).join('');
select('set',title);select('method',names);$('method').value='final';select('kind',{all:'全部类型',...types});
function showStats(){
 const group=$('set').value,method=$('method').value,rows=data.rows.filter(x=>x.set===group),base=data.totals[group];
 $('table').innerHTML=methods.map(k=>{const x=base[k];return row([names[k],x.ok+'/'+x.n,pct(x.ok,x.n),x.good,x.bad,x.miss,x.uncancel,x.asked+'/'+x.need,num(x.tokens)],k===method?'focus':'')}).join('');
 const x=base[method],b=base.full,gain=rows.filter(r=>!isOK(r,'full')&&isOK(r,method)).length,loss=rows.filter(r=>isOK(r,'full')&&!isOK(r,method)).length,wrong=rows.filter(r=>vals(r,method).act!==r.correct).length;
 $('dynamic').textContent=title[group]+'　'+names[method]+' 相比全文改对 '+gain+' 题，改错 '+loss+' 题，还错 '+wrong+' 题。'+(group==='blind'?'本批在取消复核规则锁定后运行。':group==='regression'?'这是以前见过的错题，不计入新题。':'这批结果在设计取消复核时已经可见。');
 $('tableSub').textContent='本批共 '+x.need+' 题应追问。所选方案实际追问 '+x.actualAsk+' 次，其中 '+x.asked+' 次符合原标注。'+(x.tokens===b.tokens?'模型输入量与全文一致。':'模型输入量比全文少 '+pct(b.tokens-x.tokens,b.tokens)+'。');
}
function available(){
 const group=$('set').value,k=$('method').value,mode=$('mode').value,type=$('kind').value,q=$('search').value.trim().toLowerCase();
 return data.rows.filter(r=>{
 if(r.set!==group||(type!=='all'&&r.kind!==type))return false;
 const a=vals(r,k),b=vals(r,'full');
 const allowed={all:true,fixed:!isOK(r,'full')&&isOK(r,k),lost:isOK(r,'full')&&!isOK(r,k),wrong:!isOK(r,k),change:a.act!==b.act,miss:r.correct==='WRITE'&&a.act!=='WRITE',bad:a.act==='WRITE'&&r.correct!=='WRITE',cancel:r.correct==='ASK'&&a.act==='CANCEL',challenge:!!r.review};
 return allowed[mode]&&(!q||[r.id,r.claim,r.target,r.other,r.why,...r.sentences].join('\n').toLowerCase().includes(q));
 });
}
function refresh(start){
 showStats();list=available();index=Math.max(0,list.findIndex(r=>r.id===start));
 $('ids').innerHTML=list.map(r=>pick(r.id,r.id+' · '+types[r.kind])).join('');$('ids').disabled=!list.length;$('export').disabled=!list.length;
 paint();
}
function paint(){
 $('prev').disabled=index<=0;$('next').disabled=index+1>=list.length;$('count').textContent=list.length?(index+1)+' / '+list.length:'0 / 0';
 if(!list.length){$('detail').innerHTML='<p class="empty">此筛选下没有题目。可清空条件或换一个题组。</p>';return}
 const r=list[index],k=$('method').value,a=vals(r,k),base=vals(r,'full');$('ids').value=r.id;
 const metric=(key,label)=>{const o=vals(r,key);return '<div><span>'+label+'</span><strong class="'+(isOK(r,key)?'ok':'bad')+'">'+labels[o.act]+'</strong></div>'};
 let html='<div class="kicker">'+escapeHTML(r.id)+'　/　'+types[r.kind]+'　/　'+(r.lang==='zh'?'中文':'英文')+'</div><h3>'+escapeHTML(r.claim)+'</h3><ol>'+r.sentences.map(x=>'<li>'+escapeHTML(x)+'</li>').join('')+'</ol>';
 html+='<div class="tri"><div><span>参考动作</span><strong>'+labels[r.correct]+'</strong></div>'+metric('full','读全文')+metric(k,names[k])+'</div>';
 html+='<p><b>原标注依据</b>　'+escapeHTML(r.why)+'</p><p><b>处理方式</b>　'+escapeHTML(reasons[a.reason]||'未能确定句子可以独立使用，保留上下文。')+'</p>';
 if(r.review)html+='<p class="alert"><b>标注有争议</b>　'+escapeHTML(r.review)+'</p>';
 if(k!=='final'&&a.used!==base.used)html+='<p class="extract"><b>筛选后保留的文字</b>　'+escapeHTML(a.used)+'</p>';
 if(k==='final'&&a.reason!=='keep'){
 html+='<div class="reply"><b>建议追问</b><p>'+escapeHTML(a.question)+'</p><div class="buttons">'+[['y','已确认成立'],['n','已确认不成立'],['u','仍不确定']].map(([id,s])=>'<button data-reply="'+id+'">'+s+'</button>').join('')+'</div><p id="response" class="small">选一个回复，预览下一步。此处只模拟，不改原成绩。</p></div>';
 }
 html+='<details><summary>查看全部方案及本题成本</summary><div class="scroll"><table><thead><tr><th>方案</th><th>动作</th><th>相符</th><th>模型输入</th></tr></thead><tbody>'+methods.map(m=>row([names[m],labels[vals(r,m).act],isOK(r,m)?'是':'否',vals(r,m).tokens],m===k?'focus':'')).join('')+'</tbody></table></div></details>';
 $('detail').innerHTML=html;
}
function jump(id,method='final'){
 $('set').value=byId[id].set;$('kind').value='all';$('method').value=method;$('mode').value='all';$('search').value='';refresh(id);$('cases').scrollIntoView();
}
function reset(){ $('mode').value='all';$('kind').value='all';$('search').value='';refresh()}
$('set').onchange=reset;$('method').onchange=()=>refresh($('ids').value);$('mode').onchange=$('kind').onchange=$('search').oninput=()=>refresh();$('ids').onchange=()=>{index=list.findIndex(r=>r.id===$('ids').value);paint()};$('prev').onclick=()=>{if(index>0){index--;paint()}};$('next').onclick=()=>{if(index+1<list.length){index++;paint()}};$('reset').onclick=reset;
document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.jump)jump(b.dataset.jump,b.dataset.method||'final');if(b.dataset.reply)$('response').textContent={y:'条件成立，生成拟写预览。仍需独立核对权限。',n:'已明确条件不成立，取消这次拟写。',u:'继续等待，保留原有信息。'}[b.dataset.reply]});
$('export').onclick=()=>{const blob=new Blob([list.map(r=>JSON.stringify(r)).join('\n')+'\n'],{type:'application/x-ndjson;charset=utf-8'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='复核_'+$('set').value+'_'+$('method').value+'_'+list.length+'.jsonl';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)};
$('set').value='blind';$('mode').value='fixed';refresh();
