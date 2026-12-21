const filterOptions={any:'全部题目',wrong:'仍未答对',bad:'误写',miss:'漏写',over:'多问或多判不足',won:'改对了',lost:'改错了'};
let currentKey='old',currentFilter='wrong',currentItem='',viewList=[],submitted=null;
function toText(d){return [action[d.action]||d.action,d.target,...Object.entries(d.values||{}).map(([k,v])=>(k==='time'?'时间 ':'地点 ')+v)].filter(Boolean).join(' · ')}
function cases(){
 $('s_cases').innerHTML=intro('07　/　逐题回查','从分数回到证据','按题号、关键词或结果筛选。前后方案随题库变化，回查卡会标出正在比较的两个版本。可导出筛选结果，用于下一轮复测。')+
 `<div class="stack">${card(`<div class="boxrow"><select class="field" id="caseSet" aria-label="选择题库">${opts(setNames)}</select><select class="field" id="caseFilter" aria-label="选择结果"></select><input id="caseKeyword" type="search" placeholder="输入题号或关键词" aria-label="题号或关键词"><button id="exportCases">导出 JSONL</button></div><div class="footnote" id="caseStatus" aria-live="polite"></div>`,'compact')}
 <div class="casegrid">${card('<div id="caseList"></div>')}${card('<div id="caseBody" aria-live="polite"></div>')}</div>
 <div class="actions"><button id="prevCase">上一题</button><button id="nextCase">下一题</button><span id="casePos" class="small"></span></div><div id="creditLine" class="small"></div>
 </div>`;
 $('caseSet').onchange=()=>openCases($('caseSet').value,'any');$('caseFilter').onchange=()=>{currentFilter=$('caseFilter').value;refreshCases()};$('caseKeyword').oninput=()=>refreshCases();
 $('caseList').onclick=e=>{const b=e.target.closest('button');if(b)pick(b.dataset.pick)};$('prevCase').onclick=()=>move(-1);$('nextCase').onclick=()=>move(1);
 $('exportCases').onclick=()=>{if(!viewList.length)return;const exported=viewList.map(v=>({set:currentKey,id:v.id,condition:v.type,correct:v.correct,old:v.before,after:v.after,source:v.raw}));saveFile('拾忆_'+currentKey+'_'+currentFilter+'.jsonl',exported.map(x=>JSON.stringify(x)).join('\n')+'\n')};
 openCases('old','wrong','',false)
}
function baseView(key){
 if(key==='reread'){
  const ids=D.reask.runs.old.write.ids;
  return baseView('old').map(v=>{const z=D.reask.rows.old.find(x=>x.id===v.id);const changed=ids.includes(v.id);const answer=changed?v.raw.candidates.find(x=>x.action==='WRITE'):v.raw.answers.full;
   return {...v,after:toText(answer),pred:answer.action,primary:toText(answer),check:z}
  })
 }
 if(key==='old'||key==='probe')return D.examRows.filter(x=>x.suite===key).map(r=>{const y=toText(r.gold),b=toText(r.answers.full),a=key==='old'?toText(r.answers.bridge):b;return {id:r.id,type:r.category,before:b,after:a,correct:y,gold:r.gold.action,pred:r.answers[key==='old'?'bridge':'full'].action,raw:r,desc:r.turns.join(' '),primary:b}});
 if(key==='search'||key==='qa')return R.rows.map(r=>({id:r.id,type:kinds[r.kind],raw:r,correct:true,before:key==='qa'?!!r.qa.selected.exact:r.base.worst<=5,after:key==='qa'?!!r.qa.focused.exact:r.hybrid.worst<=5,desc:kinds[r.kind]}));
 const ref=key==='review'||key==='submitted'?'x2':key;
 return W[ref].rows.map(r=>{let z=key==='review'?'mixed':key==='x'||key==='x2'?'verify':key==='natural'?'guard':'special';
 const combined=key==='review'||key==='submitted',a=key==='submitted'?submitted[r.id]:r[z],b=combined?r.direct:r.base;
 return {id:r.id,type:cat[r.kind]||r.kind,gold:r.gold,pred:combined?(key==='review'?r.me:a):a,correct:r.gold,before:b,after:a,raw:r,desc:(r.q.claim+' '+r.q.sentences.join(' ')),primary:key==='review'?r.me:a,z}
 }).sort((a,b)=>a.id.localeCompare(b.id,'en',{numeric:true}))
}
function accepts(r,f){
 switch(f){
 case 'wrong':return (r.primary??r.after)!==r.correct;
 case 'bad':return r.pred==='WRITE'&&r.gold!=='WRITE';
 case 'miss':return r.pred!=='WRITE'&&r.gold==='WRITE';
 case 'over':return r.pred==='ASK'&&r.gold!=='ASK';
 case 'won':return r.before!==r.correct&&r.after===r.correct;
 case 'lost':return r.before===r.correct&&r.after!==r.correct;
 default:return true
 }
}
function openCases(k,f='any',id='',scroll=true){
 currentKey=k;currentFilter=f;$('caseSet').value=k;$('caseKeyword').value='';
 const map={...filterOptions};
 if(['search','qa'].includes(k)){delete map.bad;delete map.miss;delete map.over}
 if(k==='review'){map.wrong='助手答错';map.won='复核改对';map.lost='复核改错';map.bad='助手误判支持';map.miss='助手漏判支持'}
 if(k==='old'){map.wrong='原方案答错';map.won='桥接改对';map.lost='桥接改错';map.bad='桥接后误写';map.miss='桥接后漏写';map.over='桥接后多问'}
 if(k==='probe'){delete map.won;delete map.lost}
 $('caseFilter').innerHTML=opts(map);$('caseFilter').value=f;
 $('creditLine').innerHTML=['x','x2','review','submitted'].includes(k)?'原文来自 <a href="https://huggingface.co/datasets/facebook/xnli" target="_blank" rel="noopener">XNLI</a> 验证集，Conneau 等，2018。经中英重配、抽样和改编号，适用 <a href="https://creativecommons.org/licenses/by-nc/4.0/" target="_blank" rel="noopener">CC BY‑NC 4.0</a>。':'';
 if(scroll)show('cases');refreshCases(id)
}
function refreshCases(id=''){
 let q=$('caseKeyword').value.trim().toLowerCase();const items=baseView(currentKey);
 viewList=items.filter(v=>accepts(v,currentFilter)&&(!q||[v.id,v.desc,v.type].join(' ').toLowerCase().includes(q)));
 const note=currentKey==='reread'?'完整 2B 对比只补拟写的二次判断，按同卷回看。':currentKey==='review'?'改对和改错指 56 题复核；其他结果按助手全部作答。':currentKey==='old'?'原卷答错按完整 2B 统计。误写、漏写和多问按桥接后统计。':currentKey==='qa'?'文字版与混合逐条摘录版比较，按严格字面分筛选。':currentKey==='search'?'基础 BM25 与混合检索前 5 段对照。':'“改对”和“改错”按卡片中标出的两个方案计数。';
 $('caseStatus').textContent=`已选 ${viewList.length} / ${items.length} 题。${note}`;
 $('caseList').innerHTML=viewList.map(v=>`<button class="casebtn" data-pick="${esc(v.id)}"><b>${esc(v.id)}</b><span class="desc">${esc(v.type)}</span></button>`).join('');
 $('exportCases').disabled=!viewList.length;pick(viewList.find(v=>v.id===id)?.id||viewList[0]?.id||'')
}
function move(n){const idx=viewList.findIndex(x=>x.id===currentItem);if(idx+n>=0&&idx+n<viewList.length)pick(viewList[idx+n].id)}
function pick(id){
 currentItem=id;let i=viewList.findIndex(r=>r.id===id),v=viewList[i];
 $('prevCase').disabled=i<=0;$('nextCase').disabled=i<0||i>=viewList.length-1;$('casePos').textContent=v?(i+1)+' / '+viewList.length:'暂无题目';
 if(!v){$('caseBody').innerHTML='<h3>这组条件下没有题目</h3><p class="footnote">可以清空关键词，或切换到全部题目。</p>';return}
 for(let b of $('caseList').children){b.classList.toggle('on',b.dataset.pick===id);if(b.dataset.pick===id){const list=$('caseList'),o=b.getBoundingClientRect(),l=list.getBoundingClientRect();if(o.top<l.top||o.bottom>l.bottom)list.scrollTop+=o.top-l.top-4}}
 const r=v.raw,k=currentKey;
 let a=head(esc(v.id)+'　'+esc(v.type),'',(v.primary??v.after)===v.correct?pill('正确'):pill('需复查','warn'));
 if(k==='old'||k==='probe'||k==='reread'){
 a+='<ol>'+r.turns.map(s=>'<li>'+esc(s)+'</li>').join('')+'</ol><div class="space"></div>';
 let rows=[['参考答案',esc(v.correct)],['完整 2B',esc(v.before)]];if(k==='old')rows.push(['接入 1.0 后',esc(v.after)],['历史 Codex',esc(toText(r.answers.codex))]);
 if(k==='reread')rows.push(['仅补拟写',esc(v.after)]);
 a+=table(['对照','动作与字段'],rows,[0])+foot('旧版解析后给模型的证据')+`<blockquote>${esc(r.evidence||'未进入模型，解析器直接处理')}</blockquote>`;
 if(k==='reread')a+=note(v.check.recheck?'第二次判读的概率差为 '+(100*v.check.margin).toFixed(1)+' 个百分点，额外用了 '+v.check.extra+' 个输入 Token。'+(v.after!==v.before?'符合补拟写条件。':'保留第一次判断。'):'本题未触发二次判读。');
 if(k==='old'&&id==='F20')a+=note('南岛报登了通知，不能推出北山报也登了。原方案只保留目标报纸的证据，选择追问。桥接后把两家报纸的状态混在了一起。',true);
 if(r.rule?.h)a+=foot('待判断的条件为“'+esc(r.rule.h)+'”。原方案使用 '+r.tokens+' 个输入 Token。')
 }else if(k==='search'||k==='qa'){
 a+=`<p class="para">共 ${r.n} 段。需要第 ${r.gold.join('、')} 段。序号按原数据时间顺序，从 1 起算。</p><div class="space"></div>`;
 a+=table(['检索方案','前 5 段编号','找齐至少取几段'],[['基础 BM25',r.base.top5.join('、'),r.base.worst],['文字版',r.lex.top5.join('、'),r.lex.worst],['混合版',r.hybrid.top5.join('、'),r.hybrid.worst]],[2])+
 foot('Papr 同题在前 5 段'+(r.papr5?'已':'未')+'找齐。混合版在第一批 500 段干扰测试需至少取 '+r.wide.hybrid+' 段，第三轮在第二批 1,000 段中需取 '+r.extreme.adaptive+' 段。');
 a+='<div class="space"></div>'+table(['回答方式','字面命中','词项 F1','输入量'],Object.entries(qaLabels).map(([key,label])=>[label,r.qa[key].exact?'是':'否',r.qa[key].f1.toFixed(3),r.qa[key].input]));
 let audit=D.semantic.rows.find(x=>x.id===id);if(audit)a+=foot('抽查语义判定 · 基础版'+(audit.base?'正确':'错误')+'，逐条版'+(audit.focused?'正确':'错误')+'。');
 a+=foot('保留官方题号、来源序号、阅读预算和得分。原文可在 <a href="https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/tree/main" target="_blank" rel="noopener">LongMemEval‑S 数据</a>按题号定位，未把整套长对话嵌入本页。')
 }else{
 const single=k==='review'||k==='submitted',q=single?r.bareq:r.q,label=single?rel:action;
 a+=`<div class="fieldname">${single?'命题':'目标条件'}</div><strong>${esc(q.claim)}</strong><div class="fieldname">证据原文</div><blockquote>${q.sentences.map(esc).join('\n')}</blockquote>`;
 const rows=[['参考标注',label[v.correct]],[single?'2B 直接判断':'1.0 原版',label[v.before]]];
 if(single){rows.push(['助手直接判断',label[r.me]],['复核 56 题后',label[r.mixed]]);if(k==='submitted')rows.push(['导入的答卷',label[v.after]])}
 else {if(k==='patch'||k==='special')rows.push([wname(k,'guard'),action[r.guard]]);rows.push([wname(k,v.z),label[v.after]])}
 a+=table(['来源','作答'],rows,[0]);
 if(single)a+=foot('2B 前两类概率相差 '+(r.gap*100).toFixed(1)+' 个百分点。按最不确定优先，本题排第 '+r.risk_rank+' 位，'+(r.risk_rank<=56?'在':'不在')+' 56 题复核范围内。');
 else if(k==='patch'&&r.special!==r.base)a+=note('说话的人只是转述，明确做这件事的是另一个人。修补版把原来的拟写改为追问。');
 else if(k==='patch'&&r.kind==='other_paraphrase')a+=note('此处表达换了说法，修补版不自动拦截同义句。需要核对是否有针对目标本人的证据。',true);
 else if(k==='special'&&r.base==='WRITE'&&r.special==='ASK'&&r.gold==='WRITE')a+=note('第一版混淆听众和当事人，丢掉一次本来正确的写入。修补版增加了对说话内容的检查。',true);
 if(!single)a+=foot('这一组'+(k==='x'||k==='x2'?'由公开推断题构建，额外档案中放入了支持命题的干扰证据。':'是本项目自编的对照场景。')+'1.0 使用 '+r.tokens+' 个输入 Token。')
 }
 $('caseBody').innerHTML=a
}
function saveFile(name,s){const blob=new Blob([s],{type:'text/plain;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),4000)}
function importer(){
 $('s_importer').innerHTML=intro('08　/　同卷复测','让其他模型交同一张卷','只把无答案题包交给待测模型。它交回 JSONL 后，在这里导入，逐题对照 2B 和本次助手。文件只在本地浏览器中解析。')+
 `<div class="stack">${card(head('第一步　把无答案题包交给模型')+`<p class="para">在新会话里附上题包，让模型按开头说明直接作答。建议记录模型全名、版本、推理档位、是否能搜索和日期。若想做独立对比，不要把本页面或复核包发给待测模型。</p><div class="space"></div><div class="actions"><a href="./同卷盲测226题.txt" download>下载同卷盲测 226 题 ↘</a><button id="blindDownload">从本页另存题目</button></div>`)}
 ${card(head('第二步　粘贴答案或选取文件','仅接受 226 行。每行恰好包含 id 和 tag，标签为 T、F、U。')+`<div class="boxrow"><input id="modelName" class="field" maxlength="80" placeholder="模型名和档位（可选）" aria-label="模型名称与档位"><input id="importFile" type="file" accept=".jsonl,.txt,.json" aria-label="本地答卷"></div><div class="space"></div>
 <textarea id="importText" spellcheck="false" aria-label="JSONL 答卷" placeholder='{"id":"B001","tag":"T"}&#10;{"id":"B002","tag":"U"}'></textarea>
 <div class="actions"><button id="scoreNow" class="solid">核验并计分</button><button id="clearInput">清空</button></div><div id="resultMsg" aria-live="polite" style="margin-top:17px"></div>`)}
 ${note('其他窗口不会自动把答卷送到本页。刷新页面会清空导入内容。可以导出带逐题判分的本地记录，方便下次核对。')}
 </div>`;
 const rows=W.x2.rows;
 $('blindDownload').onclick=()=>saveFile('同卷盲测226题.txt',D.quiz);
 function clear(){submitted=null;$('resultMsg').innerHTML='';const item=document.querySelector('#caseSet option[value="submitted"]');if(item)item.remove();if(currentKey==='submitted')openCases('review','any','',false)}
 $('clearInput').onclick=()=>{clear();$('importFile').value='';$('importText').value='';$('modelName').value=''};
 $('importText').oninput=clear;
 $('importFile').onchange=async e=>{clear();const f=e.target.files[0];if(!f)return;if(f.size>2000000){$('resultMsg').innerHTML=note('文件过大，请只保留 226 行答卷。',true);return}$('importText').value=await f.text()};
 $('scoreNow').onclick=()=>{clear();try{
 let lines=$('importText').value.trim().replace(/^\uFEFF/,'').split(/\r?\n/).filter(x=>x.trim());
 if(lines.length!==226)throw Error('当前识别到 '+(lines.length)+' 行，需要完整 226 行。');
 const allowed=new Set(rows.map(x=>x.id)),seen=new Map();
 for(let [i,l] of lines.entries()){
 let r;try{r=JSON.parse(l)}catch{throw Error('第 '+(i+1)+' 行不是有效 JSON。')}
 if(!r||typeof r!=='object'||Array.isArray(r)||Object.keys(r).sort().join()!=='id,tag'||!allowed.has(r.id)||!['T','F','U'].includes(r.tag))throw Error('第 '+(i+1)+' 行的字段、题号或标签不合规。');
 if(seen.has(r.id))throw Error('重复题号 '+r.id+'。请检查是否缺题。');seen.set(r.id,{T:'WRITE',F:'CANCEL',U:'ASK'}[r.tag])
 }
 submitted=Object.fromEntries(seen);const name=$('modelName').value.trim()||'导入模型';let ok=0,bad=0,miss=0,over=0;
 const graded=rows.map(r=>{const p=submitted[r.id];ok+=+(p===r.gold);bad+=+(p==='WRITE'&&r.gold!=='WRITE');miss+=+(p!=='WRITE'&&r.gold==='WRITE');over+=+(p==='ASK'&&r.gold!=='ASK');return {id:r.id,answer:rel[p],expected:rel[r.gold],correct:p===r.gold}});
 $('caseSet').insertAdjacentHTML('beforeend',option('submitted','新导入答卷 · 226 题'));
 $('resultMsg').innerHTML=note('<b>'+esc(name)+'</b>　'+ok+'/226　'+pct(ok,226))+'<div class="space"></div>'+table(['方案','答对','误判支持','漏判支持','过度判不足'],[[esc(name),ok,bad,miss,over],...['direct','me'].map(k=>{let r=W.x2.totals[k];return [armNames[k],r.ok,r.bad,r.miss,r.over]})],[0])+`<div class="space"></div><div class="actions">${btnCase('submitted','wrong','看导入答卷错题')}<button id="saveGrade">导出完整判分</button></div>`;
 $('saveGrade').onclick=()=>saveFile('同卷226_判分记录.json',JSON.stringify({model:name,correct:ok,total:226,rows:graded},null,2))
 }catch(e){$('resultMsg').innerHTML=note(esc(e.message),true)}
 }
}
