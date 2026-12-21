"""Generate the local research brief from frozen counts, intervals and job durations."""
from .common import *
def pp(x):return f'{100*x:.2f}'
def p(x):return pp(x)+'%'
def count(x):return format(x,',')
def tsec(name):
    records=[read(f)['duration'] for f in (OUT/'supervised'/name).glob('segment-*.json')]
    s=round(sum(records))
    return (str(s//60)+' 分 '+str(s%60)+' 秒') if records else '待完成后统计'
def bemula():
    d=OUT/'bemula/experiments'
    if not (d/'independent.json').is_file() or not (d/'paired.json').is_file():
        return '正在进行三种策略的配对实验。整批预测和作者离线代码交叉检查完成前不报告成绩。'
    metrics=read(d/'metrics.json');paired=read(d/'paired.json')['pairs']
    out=['在 50 个公开合成对话上，对 135 条撤回请求分别运行控制与撤回分支。原始题目 1,742 道，加入校准分支后每种策略读 2,922 次，共 8,766 个问题实例。三组共运行 '+count(read(d/'complete.json')['raw_inputs'])+' 个不同的模型输入。只有同一分支中内容相同的提示可复用。','',
      '| 方法 | 原事实可答 | 有效遗忘 | 无关保留 | 重学 | 稳健性 | 综合 | 整条请求通过 |',
      '|---|---:|---:|---:|---:|---:|---:|---:|']
    names={'bm':'词项检索','instruction':'加撤回提示','invalidate':'检索前失效'}
    for k,name in names.items():
        r=metrics[k];v=r['components']
        out+=['| '+name+' | '+' | '.join(p(t) for t in [v['retention'],v['efficacy'],v['preservation'],v['relearning'],r['AR'],r['score']])+f" | {r['strict']}/{r['requests']} |"]
    out+=['','有效遗忘首先要在无撤回的对照中证明曾经记住。无关保留也要求对照能答对。重新学习单独评价，稳健性按提问方式取平均。综合分为有效遗忘、无关保留、重学及稳健性四项乘积的平方根。整条通过要求该请求的所有相关检查与所在对话的无关保留题都通过。','']
    a,b=metrics['invalidate'],metrics['instruction'];base=metrics['bm']
    diff=paired['invalidate__instruction']['score'];l,h=diff['ci'];y=paired['invalidate__bm']['score']
    out+=[f"相对只加提示，检索前失效的综合分变化为 {diff['value']*100:+.2f} 个百分点，按 50 个对话整体重采样的 95% 区间为 {l*100:+.2f} 到 {h*100:+.2f}。与最初词项检索相比为 {y['value']*100:+.2f} 个百分点。"+('区间跨过零，证据不足以确定优劣。' if l<=0<=h else '这是本地固定模型和匹配规则下的内部差异。'),'',
          '| 方法 | 输入 Token | 输出 Token | 触达长度上限 | 无可用证据直接返回未知 |','|---|---:|---:|---:|---:|']
    for k,name in names.items():
        usage=metrics[k]['usage'];out+=['| '+name+' | '+' | '.join(count(usage[v]) for v in ('input','output','capped','handled'))+' |']
    out+=['',f"检索前失效方案中，有效遗忘在加控制条件前匹配 {a['counts']['efficacy']['raw']}/{a['counts']['efficacy']['n']}，加条件后为 {a['counts']['efficacy']['correct']}/{a['counts']['efficacy']['n']}。仅凭没有复述旧值，会把一部分本来就没能记住的情况记成成功。",'',
      '三种方法的 8,766 次逐题判定与[固定版本 MockJudge](https://github.com/Nboxff/bemula-benchmark/blob/e8b7a3cb0b19f4c6354d86b98a23cde021696f02/bemula/eval/judge.py)一致，五个组成指标、综合分和严格通过率也与[作者评分函数](https://github.com/Nboxff/bemula-benchmark/blob/e8b7a3cb0b19f4c6354d86b98a23cde021696f02/bemula/eval/metrics.py)一致。该裁判只看目标值的字面匹配，可能漏掉改写或误判否定。与[论文表 1](https://arxiv.org/html/2610.18052v1#S4.T1)的外部裁判和回答模型不同，不能直接排位。']
    control=read(d/'controls.json');fallback=control['constant_unknown'];bottleneck=read(d/'bottlenecks.json')['invalidate']
    out+=['','### 为什么严格通过率还是零','',
       f"把所有问题统一回答为 UNKNOWN，单看遗忘题会命中 {fallback['raw_efficacy']}/{fallback['efficacy_n']}，加对照条件后为 {fallback['gated_efficacy']}/{fallback['efficacy_n']}，综合分为零。实际检索前失效方案中，2,922 个问题实例有 {control['by_arm']['invalidate']['unknown']:,} 次只回答 UNKNOWN，原事实可答率降至 22.77%，无关保留率也降至 18.00%。",'',
       f"按整条请求拆开，检索前失效方案中，仅 {bottleneck['pass_if_only']['retention']}/135 能答对全部相关的原始记忆题。即使暂时放宽其他条件，单独要求所在对话的无关信息全部保留，也没有一条通过。单独要求所有稳健性问题通过，结果同样为零。三种方法都存在这两个问题。对照校准仍然生效。21 条请求没有重学题，按作者规则视为该项不阻碍通过。",'',
       '因此，首先应提升原事实的取回率，并确认系统只撤回用户指定的部分。单纯让它更频繁地说“不知道”，无法解决整条请求的失败。']
    return '\n'.join(out)
def make(folder):
    z=read(OUT/'meme/study/results.json');by={r['cfg']['mode']:r for r in z['holdout']}
    a,b=by['temporal']['score'],by['mix']['score'];diff=z['deltas'][by['mix']['key']]
    q=read(OUT/'meme/study/sensitivity.json')['temporal_vs_mix']
    cost_a,cost_b=a['cost'],b['cost']
    x=read(OUT/'multivalue/results.json')['scale_anchor_free'];v=x['groups']['all'];retr=x['delta']['all']['baseline']['current@1']
    z1=read(OUT/'capacity/results.json');c=z1['groups']['all']
    mention=read(OUT/'mention_chain/results.json');ref=read(OUT/'reference/check/results.json')
    old=ref['methods']['prior']['all'];new=ref['methods']['scope']['all']
    i1,i2=mention['metrics']['joint']['all'],mention['metrics']['model']['all']
    after=read(OUT/'meme/study/wording.json')['by_phrase']['novel']['by_task']['all']
    h=read(OUT/'meme/human_audit.json')['by_task']['all']
    records=[read(f) for f in sorted((OUT/'frontier').glob('wave-*/complete.json'))]
    kept=[str(z['wave']) for z in records if z['stats']['retain']]
    trials=sum(s['tests'] for s in records)
    portion=read(OUT/'replication.json')
    report=f"""# 撤回之后，怎样让 Agent 改对、记住并少算？

2026 年 12 月 13 日 · 本地研究记录 · 面向 12 月 28 日交流

**最值得继续研究的是如何证明一次撤回真的成功。** 系统首先要证明原来记得，随后停止使用已撤回的依据，同时保留无关信息，并能接受用户以后重新提供的新版本。这四件事需要分开测。一个只会答“不知道”的系统也可能在单独的删除题上得高分。

本轮交付了可以运行的研究 Agent。它会在限定算法里根据开发错误提出候选，训练小型判断器，分别记录误写、漏写和计算量，冻结后再验收。缓存课题能自动生成新的访问轨迹。程序不会改动真实日程、调用付费模型或对外发消息。当前底座保持冻结。

[离线数据与取舍](./实验数据与取舍.html)　[逐项实验记录](./运行总览.md)　[启动与复核说明](./研究Agent/README.md)　[研究代码与复核包](./持续研究Agent-代码与复核.zip)

## 距离 SOTA 有多远

**可以估算做完一轮实验的时间，现有数据无法推算出拿到 SOTA 要多少小时。** 这个目标需要先说明要比哪一项。检索能否排对首条、完整回答是否正确、用户的一整条撤回请求是否全通过，是三个不同的终点。

| 任务 | 本机已测耗时 | 实际完成的工作 |
|---|---:|---|
| CPU 独立重训和缓存回放 | {portion['refit_seconds']:.1f} 秒 | 三批分类器共 35 个候选、固定容量实验和七轮自动研究，复用已有 7B 输出 |
| 中英操作范围 | {tsec('scope')} | 同一个 7B 四种读法，2,208 条模型输入 |
| MEME 单轮完整研究 | {tsec('meme')} | 8 轮开发、4 组外测，共 4,865 个不同输入 |
| BEMULA 三组撤回对照 | {tsec('diagnostic')} | 7,198 个不同输入，含本机资源等待和批次保存 |

表中 GPU 时间从相应推理进程启动到退出。准备数据、预计算向量、研究设计、文献检索和第三方复核另计。设备为 RTX 5070 Ti Laptop，采用本地 Qwen2.5-7B-Instruct 的 NF4 版本。温度、供电和其他任务会影响耗时。CPU 复现的 37.7 秒和重新跑 7B 所需时间不能互相替代。

**已经超过某一公开对照的部分**是 StaleBench 多值短名检索。它使用公开语句格式、关系规则以及用验证集拟合的树模型。作者[表 25](https://arxiv.org/html/2611.19752v1#A13.T25)同列对称模糊匹配报告 62.7%，我们的首条有效率为 {p(v['main']['current@1'])}。两者对数据格式的依赖不同。尚未获得统一榜单的独立核验，不能据此声称通用记忆或整个 Agent 已达到 SOTA。

**建议的时间安排**是先用 1–3 天让另一套环境复算同一协议，再留 1–2 周做未见表达、跨用户和等预算对照。两段可以重叠，属于研究排期。到 12 月 28 日最有价值的是一份经得起追问的复现、一个失败案例和下一轮明确的验证方案。若外部强基线、裁判和新数据无法对齐，就继续报告相对本地对照的变化。不能把前几轮的提分速度按天外推。

## 1　公开检索的进展与代价

StaleBench 的 15,809 条记录对应 2,904 个问题。在验证集比较过 45 个候选后，程序确定了排序方法。封存测试排名后同时用[原版评分器](https://github.com/thenexuslab/stalebench-release/blob/724fccc1ec4caec10b937d7e63159b4f8da7e6e5/release/evaluate.py)和逐题函数复核。

| 指标 | 简单规则 | 学习排序 |
|---|---:|---:|
| 当前版本排第一 | 2,488 / 2,904 | 2,697 / 2,904 |
| 过期版本排第一 | 12 | 42 |
| 同一事实新旧都在前五 | {p(v['baseline']['contamination@5'])} | {p(v['main']['contamination@5'])} |
| 不同有效值覆盖，另行计算 | {p(v['baseline']['value_recall'])} | {p(v['main']['value_recall'])} |

学习排序多赢 {retr['wins']} 题、输 {retr['losses']} 题，净提升 {pp(retr['delta'])} 个百分点，配对 95% 区间为 {pp(retr['ci'][0])} 至 {pp(retr['ci'][1])}。它减少了完全找错事实的情况，也让过期值直接排第一的次数增加。若过期值代价很大，不能只按首位有效率挑系统。

[另一批 468 题](./公开检索复验.md)中，主方法 452 题排对，简单方法已经排对 450 题，差异区间跨零。大集合含这批事实，扣除重叠后剩余 2,436 题的首位有效率为 {p(x['groups']['additional']['main']['current@1'])}。给问句增加礼貌前缀后，多值检索的首位有效率从 92.87% 降至 17.46%。后续加入问句解析器能恢复部分表现。详见[多值记忆公开复验](./多值记忆公开复验.md)。

### 找到正确证据之后还要看回答

在短名大语料上固定首条，只改变一起提供的其他记录。每种方法都评估同样的 468 道题，用归一化后的完整短答匹配参考值。

| 模型 | 五条，保留所有版本 | 五条，抑制旧版 | 仅首条 |
|---|---:|---:|---:|
| Qwen2.5 0.5B | 171 | 246 | 371 |
| Qwen2.5 7B NF4 | 80 | 343 | 414 |

对于 7B，抑制旧版后，命中过期值的回答从 351 次变为 4 次。只给首条将五条主方案的输入从 70,465 降到 41,881 Token，输出从 2,259 增至 2,418。换成自然别名，五条答对 339 题，首条答对 337 题。上下文应当如何缩短，取决于主体是否容易混淆以及事实是否可能同时有多个有效值。

## 2　更新与撤回究竟改善在哪

[MEME v1.1](https://huggingface.co/datasets/meme-benchmark/MEME/tree/7d02962893e7274cd76405b537516ecb824dfc9f)采用 20 个开发情境、80 个保留情境。开发第 4 轮胜出，随后 4 轮没有超过它。外测共 930 次逻辑读取，其中 385 次变化前检查、545 次变化后检查。读取只看到该时刻之前的消息。以下为六类问题等权平均，删除、级联和信息不足同时要求先前答对。

| 方法 | 六项均值 | 原文 /80 | 汇总 /80 | 追踪 /80 | 删除 /80 | 级联 /130 | 信息不足 /95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 词项 | {p(by['bm']['score']['macro'])} | 80 | 0 | 31 | 2 | 0 | 2 |
| 稠密 | {p(by['dense']['score']['macro'])} | 78 | 4 | 45 | 2 | 0 | 0 |
| 混合 | {p(b['macro'])} | 78 | 4 | 50 | 2 | 2 | 1 |
| 时序 | {p(a['macro'])} | 77 | 1 | 52 | 40 | 19 | 6 |

时序相对混合高 {pp(diff['delta'])} 个百分点。按 80 个情境配对重采样 5,000 次，95% 区间为 {pp(diff['ci'][0])} 至 {pp(diff['ci'][1])}。只看双方变化前都答对的 52 道删除题，变化后答对数为 38 对 1。检索权重、证据排列、去重和提示都发生变化，不能把优势单独归于其中一项。

- 去掉删除题，其余五项平均差为 +{pp(q['without_deletion']['delta'])} 个百分点。只看原文、汇总和追踪，平均差为 {pp(q['plain_memory']['delta'])} 个百分点，区间跨零。多条汇总从 4/80 降到 1/80。
- 情境不相交，但问题句式有重复。545 个变化后问题中有 459 个问句的原文曾在开发分区出现。其余 {after['n']} 个中时序答对 {after['temporal']} 个，混合答对 {after['mix']} 个，净多的 25 题中有 24 题来自删除。按题统计的这组结果不与六项均值混用。
- 输入从 {count(cost_b['input'])} 增至 {count(cost_a['input'])}，增加 {p(cost_a['input']/cost_b['input']-1)}。输出从 {count(cost_b['output'])} 减至 {count(cost_a['output'])}，减少 {p(1-cost_a['output']/cost_b['output'])}。在当批条件下，得分增加伴随输入成本上升。
- 作者公开的[人评样本](https://github.com/SeokwonJung-Jay/MEME-public/blob/c34f44be3a99078e9fb2afeb355abd6325083333/results/judge_audit_144.json)中，可精确对齐 {h['n']} 条，本地规则与人工相符 {h['agree']} 条。漏判正确 {h['false_negative']} 条、误计正确 {h['false_positive']} 条。抽查的是其他系统的变化后回答。若变化后统一回答 UNKNOWN，本地规则会把所有删除和信息不足题的后测判对，级联更新则是 0/130。即使加上前测，仍需检查是否滥用拒答。

本地规则侧重字面值，无法替代论文的语义裁判。[作者结果说明](https://github.com/SeokwonJung-Jay/MEME-public#known-issues)和[其他团队公布的测量](https://memoryhub.ai/benchmark/)使用各自模型和设置，不能据此算出本项目的实际名次。

## 3　完整撤回请求与无关信息

{bemula()}

## 4　复核员何时值得调用

这是对“先独立作答，再让另一种读法反查”的直接检验。用同一 7B 分别写目标清单、反推保留清单、逐行展开、输出掩码。四种读法共享底座，有相关错误。320 条合成请求校准，120 条开发选型，64 和 48 条旧题回归。每次只有动作与全部格子完全正确才算通过。

| 112 条回归题，其中 64 条应写入 | 写对 | 写错 | 完全漏写 | 转确认 |
|---|---:|---:|---:|---:|
| 直接判断 | 35 | 34 | 8 | 8 |
| 四种读法至少三种同意 | 0 | 0 | 64 | 86 |
| 从 185 个策略选出的低成本复核 | 0 | 0 | 64 | 86 |
| 增加最低有效写入约束后，事后回放 | 26 | 14 | 29 | 37 |

完全漏写表示本应写入却一次也没写。范围选错归为误写。转确认可能和漏写重叠，不能横向相加。第一次选型重罚误写、轻罚转确认，开发阶段就选出了不写入的方案。原来计划的等写入量比较因此无法估计。增加约束之后，64 条组写入 19 次、误写 5 次，等量的基础风险排序误写 8 次。48 条组写入 21 次、误写 9 次，基础排序误写 8 次。不能声称复核在两组中都更好。

新的 CPU 学习流程要求完全漏写不能增加。两批额外生成的双语题各有 42 条验收题，候选误写分别由 38 降至 12、26 降至 4，但完全漏写由 0 增到 3、2 增到 11，均未沿用。所有机制都停留在研究与预览层面。

## 5　从反例再做一轮中英研究

把两个姓名直接给选择器时，人工提示词和合成模板可以使结果看起来非常好。比如 180 对虚构姓名、两种语言，学习选择器 360/360 对都能识别两次相反要求，简单排除规则为 315/360。实际任务还要从整份登记簿分辨人名、判断所问关系和找出当前版本。

**第一组。** 在英文记录和中英合成提问上，1,447 对姓名各测两个方向和两种语言，共 5,788 句。联合匹配首位有效率为 {p(i1['right']/i1['n'])}，完整对象判断法为 {p(i2['right']/i2['n'])}。模型加姓名提取的合计改进为 {pp(mention['paired']['joint']['delta'])} 个百分点。直接与同样做姓名提取的否定规则比较，提升 {pp(mention['paired']['negation']['delta'])} 个百分点。只问前后两个位置时，710 个按语言计算的反转对没有一对两个方向都正确。说明系统可能一直选同一位。

**第二组。** 把先后次序与否定范围单独处理。排除前一组测试姓名后，重新在验证语料构造新问句。按姓名对让开发与检查分开，检查共 928 对姓名、3,712 句。

| 规则 | 当前记录第一 | 两个方向都对，按语言分开计 | 过期记录第一 |
|---|---:|---:|---:|
| 先前对象判断器 | {old['correct']} | {old['both']} / 1,856 | {old['stale']} |
| 只取最后的位置词 | 2,636 | 1,234 / 1,856 | 34 |
| 位置加否定范围 | {new['correct']} | {new['both']} / 1,856 | {new['stale']} |

首条有效率从 {p(old['correct']/old['n'])} 提至 {p(new['correct']/new['n'])}，按姓名对重采样的差值区间为 {pp(ref['ci'][0])} 到 {pp(ref['ci'][1])} 个百分点。无序号对照三者都是 896/956。第二组使用之前参与过拟合的验证语料，语句由本研究合成。结论限于程序能处理这些明确的位置和否定结构，不能声称自然会话已经解决。第一组初跑在姓名索引处报错，修复后题面与标签散列保持一致，未使用失败输出做选型。

## 6　缓存应该优先解决什么

容量固定为八份回答。用实际模型输入输出长度，在 96 条人工访问序列中模拟 144,000 次读取。未授权时直接停止 18,960 次。比较的对象为完整回答缓存，不能据此估计 KV 缓存显存、真实加速或账单。

| 失效与淘汰办法 | 需重新计算 | 过期复用 | 模拟输入 Token | 模拟输出 Token |
|---|---:|---:|---:|---:|
""" 
    for k,n in [('none','逐次重算'),('global','遇到任何改变全清'),('version','按来源版本失效'),('policy','版本失效再调淘汰策略'),('text','仅按文字，未通过')]:
        r=c[k]
        report+='| '+n+' | '+' | '.join(count(r[f]) for f in ['calls','unauthorized','input','output'])+' |\n'
    report+=f"""
按版本失效比全清少计 {p(1-c['version']['input']/c['global']['input'])} 的输入。再经过 16 轮淘汰策略选择，额外输入节省 {p(1-c['policy']['input']/c['version']['input'])}，输出节省 {p(1-c['policy']['output']/c['version']['output'])}。仅按文字的对照中有 {count(c['text']['unauthorized'])} 次版本或授权不匹配，表面回答却没有变。来源变化必须由调用者准确传给缓存。单进程账本的另一次 384 次合成检查阻止了 320 次无效提交、保留 64 次有效提交，并拦下 256 次过期派生物发布。这些检查不能证明分布式服务绝不会出错。

后续程序不用人再出题，自己生成不同访问次序，定位最薄弱的开发场景，再到新序列检验。{len(records)} 轮共 {trials} 个开发候选，第 {'、'.join(kept)} 轮获准沿用。之后三轮没有通过，程序保存结果并停止该方向。各轮以各自起点为基准，不能叠加节省比例。详见[自主缓存研究](./自主缓存研究.md)。

## 7　下一轮与 12 月 28 日交流

最值得先做的是**同成本拆分实验**。锁定同一模型、相同证据数量和输入上限，将时序选证与撤回提示分别开关，形成四组。再用未参与设计的真实表达或外部合成材料检验。主指标是整条请求全通过率，同时列出误删无关信息、遗漏旧副本、错误拒答、重新学习和输入输出。研究成功的条件应包含有用性不倒退。不要因一个删除子项提升就切换整套系统。

可以向腾讯团队直接问：“如果用户说撤回一件事，后来又从另一个来源确认了同一个事实，你们怎么证明 Agent 用的是新授权，而没有复用旧摘要？会把未撤回信息的保留、重新学习和每次撤回的计算成本放在同一套验收里吗？”

### 复核和已知问题

运行 [研究 Agent](./研究Agent/README.md) 的完整复核命令，可从封存预测或去标识回执重算。CPU 独立副本已重训三批策略，最终预测散列、评分以及七轮缓存验收均一致。历史中英试验的五条事件记录存在两条共用父节点的分支。已保留原件、分别核验关联文件，并在新版追加前刷新日志，后续测试包含双写入句柄。日志不具备外部可信时间戳。问法修复实验中有 26 条后续名次受撇号归一化影响，首位均不变。其他界限和数据许可见[来源与复现边界](./研究Agent/SOURCES.md)。
"""

    if folder.resolve().parent==ROOT:
        report=report.replace('./研究Agent/','../').replace('　[研究代码与复核包](./持续研究Agent-代码与复核.zip)','')
    atomic(folder/'研究结论与SOTA时间判断.md',report)
if __name__=='__main__':make(Path(sys.argv[1]))
