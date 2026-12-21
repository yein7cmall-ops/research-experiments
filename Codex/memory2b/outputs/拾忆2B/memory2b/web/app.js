'use strict';
const $=k=>document.getElementById(k), value=k=>$(k).value.trim(),token=document.querySelector('meta[name=session]').content;
const h=x=>String(x??'').replace(/[<>"'&]/g,ch=>({'<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;','&':'&amp;'}[ch]));
const asText=x=>typeof x==='string'?x:JSON.stringify(x),b=(s,act,id,cls='link')=>'<button class="'+cls+'" data-act="'+act+'" data-id="'+h(id)+'">'+h(s)+'</button>';
let scope='我的项目',state={active:{},writable:false,pending:[],history:[]},selected=new Set(),editing=null,busy=false;
const actions={ASK:'需要追问',WRITE:'建议写入',CANCEL:'取消',PENDING:'判断中',DEFER:'当前只读',COMMITTED:'已写入',STALE:'已失效',IGNORE:'已忽略',FAILED:'未完成',EXPIRED:'已超时'};
const reasons={missing_documentation:'记录缺少结论，不能据此认定事实成立或不成立',scope_disagreement:'单看目标证据时，2B 的判断与全文冲突',model:'模型已给出明确判断',small_gap:'两项分数过于接近',uncertain:'证据不足',missing:'没有确认所问事实',time:'时间不一致',attribute:'证据可能指向其他属性',exact_unknown:'原文明确说尚不清楚',evidence_gap:'另一对象或相近属性可能干扰了判断',would_replace:'已有不同的已存值',untrusted_text:'引用或示例不能直接用来写入',no_target_fact:'证据里没有目标名称',ambiguous_names:'两个对象的名字重叠',target_mismatch:'条件与目标不匹配',missing_source:'来源字段已失效',value_not_in_source:'找不到候选值的原文依据',explicit_answer:'用户已明确回复'};
const events={commit:'写入',grant:'允许写入',revoke:'切换只读',withdraw:'撤回版本',answer:'回答追问',request:'收到候选',stale:'旧候选失效',failure:'未写入',cancel:'用户取消',judged:'模型判断',invalidate_derived:'关联记忆失效',forget:'清除字段',invalidate:'废弃候选',missing_source:'缺少来源'};
const examples={risky:['出行.行李','带笔记本电脑','橙色背包','灰色背包','橙色背包能放下这台笔记本电脑。','我试了试，橙色背包能装下我的平板电脑。\n灰色背包放不下这台笔记本电脑。'],clear:['预约.西馆','可预约','西馆','东馆','西馆接受预约','西馆明确接受预约。'],unknown:['预约.西馆','可预约','西馆','东馆','西馆接受预约','东馆不接受预约。\n西馆的规定还未公布。']};
function banner(text='',bad=false){$('banner').textContent=text;$('banner').className=bad?'warn':''}
async function api(op,data={}){
 const res=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Memory-Session':token},body:JSON.stringify({op,scope,...data})});
 const result=await res.json();if(!res.ok||!result.ok)throw Error(result.error||'操作未完成。');return result.result;
}
function updateButtons(){
 if(!$('new'))return;
 for(const el of document.querySelectorAll('button'))el.disabled=busy;
 if(busy)return;
 for(const id of ['new','save','check'])$(id).disabled=!state.writable;
 for(const el of document.querySelectorAll('.requiresWrite'))el.disabled=!state.writable;
 for(const id of ['send','peek'])$(id).disabled=!selected.size;
}
async function run(fn,wait){
 if(busy)return;busy=true;updateButtons();banner(wait||'');
 try{await fn()}catch(e){banner(e.message||String(e),true);try{await reload()}catch{}}
 finally{busy=false;updateButtons()}
}
function confirm(title,text,yes='确认'){
 return new Promise(resolve=>{
  $('dialogTitle').textContent=title;$('dialogText').textContent=text;$('yes').textContent=yes;
  $('dialog').returnValue='no';$('yes').disabled=$('no').disabled=false;
  $('yes').onclick=()=>$('dialog').close('yes');$('no').onclick=()=>$('dialog').close('no');
  $('dialog').onclose=()=>resolve($('dialog').returnValue==='yes');$('dialog').showModal();
 })
}
function selectedView(){ $('picked').textContent='已选 '+selected.size+' 项';$('sourcesList').textContent=selected.size?[...selected].join('、'):'请先勾选一条或多条事实记录。';updateButtons()}
function hideEdit(){$('editor').hidden=true;editing=null;$('field').readOnly=false;$('value').value='';$('field').value=''}
function output(id,text,warn=false){$(id).textContent=text;$(id).hidden=false;$(id).classList.toggle('warn',warn)}
const fmtTime=t=>new Date(t*1000).toLocaleTimeString('zh-CN',{hour12:false});
function render(){
 $('scope').value=scope;$('activeScope').textContent=scope;$('led').className=state.writable?'on':'';
 $('access').textContent=state.writable?'允许写入本地数据库':'只读，开启后可添加和核对记录';$('toggle').textContent=state.writable?'切换为只读':'允许本地写入';
 const active=Object.values(state.active);$('number').textContent=String(active.length);
 const have=new Set(active.map(x=>x.key));selected=new Set([...selected].filter(k=>have.has(k)));
 $('list').innerHTML=active.map(r=>'<div class="item"><label class="item-head"><input type="checkbox" data-key="'+h(r.key)+'" '+(selected.has(r.key)?'checked':'')+'><span>'+h(r.key)+'</span></label><p>'+h(asText(r.value))+'</p><div class="item-actions"><span class="meta">'+h(({explicit:'手动确认',model_checked:'核对后写入',user_confirmed:'追问后确认'})[r.origin]||r.origin)+' · '+fmtTime(r.created)+'</span>'+b('查看依据','explain',r.key,'link')+b('更正','edit',r.key,'link requiresWrite')+b('撤回此版本','undo',r.key,'link requiresWrite')+b('清除字段','forget',r.key,'link danger requiresWrite')+'</div></div>').join('')||'<div class="empty">此空间还没有记录。<br>允许写入后可手动添加，或先试一次候选核对。</div>';
 $('pn').textContent=String(state.pending.length);
 $('queue').innerHTML=state.pending.map(r=>{
  const detail=r.detail,can=r.action==='ASK'&&!detail.requires_resubmit;
  return '<div class="ticket"><div class="space"><strong>'+h(r.key)+'</strong><span class="pill">'+h(actions[r.action])+'</span></div>'+
  (r.action==='PENDING'?'<p>2B 正在判断。</p>':'<p>候选值　'+h(asText(r.proposed))+'</p>')+
  '<p class="small">'+h(detail.question||detail.claim||'')+'</p><p class="small muted">'+h(reasons[detail.reason]||'')+'　·　'+fmtTime(r.deadline)+' 前有效</p><div class="flex">'+
  (r.action==='WRITE'?b('确认写入','commit',r.ticket,'solid requiresWrite'):can?b('条件成立','yes',r.ticket,'solid requiresWrite')+b('条件不成立','no',r.ticket,'requiresWrite')+b('还不确定','later',r.ticket,'link'):'')+b('放弃候选','cancel',r.ticket,'link danger')+'</div></div>'
 }).join('')||'<p class="small muted">没有等待你处理的候选。</p>';
 $('events').innerHTML=state.history.map(r=>'<div class="timeline"><time>'+fmtTime(r.at)+'</time><b>'+h(events[r.event]||r.event)+'</b><span>'+h(r.k||'整个空间')+'</span><span>'+h(reasons[r.reason]||actions[r.reason]||({explicit:'手动',intent:'条件判断',user_confirmed:'回复已确认',model_checked:'判断已确认',evidence_changed:'来源已更新'})[r.reason]||'')+'</span></div>').join('')||'<p class="muted small">本空间还没有操作记录。</p>';
 if(!state.writable)hideEdit();selectedView();
}
async function reload(){
 const [view,health]=await Promise.all([api('snapshot'),api('health')]);state=view;render();
 $('health').textContent=health.ready?'●　2B 已加载':health.available?'●　2B 本机待命':'未找到 2B 模型';
}
function editor(r=null){
 editing=r;$('editor').hidden=false;$('field').readOnly=!!r;$('field').value=r?r.key:'';$('value').value=r?asText(r.value):'';
 $('editTitle').textContent=r?'更正已确认的值':'手动录入已确认的事实';$(r?'value':'field').focus();
}
function clearOutput(){$('answer').hidden=true;$('last').hidden=true}
$('open').onclick=()=>run(async()=>{
 const n=value('scope');if(!n)throw Error('请填写空间名称。');if(n===scope)return reload();
 const old=scope;scope=n;selected.clear();hideEdit();clearOutput();$('message').value='';$('propose').reset();sourceChanged();
 try{await reload()}catch(e){scope=old;throw e}
});
$('scope').onkeydown=e=>{if(e.key==='Enter')$('open').click()};
$('refresh').onclick=()=>run(async()=>{clearOutput();await reload()});
$('toggle').onclick=()=>run(async()=>{
 if(state.writable&&!(await confirm('切换为只读','当前空间待确认的候选将会失效。已经保存的记忆会保留。','切换为只读')))return;
 await api('permission',{enabled:!state.writable});clearOutput();await reload();
});
$('new').onclick=()=>editor();$('closeEdit').onclick=hideEdit;
$('editor').onsubmit=e=>{e.preventDefault();run(async()=>{
 const field=value('field'),content=value('value'),old=editing||(Object.hasOwn(state.active,field)?state.active[field]:null);
 if(!field||!content)throw Error('请完整填写字段和值。');
 if(old&&!(await confirm('确认更正这条记忆',field+'\n旧值　'+asText(old.value)+'\n新值　'+content+'\n依赖旧值的候选和派生记忆会失效。','保存新值')))return;
 await api('remember',{key:field,value:content,expected_version:old?.version||''});selected.add(field);hideEdit();clearOutput();await reload();banner('已保存到当前空间。');
})};
$('list').onchange=e=>{const k=e.target.dataset.key;if(k===undefined)return;if(e.target.checked)selected.add(k);else selected.delete(k);$('answer').hidden=true;selectedView()};
document.addEventListener('click',e=>{
 const el=e.target.closest('button');if(!el)return;
 if(el.dataset.example){
  const sample=examples[el.dataset.example];['dest','proposed','target','other','claim','evidence'].forEach((k,i)=>$(k).value=sample[i]);$('source').value='text';sourceChanged();$('last').hidden=true;$('claim').focus();return
 }
 const {id,act}=el.dataset;if(!act)return;
 if(act==='edit'){editor(state.active[id]);return}
 run(async()=>{
  if(act==='explain'){
   const v=await api('explain',{key:id});if(!v)throw Error('此记录已失效，请刷新。');
   const d=v.decision||{},lines=['当前字段　'+id, '来源　'+({explicit:'手动保存的已确认事实',model_checked:'本机模型复核通过',user_confirmed:'用户已明确回答追问'})[v.origin]];
   if(d.claim)lines.push('条件　'+d.claim);if(d.model_action)lines.push('2B 原判断　'+actions[d.model_action]);
   if(d.reason)lines.push('决定依据　'+(reasons[d.reason]||d.reason));if(d.tokens!==undefined)lines.push('判别输入　'+d.tokens+' Token');
   if(v.dependencies.length)lines.push('依赖记录　'+v.dependencies.map(e=>e.key).join('、'));
   if(d.evidence_hash)lines.push('证据指纹　'+d.evidence_hash.slice(0,16));lines.push('当前版本　'+v.version.slice(0,16));
   await confirm('这项记忆从哪里来',lines.join('\n'),'知道了');return;
  }
  if(act==='undo'||act==='forget'){
   const x=state.active[id],wipe=act==='forget';
   if(!x||!await confirm(wipe?'清除整个字段？':'撤回这个版本？',id+'\n'+(wipe?'所有历史值都将从当前记忆库中移除，无法通过撤回找回。':'如有更早的有效记录，它将恢复。')+'\n依赖此值的其他结果也会失效。',wipe?'清除字段':'撤回'))return;
   await api(wipe?'forget':'withdraw',wipe?{key:id,expected_version:x.version}:{key:id,version:x.version});hideEdit();clearOutput();await reload();return
  }
  const item=state.pending.find(x=>x.ticket===id);if(!item)throw Error('候选状态已变化，请刷新。');
  if(act==='commit'){await api('commit',{ticket:id});selected.add(item.key);banner('已确认并写入。')}
  else if(act==='cancel'){await api('cancel',{ticket:id});banner('已放弃候选，现有值没有改变。')}
  else{
   const answer={yes:'T',no:'F',later:'U'}[act],willWrite=answer===item.detail.write_when;
   let replace=false;
   if(willWrite&&item.detail.replacing){replace=await confirm('确认替换已有记忆',item.key+'\n当前值　'+asText(state.active[item.key]?.value)+'\n候选值　'+asText(item.proposed),'替换');if(!replace)return}
   const r=await api('answer',{ticket:id,answer,confirm_replace:replace,auto_commit:true});
   if(r.action==='COMMITTED')selected.add(item.key);banner(({COMMITTED:'回答已确认，候选值已写入。',ASK:'继续等待，没有写入。',CANCEL:'条件未满足，没有写入。'})[r.action]||r.action)
  }
  clearOutput();await reload()
 })
});
function sourceChanged(){const from=$('source').value==='stored';$('evidenceLabel').hidden=from;$('evidence').required=!from;$('storedOptions').hidden=!from;selectedView()}
$('source').onchange=sourceChanged;
$('propose').onsubmit=e=>{e.preventDefault();run(async()=>{
 const opts={key:value('dest'),value:value('proposed'),request_id:crypto.randomUUID()},q={claim:value('claim'),target:value('target'),other:value('other')};
 const use=$('source').value==='stored';let data;
 if(use){if(!selected.size)throw Error('请选择一条或多条来源记录。');data={...opts,...q,sources:[...selected],separate_records:$('separate').checked}}
 else data={...opts,condition:{...q,evidence:value('evidence')}};
 $('last').hidden=true;const r=await api(use?'from_memory':'propose',data),v=r.detail||{};
 const text=[v.model_action?'2B 原判断　'+actions[v.model_action]:'未调用模型','处理结果　'+(actions[r.action]||r.action),reasons[v.reason||r.reason]||'',v.tokens!==undefined?'模型输入　'+v.tokens+' Token':'',v.check_tokens?'第二次只核对目标句，用了 '+v.check_tokens+' 个 Token（已计入总量）':v.reason==='evidence_gap'?'证据不足评分 '+v.risk.unknown.toFixed(2)+'，模型分差 '+v.gap.toFixed(2):'',r.action==='WRITE'||r.action==='ASK'?'请在下方“待处理”中确认，未自动保存。':'当前记忆未改变。'].filter(Boolean).join('\n');
 output('last',text,r.action==='ASK');await reload();banner('');
},'正在本机核对。第一次加载模型可能需要几十秒。')};
$('peek').onclick=()=>run(async()=>{const x=await api('context',{keys:[...selected]});output('answer',x.text+'\n共 '+x.bytes+' 字节。'+(x.skipped.length?' 超过预算未带入的字段为 '+x.skipped.join('、'):'') )});
$('askForm').onsubmit=e=>{e.preventDefault();run(async()=>{
 const x=await api('chat',{keys:[...selected],message:value('message')});
 output('answer',x.text+'\n\n使用的字段　'+(x.sources.join('、')||'无')+'\n输入 '+x.usage.input+' / 输出 '+x.usage.output+' Token'+(x.truncated?'　已达到输出上限':'')+(x.skipped.length?'\n已跳过　'+x.skipped.join('、'):''));
 await reload();banner('')
},'2B 正在根据选中的当前记忆作答。')};
$('stop').onclick=()=>run(async()=>{if(!await confirm('退出本地程序','保留已保存的记录，关闭本地服务并释放模型。','退出'))return;await api('shutdown');document.body.innerHTML='<main class="wrap"><div class="top"><h1>本地服务已退出</h1></div><p>可以关闭本页。再次启动时将加载之前的记忆。</p></main>';busy=true});
run(reload);
