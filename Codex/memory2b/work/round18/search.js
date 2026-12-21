function searchPanel(){
 const first=R.sets.test,top=R.dense.test,ps=R.public.same_test;
 const ds=['original','100','250','500'];
 $('s_read').innerHTML=intro('03　/　找回证据','只准看几段，才能把事实找齐？','LongMemEval‑S 每题平均 47.6 段历史。若一题需要三段，找到两段仍算未找全。这里的分数只回答证据是否进入候选，模型还需要读懂并答对。')+
 `<div class="stack">
 ${card(head('固定 350 题，改变阅读上限','K 表示最多返回几段完整会话。',tabs('depthTabs',R.k.map(k=>[k,'前 '+k+' 段']),5))+`<div id="depthSummary"></div><div class="space"></div><div id="depthBreak"></div>`+foot('同样的前 5 段，纯文字检索比基础 BM25 多找齐 10 题，语义与文字结合后再多 15 题。第二轮在看过第一轮汇总后设计，属探索性同卷回测。')+'<div class="space"></div>'+btnCase('search','wrong','检查混合检索漏掉的题'))}
 <div class="two">
 ${card(head('多读会有多大代价？','下列为候选原文的平均字符数，还没送入 2B。')+table(['取回段数','找齐','平均字符数'],R.k.map((k,i)=>[k,top.arms.selected.ok[i]+'/350',fmt(top.arms.selected.chars[i])]),[2])+foot('前 5 段扩到前 20 段，平均原文量约变成 '+(top.arms.selected.chars[4]/top.arms.selected.chars[2]).toFixed(2)+' 倍，多找齐 23 题。实际 2B 问答还会摘取片段。'))}
 ${card(head('公开对照到哪一步？')+`<div class="barlist">${bar('本地混合 · 前 5 段',325,350)}${bar('Papr · 前 5 段',341,350,'blue')}${bar('本地混合 · 前 20 段',348,350)}${bar('Papr · 前 20 段',348,350,'blue')}</div>`+foot('前 5 段时双方都命中 324 题，Papr 单独命中 17 题，我们单独命中 1 题。前 20 段同分，仍各有 1 题独自命中。对方使用不同的嵌入和重排模型。')+foot('<a href="https://github.com/Papr-ai/papr-longmemeval" target="_blank" rel="noopener">Papr 公开记录</a>按相同题号复算。全量 470 题，前 5 段我们 440、对方 460，前 20 段均为 467。全量包含 120 道开发题。'))}
 </div>
 ${card(head('把上下文加长，分数会掉到哪里？','同一批 350 个问题，只增加干扰会话。图中为找齐的题数。',tabs('stressTabs',[[5,'看 5 段'],[20,'看 20 段']],5))+`<div class="split"><div id="stressPlot"></div><div id="stressTable"></div></div>`+
 foot('从公开资料中取没有被标作支持证据的会话混入原历史。额外文本偶尔也可能提供线索。属于合成压力测试，不等于官方长版，也没有把重复题当成更多独立样本。'))}
 ${card(head('第三轮有用吗？','另换干扰池。先在 80 道开发题搜索，再用 40 道选型题决定要不要加一次逐句相关度排序。')+
 table(['候选数量与预算','BM25','文字版','混合版','第三轮'],[500,1000].flatMap(n=>[5,20].map(k=>[fmt(n)+' 段 · 看 '+k+' 段',...['bm25','lexical','hybrid','adaptive'].map(a=>R.extra[n][a]['k'+k]+'/350')])),[0,2])+
 foot('1,000 段看前 5 段，第三轮比混合版多命中 13 题、又失去 5 题，净增 8 题。相同长度看前 20 段反而少 1 题。上一张图和这里的干扰材料不同，只做同行对照。'))}
 ${card(head('改进来自哪里？')+
 table(['方案','找全前 5 段','至少中 1 段','排序分 nDCG@5'],[
 ['最近五段',first.arms.recent],['BM25 词面基线',first.arms.base],['固定组合，不调参',first.arms.fixed],['普通随机搜索 · 96 个候选',first.arms.static],['错题驱动搜索 · 96 个候选',first.arms.selected],['仅用 BGE 语义',top.arms.dense],['固定倒数排名融合',top.arms.fixed],['混合检索回测',top.arms.selected]].map(([name,t])=>[name,t.ok[2]+'/350',t.any[2]+'/350',t.ndcg5.toFixed(3)]),[4,7])+
 foot('nDCG 衡量相关记录能否排在前面，越接近 1 越好。“至少中一段”在多证据题上容易显得过于乐观。检索评测按官方思路取满 K 段，实际文字检索接口会跳过完全不相关的零匹配记录。')+
 foot('去掉 69 道支持原文曾出现在开发历史里的题，余下 281 题的前 5 段找全数依次为 BM25 250、文字版 257、混合版 268。BGE 为英文小型编码器，约 133 MB。仅对公开数据做离线检索，本轮未验证中文长对话。')+'<div class="space"></div>'+go('method','查看每轮选型记录'))}
 </div>`;
 function render(k){k=+k;const j=R.k.indexOf(k),t=top.arms.selected,limit=top.ceiling[j],m=350-limit,hit=t.ok[j];
 let papr=k===5||k===20;
 $('depthSummary').innerHTML=`<div class="split"><div class="barlist">${bar('基础 BM25',first.arms.base.ok[j],350,'muted')}${bar('第一轮文字检索',first.arms.selected.ok[j],350,'blue')}${bar('第二轮混合检索',hit,350)}${bar('只考虑 K 的理论上限',limit,350,'gold')}</div><div class="scope"><div class="label">只看 ${k} 段时，最多能找齐</div>${num(limit,350)}<p class="small">${m?m+' 题需要更多证据段，完美排序也拿不到这几分。':'每题所需证据数都在预算以内。'}另有 ${limit-hit} 题所需段数够用，但混合检索没排到前面。</p></div></div>`;
 $('depthBreak').innerHTML=table(['问题类型','题数','BM25','文字版','混合版','最高可达',...(papr?['Papr']:[])],Object.keys(kinds).map(key=>{let t=R.dense.kinds[key],u=R.kinds[key];return [kinds[key],t.n,u.arms.base.ok[j],u.arms.selected.ok[j],t.arms.selected.ok[j],t.ceiling[j],...(papr?[R.public.kinds[key]['k'+k]]:[])]}),[4,5])+
 foot(papr?'Papr 只公布前 5 段和前 20 段的候选集合。对照只用这两档，可用资源并未统一。':'当前档位未列出 Papr，避免从有限的公开数据推算其他预算。')
 }
 function stress(k){let arms=[['bm25','BM25','#a1adaa'],['lexical','文字版','#5176af'],['hybrid','混合版','#007464']];let item=(d,a)=>R.stress[d][a]['k'+k];$('stressPlot').innerHTML=plot(['原始','100','250','500'],arms.map(([a,l,c])=>[l,ds.map(d=>item(d,a)),c]),+k===5?220:280,360);
 $('stressTable').innerHTML=table(['候选段数',...arms.map(x=>x[1])],ds.map(d=>[d==='original'?'平均 47.6':d,...arms.map(([a])=>item(d,a))]))}
 bindTabs('depthTabs',render);bindTabs('stressTabs',stress);render(5);stress(5)
}
const qaLabels={empty:'不给历史',base:'BM25＋原摘录',selected:'文字版＋原摘录',hybrid:'混合版＋原摘录',focused:'混合版＋逐条摘录',oracle:'直接给标注证据'};
function answers(){
 const a=Q.all,ss=D.semantic.summary;
 const caught=R.rows.filter(x=>x.hybrid.worst<=5);
 $('s_answer').innerHTML=intro('04　/　读懂证据','找齐了，为什么还是答不对？','同一原版 2B 做最终生成，关闭 LoRA，固定提示，最多生成 40 个 Token。下表把选会话、从中摘句和最终回答拆开。')+
 `<div class="stack">
 <div class="three">
 ${stat('混合检索找齐全部来源',num(caught.length,350),'仅检查对话编号，不保证摘录里保留了关键句。')}
 ${stat('逐条摘录后，严格匹配',num(a.focused.exact,350),'比最初多 7 题。350 题中有 '+a.focused.capped+' 题生成达到长度上限。')}
 ${stat('没有答案时说不知道',num(Q.absent.focused.unknown,30),'还有 8 题未按要求输出 UNKNOWN；原文字版为 25/30。')}
 </div>
 ${card(head('相同读者，替换不同的证据','点击切换全体题和事先定义的短答案子集。',tabs('qSplit',[['all','全体 350 题'],['short','短答案 274 题']],'all'))+'<div id="qTab"></div>'+
 foot('严格匹配会统一大小写、数字写法和部分标点，仍会拒绝许多正确改写。词项 F1 是答案用词的重合度。无依据 30 题另算，列中为按要求输出 UNKNOWN 的次数。')+
 foot('标注证据是用于诊断的额外信息。优先给人工标出的相关发言，缺标时回到对应会话，再按相同字符预算摘录。它可能漏掉有帮助的周边信息，所以不能当作能力上限。'))}
 ${card(head('同一 350 题的严格命中数','偏好回答常有多种正确表达，字面分数尤其不适合评价这一类。')+
 table(['题型','题数','BM25','混合版','逐条摘录','标注证据'],Object.keys(kinds).map(k=>{let v=Q.by_kind[k];return[kinds[k],v.base.n,v.base.exact,v.hybrid.exact,v.focused.exact,v.oracle.exact]}),[4,5])+
 foot('跨会话题的检索找齐了 81/90，逐条摘录后的字面命中只有 6/90。需要检查是否保留所有关键句，以及小模型能否合并、换算、去重和计数。')+'<div class="space"></div>'+btnCase('qa','lost','看逐条摘录后丢分的题'))}
 <div class="two">
 ${card(head('换成按意思复核，差多少？','随机抽 100 题，每题打乱方案顺序')+
 table(['复核方式','BM25','混合＋逐条'],[['严格文字',ss.before,ss.after],['助手按意思判',ss.base,ss.focused]],[1])+
 foot('先记录判断，再揭开顺序。新版多对 '+ss.win+' 题、少对 '+ss.loss+' 题。成对重抽样的 95% 区间为 '+ss.ci[0]+' 到 +'+ss.ci[1]+' 个百分点，包含零。不能从这批结果确认稳定增益。复核者就是本次助手，没有使用官方裁判。'))}
 ${card(head('付出了多少代价？')+`<div class="barlist">${bar('基础版平均输入',Math.round(a.base.prompt/350),1200,'muted','Token')}${bar('逐条摘录平均输入',Math.round(a.focused.prompt/350),1200,'','Token')}</div>`+
 foot('图中横轴以 1,200 Token 为显示尺度。生成端的总输入从 '+fmt(a.base.prompt)+' 变成 '+fmt(a.focused.prompt)+'，减少 '+pct(a.base.prompt-a.focused.prompt,a.base.prompt)+'。另有语义向量建库成本，不属于这项节省。')+foot('90,010 个去重后的问题和用户发言，编码器累计读入约 437 万 Token。GPU 上初次批量编码约 '+R.cost.seconds+' 秒，未计下载、读取模型和构建词面特征。'))}
 </div>
 ${note('成绩最受限的环节已经从找相关会话，延伸到从会话中保留足够证据、让 2B 读懂并做计算。下一步可在新题上固定来源，只比较摘录、日期计算和跨段去重。',true)}
 </div>`;
 function update(k){$('qTab').innerHTML=table(['输入方案','字面命中','占比','词项 F1','平均输入 Token','无依据拒答'],Object.keys(qaLabels).map(arm=>{let d=Q[k][arm];return [qaLabels[arm],d.exact+'/'+d.n,pct(d.exact,d.n),d.f1.toFixed(3),fmt(Math.round(d.prompt/d.n)),Q.absent[arm].unknown+'/30']}),[4])+foot(k==='short'?'短答案按参考文本规范化后含 1 至 8 个词项、且不属于个人偏好的题目筛选。':'两轮的第一版摘录都用 4,150 个字符以内的窗口。逐条摘录改为约 3,400 字符并保留日期。无历史只作为低端对照。')}
 bindTabs('qSplit',update);update('all')
}
