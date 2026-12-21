function methodology(){
 const t=D.alg;
 $('s_method').innerHTML=intro('09　/　方法与出处','这次改善了系统的哪一部分？','我把 RSI 理解为递归自我改进。这一轮做的是受限的自动改进实验。程序能用错题更新下一轮搜索方向，决定保留或回退。2B 的参数没有再次训练，尚不能证明改进器本身越来越强。')+
 `<div class="stack">
 ${card(head('怎样才算 SOTA？')+
 `<p class="para">SOTA 指在所声明的任务和约束下，目前有可信记录支持的最好结果。没有统一的 95 分线。先核对题库版本、切分、指标、能接触的材料、计算与阅读预算、评审规则和复核证据。对方的模型和费用不同，同题分数只提供位置参考。</p>
 <div class="sep"></div><p class="para">公开项目 <a target="_blank" rel="noopener" href="https://github.com/Papr-ai/papr-longmemeval">Papr</a> 报告在 LongMemEval‑S 全 500 题、最多 20 段时问答为 480/500，采用 Claude Opus 4.6 作为回答模型，GPT‑4o 作裁判。他们披露曾看过 5 段时的错题才选择 20 段。本页重算的是其公开检索编号。没有重跑对方的付费模型，也没有把这项问答分当成世界纪录线。</p>
 <div class="sep"></div><p class="para">另一个公开问答参照是 <a href="https://github.com/xiaowu0162/LongMemEval/issues/61" target="_blank" rel="noopener">Basira 的提交记录</a>。对其<a href="https://github.com/SAWM-io/basira-longmemeval" target="_blank" rel="noopener">两份逐题判分</a>重新计数，500 个题号完整，预测文本相同。GPT‑4o 两次判为 492/500 和 493/500，差在 gpt4_7fce9456 一题。作者报告使用 Opus 5.5、中位上下文约 62,600 Token。我们只核验了公开记录的一致性和计数，未复现其系统。这里没有可据以确认世界第一的统一排名。</p><div class="space"></div>`+
 note('旧卷饱和后，可以固定成本再增加干扰、加长时间跨度、引入变更和撤回，并保留“证据根本不存在”的反例。对某一张卷子，分数有上限。对全部可能任务，现有数据无法给出一个绝对上限。'))}
 ${card(head('第一轮检索如何自动迭代？','每轮提出 12 个候选，共 8 轮。按开发题找齐数优先排序，平分时按关键证据名次等指标决定。')+
 table(['轮次','改前 / 80','最佳 / 80','保留后','搜索动作','结论'],t.proposals.map(z=>[z.round,z.before[0],z.best[0],z.after[0],z.operation==='random bank'?'随机组合':z.operation.includes('coordinate')?'调整单项权重':z.operation==='residual'?'按漏检纠偏':'探索',z.accepted?'保留':'回退']),[t.chosen-1])+
 foot('用 80 道开发题的漏检与误排调整候选方向，并记录哪些改动曾被接受。每轮只提交一个方案给 40 道选型题，最后选中第 '+t.chosen+' 轮。用相同的 96 次候选预算，固定随机搜索在 350 题得 308，迭代搜索得 310。成对差的 95% 区间为 −0.86 至 +2.00 个百分点，证据不足以证明迭代器更强。')+
 foot('基础 BM25 得 300，迭代版得 310，其中修好 12 题、退步 2 题。按 10,000 次逐题配对重抽样，净增 2.86 个百分点，95% 区间约 +0.86 至 +4.86。对重复历史或同源题可能过于乐观。'))}
 ${card(head('后续两轮怎样改？')+
 `<div class="railList">${rail('2','补语义检索','每条用户发言用 BGE 编码。每段会话取最高语义相似度，再与文字分分开归一化。用原开发集选出 80% 语义、20% 文字。单独使用语义模型为 318/350，混合后为 325/350。')+
 rail('3','提升长历史抗干扰性','用全新的干扰池给开发题扩充到 500 段，候选中给单句匹配再分配 30% 权重。候选只看开发题，选型后才打开另一批干扰池。1,000 段看前 5 段时只比纯文字版多 2 题。')+
 rail('边界','迭代证据仍有限','第二、三轮由人确定可试的技术和评价标准，程序在范围内搜索。后两轮沿用已看过汇总结果的问题，不能声称独立重复验证，也不能声称模型拥有无限自我提升能力。')}</div>`)}
 ${card(head('写入规则如何筛选？','先在 1,368 条历史请求上生成规则，用另外 120 条历史请求拦住会损失正确写入的候选。')+
 table(['轮次','保留条件','开发数据少误写','涉及场景'],[['1','单独读取把握不高，另一对象与命题更接近',11,7],['2','初判差距不足 0.5，复核判为不确定',5,4],['3','初判差距不足 0.5，有代人传话迹象',2,2],['4','剩余规则不满足条件，停止',0,0]])+
 foot('共考察 444 个单项或双项条件。筛选要求至少两个场景、不得损失正确写入。新样本一旦破坏这些约束，保留实验记录并停用通用方案。复核阈值 0.70 按前一批 240 题选取。把握程度来自三分类概率的前两名差，未做真实正确率校准。')+
 foot('原卷的 192 题和转述专项的首批 192 题题号不同。公开改编 B 和单条推断复核是同样 226 条原文的两种输入方式，不能相加。'))}
 ${card(head('材料、复核与限制')+
 `<div class="stack"><div class="panel"><h3>LongMemEval‑S</h3><p>原数据 500 题。会话级检索按官方脚本去掉 30 道无依据题，问答环节把它们加回来单列。按 SHA‑256 对带固定前缀的问题编号排序，80 道提案、40 道选型、350 道评测。排序器不读取参考答案、问题类别、数据编号或人工证据标记。不同切分中有部分重复历史。<a href="https://github.com/xiaowu0162/LongMemEval" target="_blank" rel="noopener">官方仓库</a> · <a href="https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/tree/main" target="_blank" rel="noopener">原始数据</a> · <a href="https://github.com/xiaowu0162/LongMemEval/blob/main/src/retrieval/eval_utils.py" target="_blank" rel="noopener">检索计分</a> · <a href="https://github.com/Papr-ai/papr-longmemeval/blob/main/retrieval/top5_sessions.jsonl" target="_blank" rel="noopener">外部对照编号</a></p></div>
 <div class="panel"><h3>公开推断及自编题</h3><p><a href="https://huggingface.co/datasets/facebook/xnli" target="_blank" rel="noopener">XNLI</a>，Conneau 等，2018。本文对验证集做了筛选、双语配对、改号与干扰项构建。材料按 <a href="https://github.com/facebookresearch/XNLI/blob/main/LICENSE" target="_blank" rel="noopener">CC BY‑NC 4.0</a> 供非商业研究使用。B161 的原文有一个退格符，保留题目并只移去该字符。其余的拟写和转述题为项目自编，不代表独立外部认证。</p></div>
 <div class="panel"><h3>读者与改进器</h3><p>操作判断使用本地 MiniCPM5‑2B 与已有 LoRA 和三分类器。自由生成关闭适配器。语义检索使用 <a href="https://huggingface.co/BAAI/bge-small-en-v1.5" target="_blank" rel="noopener">BGE small EN v1.5</a> 的归一化 CLS。受控的搜索器对照可参考 <a href="https://arxiv.org/abs/2612.06167" target="_blank" rel="noopener">Waiting for Gödel</a>。这份实验没有测试 ChatGPT 应用的长期记忆开关或某个商业模型的真实记忆容量。</p></div>
 <div class="panel"><h3>复核包包含什么</h3><p>内含原卷逐题结果、推断答卷、冻结计划、所有候选的选择日志、可重算的检索特征、写入读数与 SQLite 测试、问答评分和检索程序。运行完整生成需本地模型与公开数据。报告中所有操作是本地模拟，没有向外部应用写入。</p></div>
 <div class="actions"><a href="./拾忆RSI程序与复核.zip">打开程序与复核包 ↘</a><a href="./同卷盲测226题.txt">下载 226 题 ↘</a></div></div>`)}
 </div>`
}
function start(){
 $('nav').innerHTML=Object.entries(names).map(([k,v],i)=>`<button id="nav_${k}" data-go="${k}"><span>${String(i+1).padStart(2,'0')}</span>${v}</button>`).join('');
 $('pages').innerHTML=Object.keys(names).map(k=>`<section id="s_${k}" hidden></section>`).join('');
 home();exam();searchPanel();answers();writePanel();mix();cases();importer();methodology();
 document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.go)show(b.dataset.go);if(b.dataset.set)openCases(b.dataset.set,b.dataset.filter,b.dataset.id)});
 window.addEventListener('hashchange',()=>show(location.hash.slice(1)));show(Object.hasOwn(names,location.hash.slice(1))?location.hash.slice(1):'home',false)
}start();
