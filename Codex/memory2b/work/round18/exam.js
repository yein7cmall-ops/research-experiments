function exam(){
 const a=E.stats,probe=E.probe;
 let list=[['direct','原版直接生成'],['base','原版＋固定解析'],['lora','仅加 LoRA 适配器'],['head','原版＋专用分类器'],['full','LoRA＋专用分类器'],['bridge','再接 1.0 可用接口'],['codex','历史 Codex']];
 const rows=list.map(([key,label])=>{let t=a[key];return [label,t.ok+'/192',pct(t.ok,192),t.good,t.bad,t.miss,t.over,t.nli===undefined?'—':t.nli+'/48']});
 $('s_exam').innerHTML=intro('02　/　已给出相关消息','192 分到底在考什么？','每题给出一段消息和一项待处理的变更。动作、目标、适用的时间和地点全部一致才得 1 分。错一处就得 0 分。没有把“追问”统一判错。')+
 `<div class="stack"><div class="four">
 ${stat('应该拟写',num('71','192'),'证据和条件已满足，还要找对目标和字段。')}
 ${stat('应该取消',num('61','192'),'条件明确不成立，或反向规则要求取消。')}
 ${stat('应该追问',num('50','192'),'证据不够。此时询问是正确操作。')}
 ${stat('无权操作',num('10','192'),'没有授权时暂停，把决定留给人。')}
 </div>
 ${card(head('同一张卷子，逐层加能力','分子均为整题全对的数量。公开推理是另一个 48 题的旧样本。')+
 table(['方案','操作题','正确率','写对','误写','漏写','多问','公开推理'],rows,[4,6])+
 foot('原版直接生成包含格式与解析失败。写到错误目标或字段计入误写，完全没拟写才计入漏写。要分离微调效果，请从“原版＋固定解析”开始比较。旧卷含 124 个类别与场景组合，有中英变体。部分方案见过旧题，成绩用于回归。')+
 foot('本机复测 163 条正确，逐题与已存的 192 条输出一致。接入 1.0 后只对 24 条双对象及 24 条日程使用新版，其他 144 条沿用原解析。总输入从 7,462 增到 7,522 Token。变化为 E23、F7、F20，净少 2 分。')+
 '<div class="space"></div><div class="actions">'+btnCase('old','lost','看桥接退步')+btnCase('old','any','看北山报为什么误写','F20')+'</div>')}
 ${card(head('同一个 2B，能少问几次吗？','单独从 163 分的版本出发。只复查由语义模型选为追问的 58 题，固定解析和权限判定。',pill('事后探索','warn'))+
 table(['读法','正确','写对','误写','漏写','过度追问','输入 Token'],[['第一次判断',D.reask.runs.old.base],['再读一次，仅补拟写',D.reask.runs.old.write],['每次留出一类选策略',D.reask.held]].map(([label,v])=>[label,v.ok+'/192',v.good,v.bad,v.miss,v.over,fmt(v.tokens)]),[1])+
 foot('第二次仍用同一个 2B，把提示改为明确要求回答支持、反驳或证据不足，读取模型原生标签分数。仅当最优与次优的概率差达到 0.50，且判定会触发拟写，才允许修改建议。多读 3,414 个 Token，补对 5 题，没有额外误写。')+
 foot('先看过原卷错题再设计。用其余七类选择策略、轮流留出一类复测，合计 167/192。再用同一模型读两批公开改编题的单条证据，240 题误写 16 → 20，226 题误写 15 → 19。两批正确数均只增加 1，不建议默认开启。')+
 '<div class="space"></div>'+btnCase('reread','won','查看救回的 5 题'))}
 <div class="two">
 ${card(head('29 道错题里，18 道多问了','按旧版 2B 的错误动作拆分，不重复计数')+
 `<div class="railList">${rail(11,'该写却问','方向、条件和授权已明确，系统仍要求确认。')+rail(7,'该取消却问','有反证时迟迟不给结论。')+rail(6,'该写却取消','这 6 题加上前 11 题，共 17 题漏写。')+rail(4,'不该写却写了','3 题应追问，另 1 题应取消。')+rail(1,'该问却取消','把证据不足误解成相反结论。')}</div><div class="space"></div>`+btnCase('old','over','查看多问的题'))}
 ${card(head('这个改法最多能加几分？','固定旧版解析器、字段和候选动作')+
 `<div class="barlist">${bar('当前实测',a.full.ok,192,'muted')}${bar('只把误写改成追问',a.full.veto_ceiling,192,'blue')}${bar('事后知道正确语义',E.shared,192)}</div>`+
 foot('166 是先知道答案再挑出 3 道可救题的上界。其余 26 道需要解决别的问题。')+foot('192 是枚举“支持、反驳、不确定”后，在这批旧题里能覆盖正确答案的题数。同样的命题和证据强制共用判断，仍可覆盖 192 题。这说明候选里有答案，不能证明模型学得会。')+
 '<div class="space"></div>'+note('另外 48 道澄清题里，2B 答对 '+probe.ok+' 道。12 道必须追问的题只问对了 8 道，同时多问了 2 次。')+'<div class="space"></div>'+btnCase('probe','wrong','回查澄清错误'))}
 </div>
 ${card(head('哪一类任务更有提升空间？','每类 24 题。点击类别可回看原消息与作答。')+
 table(['类别','原版＋解析','仅加 LoRA','两者合用','接入 1.0','历史 Codex','合用误写','合用漏写'],Object.entries(E.groups).map(([k,g])=>[btnCase('old','any',k+'　'+D.examRows.find(x=>x.id===k+'1').category,k+'1'),g.base.ok,g.lora.ok,g.full.ok,g.bridge.ok,g.codex.ok,g.full.bad,g.full.miss]))+
 foot('两者合用指 LoRA 和专用三分类器同时启用。自由口语只有 17/24，更值得优先检查指代、隐含条件和同义表达。'))}
 ${card(head('旧卷总分为何又有 240 分？')+`<p class="para">历史 Codex 的 192 道操作题全对，另 48 道 XNLI 判对 42 道，合计 234/240，换算为 9.75/10。完整 2B 的旧版组合是 163＋29，共 192/240。恰好也是 192 这个数字，分母不同。这 48 道推断题与上面的 48 道澄清题分开。</p><div class="space"></div>`+go('mix','看本次未提前看标签的 226 题'))}
 </div>`
}
function mix(){
 const rows=W.x2.rows;
 $('s_mix').innerHTML=intro('06　/　相同的单条证据','多用一次强模型，能换到多少分？','两份答卷都已在打开参考标签前固定。把本机 2B 最犹豫的题交给本次助手，模拟不同复核预算。复核只给判断建议，没有向外部 API 发送数据。')+
 `<div class="stack"><div class="split">
 ${card(head('选择复核题数','226 道中英文证据推断题',pill('离线回放'))+`<div class="bigword" id="budgetLabel"></div>
 <label for="budget" class="small">向右拖动，增加采用助手答案的题数</label>
 <input id="budget" type="range" min="0" max="226" value="56" class="range"><div class="endpoints"><span>只用 2B</span><span>全部复核</span></div>
 <div class="actions" id="presets" style="margin:14px 0">${[0,28,56,113,226].map(x=>`<button data-num="${x}">${x} 题</button>`).join('')}</div><div class="barlist" id="mixBars"></div>`)}
 ${card(head('复核后的结果')+`<div id="mixOut"></div><p class="footnote">“误写”是把支持映射为拟写后产生的错误建议。这里没有考权限、时间和真正写库。2B 判全部 226 题用了 12,384 个输入 Token，另需支付复核成本。</p>`)}
 </div>
 ${card(head('为什么选择这些题？','每题取 2B 三个概率中最高与次高的差，按从小到大排序。')+
 `<p class="para">预先指定约四分之一的预算，向下取整为 56 题。复核后修对 26 题、改错 3 题，净增 23 题。随机选择同等数量，重复 10,000 次平均为 ${D.review.random_average} 题，中央 95% 落在 ${D.review.random_interval.join(' 至 ')} 题。滑杆上显示一条固定哈希顺序的随机对照。</p><div class="space"></div>`+
 table(['证据 → 命题','题数','2B','复核 56 题后','本次助手','助手多判不足'],Object.entries(W.x2.by_kind).map(([k,v])=>[cat[k],v.me.n,v.direct.ok,v.mixed.ok,v.me.ok,v.me.over]))+
 foot('若事后知道每题谁更可靠，二选一最多答对 '+D.review.oracle_union+'/226。两边共同答错 '+D.review.both_wrong+' 题。这个数由两份答卷决定，不是可部署的分流成绩。')+
 '<div class="space"></div><div class="actions">'+btnCase('review','lost','看复核后改错的 3 题')+btnCase('review','wrong','看助手错题')+go('importer','交一份新答卷')+'</div>')}
 ${note('这批是从公开 XNLI 验证集去重抽样，四种语言方向各约四分之一。历史题、已知本地训练材料与前一批测试已按双语原文和行号排除。无法排除模型预训练时接触过公开材料。')}
 </div>`;
 function score(n,key){let a={ok:0,bad:0,good:0,miss:0};for(const x of rows){let p=x[key]<=n?x.me:x.direct;a.ok+=+(p===x.gold);a.good+=+(p==='WRITE'&&p===x.gold);a.bad+=+(p==='WRITE'&&p!==x.gold);a.miss+=+(p!=='WRITE'&&x.gold==='WRITE')}return a}
 function change(){const n=+$('budget').value;let a=score(n,'risk_rank'),b=score(n,'random_rank');$('budgetLabel').textContent=n+' / 226 题　'+pct(n,226);
 $('mixBars').innerHTML=bar('2B 单独判断',141,226,'muted')+bar('随机抽取同样题数',b.ok,226,'blue')+bar('优先复核最犹豫的题',a.ok,226)+bar('全部用助手判断',200,226,'gold');
 $('mixOut').innerHTML=`<div class="reviewSum">${[['答对',a.ok],['比原来多对',a.ok-141],['写对',a.good],['误写',a.bad],['漏写',a.miss],['正确率',pct(a.ok,226)]].map(([k,v],i)=>`<div class="${i<2?'up':''}"><span>${k}</span><b>${v}</b></div>`).join('')}</div>`;
 for(const b of $('presets').querySelectorAll('button'))b.classList.toggle('solid',+b.dataset.num===n)
 }
 $('presets').onclick=e=>{if(e.target.dataset.num!==undefined){$('budget').value=e.target.dataset.num;change()}};$('budget').oninput=change;change()
}
