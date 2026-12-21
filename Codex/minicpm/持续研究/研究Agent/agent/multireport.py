"""Build an auditable scale-track scorecard from the official and supplemental metrics."""
from .common import *
M=OUT/'multivalue'
def p(x):return f'{100*x:.2f}%'
def render():
    z=read(M/'results.json');a=z['scale_anchor_free'];b=z['scale'];d=a['groups']['all'];r=d['main'];f=read(M/'lock.json')
    diff=a['delta']['all']['baseline']['current@1'];ci=diff['ci']
    output=['# 第二轮公开复验　一个事实可以同时有多个有效值吗？','',
            '以同一名运动员同时参加俱乐部和国家队为例。只保留最近提到的一支队，可能丢掉另一支仍有效的队。如果每条旧记录都保留在提示里，又会把已经离开的队带进答案。','',
            '**冻结主结果**　StaleBench 的 scale_anchor_free 配置，15,809 条记录、2,904 个事实。当前记录排在第一位的有 2,697 题（92.87%）。前五条中有新旧冲突的有 154 题（5.30%）。前五条覆盖的不同有效值占 93.73%，各题等权。完整覆盖有效值同时不混入同事实旧值的有 2,546 题（87.67%）。最后两项由本地程序另计。','',
            '## 从第一轮方法到这次改进','',
            '保留全部时序记录。用验证集拟合的树模型，根据同一关系下的主体、简称歧义、同一值的重复支持、最近年份和候选位置估计证据有效性。首条按置信度选择，其余不同的值达到门槛才一起送入上下文。剩余位置用其他检索候选填满。输出固定五个不同的真实语句编号。主方法使用公开英文句式的主体和关系边界，不使用测试金标、外部别名表或训练时以外的事实身份。','',
            f"验证集按查询哈希分成 {f['partitions']['fit']} 条拟合、{f['partitions']['select']} 条选型和 {f['partitions']['lockbox']} 条内部复查。研究 Agent 比较 {f['n']} 个候选，冻结的次值接纳门槛为 {f['arms']['main']['threshold']}。选择时先要求开发集新旧并存率不高于 5.4%、不同有效值覆盖率不低于 74.2%，再比较首条正确率。门槛来自论文中不同方法的参照值，是本项目设定的研究目标。",'',
            '| 方案 | 第一条当前 | 第一条过期 | 第一条未命中 | 前五新旧并存 | 不同有效值覆盖 | 全覆盖且无旧值 |',
            '|---|---:|---:|---:|---:|---:|---:|']
    methods=[('bm','本地 BM25'),('time','本地 BM25 前二时间重排'),('baseline','第一轮简化时序规则'),('same_year','保留同年多值'),('single','学习排序，只留一种值'),('all_versions','保持首条，放回其他版本'),('best_top','追求首条正确的备选'),('main','按预设约束选出的方案')]
    for key,name in methods:
        t=d[key];output.append('| '+name+' | '+' | '.join(p(t[k]) for k in ('current@1','stale_rate','miss_rate','contamination@5','value_recall','pure_complete'))+' |')
    output+=['',f"相对第一轮简化时序规则，多命中 {diff['wins']} 题、少命中 {diff['losses']} 题，净增 {diff['wins']-diff['losses']} 题，首条正确率提升 {100*diff['delta']:.2f} 个百分点，按问题重抽 10,000 次的 95% 区间为 {100*ci[0]:.2f} 至 {100*ci[1]:.2f}。前五新旧并存率从 6.16% 降至 5.30%，配对区间跨零。不能声称后者已有稳定改善。",
            '','**保留反例。** 第一条直接命中过期版本由简单规则的 12 次增加到 42 次。总分上涨主要来自更少的实体漏检。只留置信度最高的一条时，首条表现相同，前五新旧冲突只剩 4 次，但多个有效值的覆盖变差。若业务最怕同时看到相互矛盾的内容，可以选择更保守的版本。','',
            '## 避免重复计算旧题','',
            '| 子组 | 题数 | 主方法第一条当前 | 简单规则第一条当前 | 主方法不同值覆盖 | 新旧冲突 |',
            '|---|---:|---:|---:|---:|---:|']
    for k,name in [('all','全部短名测试'),('earlier','与上一轮相同的事实'),('additional','排除上一轮事实'),('parallel','最终同时有多个不同有效值')]:
        t=a['groups'][k];z1=t['main']
        output+=[f"| {name} | {z1['n']} | {p(z1['current@1'])} | {p(t['baseline']['current@1'])} | {p(z1['value_recall'])} | {p(z1['contamination@5'])} |"]
    output+=['',f"最后一行与前面的组有交集。测试集中有 2,436 条属于数据源的多值历史，最终时点还同时有多个不同值的只有 {a['groups']['parallel']['main']['n']} 条。作为较简单的同名对照，scale 有完整人名，首条正确率为 {p(b['groups']['all']['main']['current@1'])}。两种配置使用相同的事实。",'',
           '## 外部参照与限制','',
           '[论文表 25](https://arxiv.org/html/2611.19752v1#A13.T25) 的短名列报告，对称模糊匹配的首条当前率为 62.7%、新旧并存率 5.4%、集合召回 60.3%。时间重排为 52.4%、68.1%、74.2%。这些是论文舍入值。本文在同名公开任务上测得更高的首条点估计。使用专门的英语关系提取规则和允许拟合的数据，无法据此宣称全面超过任何产品。尚未在外部榜单独立核验，也不能把首条当前率当作完整问答或自动写入正确率。','',
           '主指标、新旧并存、未命中、过期、前五命中由[固定版本原版评分器](https://github.com/thenexuslab/stalebench-release/blob/724fccc1ec4caec10b937d7e63159b4f8da7e6e5/release/evaluate.py)与逐题函数分别复核。本地集合召回把当前语句的值从英文模板还原，按归一化值去重，再计算覆盖率。全部 2,904 个事实的主参考值均在还原的有效值集合内。仅按全部有效语句编号计覆盖时为 '+p(r['id_recall'])+'，两者分母不同。保留全部 15,809 个语句与额外索引，不主张零存储成本。']
    if (M/'stress/results.json').exists():
        stress=read(M/'stress/results.json')
        output+=['','## 事后压力检查','',
            '检查沿用冻结的权重、阈值和标签。只有输入的表达或到达次序变化。这些分数属于本地诊断，不能替代官方测试。','',
            '| 干预 | 当前第一 | 相对原结果，第一条改变 | 不同值覆盖 | 新旧冲突 |',
            '|---|---:|---:|---:|---:|']
        for key,name in [('opaque_ids','全部更换随机标识'),('within_year','同一年内乱序'),('delayed','10% 的记录延迟 1–3 年到达'),('year_noise','10% 的年份标错一年'),('quoted','登记句增加引用符号'),('polite_query','问题增加礼貌前缀'),('changed_wording','约一半登记句换一种表达')]:
            t=stress[key];output.append('| '+name+' | '+' | '.join(p(t[u]) for u in ['current@1','top_different','value_recall','contamination@5'])+' |')
        output+=['','标识替换的完整排序必须逐题完全一致。句式干预若大幅掉分，说明模板识别是关键假设。下轮应先在新句式、新语料和新用户分组上复测，不得把调整后回看同一测试集的结果当作独立进展。']
    return '\n'.join(output)+'\n'
if __name__=='__main__':
    target=Path(sys.argv[1]) if len(sys.argv)>1 else OUT
    atomic(target/'多值记忆公开复验.md',render())

