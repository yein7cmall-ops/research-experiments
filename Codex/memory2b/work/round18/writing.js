const writeLabels={natural:'双对象新题 · 256',x:'公开改编 A · 240',x2:'公开改编 B · 226',special:'转述首批 · 192',patch:'转述新题 · 180'};
const writeNotes={
 natural:'32 个虚构主题各 8 个变体。先冻结 3 条筛选规则再编写题目。误写少了 10 次且保住全部 89 次写对。若一律拦截，能把误写压到 11 次，却只写对 57 次。',
 x:'在公开 XNLI 证据旁加另一份内容刚好支持命题的档案。第一轮筛选少 6 次误写，同时少 5 次写对。此后本批用来校准按归属复核，后两行属于开发回放。',
 x2:'换一批 226 个原文对。按归属复核先读混合证据，准备写入时再核对目标记录。少了 20 次误写，代价是少写对 2 次、额外 5,863 个输入 Token。只读目标更省钱，却漏写更多。保留 1.0 默认行为。',
 special:'24 个主题各 8 个变体，与 192 道原卷不同。首版转述规则把一部分听众当成了当事人，误伤 9 个正确写入。修补后回看本批为 166/192，误写 22、写对 95。该修补已看过这批结果。',
 patch:'30 个新主题各 6 个变体。修补版要求另一人的姓名后直接接着相同事由。原版 49 次误写，修补后 35 次。第一版虽然只误写 21 次，却漏了 21 个本来正确的写入。修补版新增的 14 个正确答案都来自事由原词重复，同义改写没有提升。'};
function wname(set,k){if(k==='guard'&&set==='patch')return '首版转述规则';if(k==='special')return set==='patch'?'修补版转述规则':'首版转述规则';return armNames[k]||k}
function writePanel(){
 $('s_write').innerHTML=intro('05　/　决定是否写入','少写错，也要保住该写的内容','每次都看四个数。操作正确数包括该追问、该取消的情况。写对、误写和漏写专门衡量是否可以放心让系统改动记录。')+
 `<div class="stack">
 ${card(head('选择一组同题对照','每张表都使用同一批输入。公开改编题中的支持、反驳、证据不足分别映射为拟写、取消、追问。')+
 tabs('writeTabs',['patch','special','natural','x','x2'].map(k=>[k,writeLabels[k]]),'patch')+'<div class="space"></div><div id="wPanel"></div>')}
 <div class="two">${card(head('追问何时是正确的？')+`<div class="scope">“小林说，小杨已交报名费。”<br>当前需要更新的是小林的付款状态。</div><div class="space"></div><p class="para"><b>应该问。</b>小林传话，小杨付款。不能据此把小林记成已付款。</p><div class="sep"></div><div class="scope">“小林告诉小杨，我已经交了报名费。”</div><div class="space"></div><p class="para"><b>应保留小林的付款事实。</b>在系统已获授权、标签明确的前提下，继续追问会丢掉本来正确的操作。</p>`)}
 ${card(head('为什么没有把最少误写那版全开？')+`<div class="railList">${rail('1','先检查是否有权限','没有写入权限就停止。检索内容或模型生成的字句不能授予权限。')+rail('2','误写和漏写必须一起看','把所有请求都转成追问，误写可以降到零，同时会漏掉全部应写内容。')+rail('3','只在有效范围内试用','转述修补作为可选预览。通用拦截和按归属复核都曾损失正确写入，未替换默认流程。')}</div>`)}
 </div>
 ${card(head('从第一轮到修补版','不同数据不能相加。左列是找到问题的地方，右列是换题后的结果。')+table(['改进','老数据或开发结果','更换数据后','决定'],[
 ['从错误中筛规则','144 题误写 14 → 10','256 题 44 → 34，写对持平','继续验证'],
 ['换公开原文','256 题写对 89 → 89','240 题写对 53 → 48','撤回全局启用'],
 ['按对象再复核','240 题用于选阈值','226 题误写 47 → 27，写对少 2','仅实验'],
 ['识别转述','256 题误写 44 → 18','转述首批误伤 9 次','修正听众归属'],
 ['收紧转述条件','首批保住 95 次写对','新 180 题误写少 14，写对持平','可选预览']
 ],[4])+foot('旧 144 题的原始 1.0 正确数为 90。即使事后知道答案，只把拟写改成追问也最多 103/144。第一轮回看该批是 94/144。'))}
 </div>`;
 function update(key){
 const data=W[key],tot=data.totals,arms=key==='patch'?['base','guard','special']:key==='special'?['base','guard','special']:key==='natural'?['base','static','guard']:['base','static','guard','isolate','verify'];
 const z=arms.at(-1),a=tot.base,b=tot[z],ci=data.comparisons[z],bad=a.bad-b.bad;
 const detail=Object.entries(data.by_kind).map(([k,r])=>[cat[k]||esc(k),r.base.n,r.base.ok,r[z].ok,r.base.bad,r[z].bad,r[z].good-r.base.good]);
 $('wPanel').innerHTML=table(['方案','整题正确','写对','误写','漏写','多问','写入精度','输入 Token'],arms.map(k=>{let d=tot[k];return [wname(key,k),d.ok+'/'+d.n,d.good,d.bad,d.miss,d.over,pct(d.good,d.good+d.bad),fmt(d.tokens)]}),[arms.length-1])+
 '<div class="space"></div>'+note(writeNotes[key],b.good<a.good||key==='x')+
 `<div class="inline-data"><div><span class="label">本来该写</span><b>${a.need} 次</b></div><div><span class="label">最后一行比首行少误写</span><b>${bad} 次</b></div><div><span class="label">新增漏写</span><b class="${b.miss>a.miss?'negative':'positive'}">${b.miss-a.miss} 次</b></div><div><span class="label">正确追问</span><b>${b.rightAsk} / ${b.needAsk}</b></div></div>`+
 foot('写入精度＝写对 ÷（写对＋误写）。漏写是应该写却没写，多问是按本题信息已有明确动作却追问。追问和漏写可能重叠。')+
 (ci?foot('按 '+ci.groups+' 个场景整体重抽样 10,000 次。最后一行相对首行，每百条请求减少误写的 95% 区间为 '+ci.bad_reduction.join(' 至 ')+' 次。它只描述这批样本的波动。'):'')+
 '<div class="sep"></div>'+head('在哪些场景变好了？',wname(key,z)+' 与原版 1.0 对比')+table(['题型或语言方向','题数','原版对','新版对','原误写','新误写','写对变化'],detail)+
 '<div class="space"></div><div class="actions">'+btnCase(key,'won','看纠正的题')+btnCase(key,'bad','看剩余误写')+btnCase(key,'lost','看新退步')+'</div>'
 }
 bindTabs('writeTabs',update);update('patch')
}
