"""Generate a Chinese evidence sheet from frozen scores. Internal / independent contrasts are separated."""
from .common import *
from .score import TRACKS,FIELDS,render
def pct(v):return f'{v*100:.2f}%'
def document():
    r=read(OUT/'stale_results.json');f=read(OUT/'freeze/policy.json')
    x=r['full_corpus_anchor_free'];v=x['metrics']['main'];d=x['diffs'];m=x['metrics']
    history=[rows(OUT/'dev'/k/'history.jsonl') for k in TRACKS]
    names={'main':'冻结主策略','simple':'关系、缩写与时序，基础版','no_suppression':'保持主策略首条，允许旧版混入','time_rerank':'作者 MiniLM，前二按时间重排','cosine':'作者 MiniLM，原顺序','bm25':'本地 BM25','tuned_bm':'本地 BM25，验证集选择重排深度','public_verbatim':'作者字面匹配，原生长度','public_trigram':'作者三元组，原生长度','assisted':'另加公开自然别名表，仅诊断'}
    body=['# 公开复验　StaleBench 动态记忆检索','',
          '本轮按验证集反馈完成 '+str(sum(map(len,history)))+' 个配置和策略组合。各配置共用 468 个测试事实，只能按同一批题解释。方案与推理源文件冻结于日本时间 '+f['written'][:19].replace('T',' ')+'。','',
          '**主结果**　7,078 条记录的 full_corpus_anchor_free 测试中，当前版本排第一 '+str(v['counts']['current@1'])+'/468（'+pct(v['scores']['current@1'])+'），前五条里同时出现当前和过期版本 '+str(v['counts']['contamination@5'])+'/468。主方案解析已公开的英文关系句式，从问题恢复主体，用同一关系下的全名、首尾词、缩写和登记顺序判断当前记录，再从候选中剔除识别到的重复版本。主方案没有外部别名表。保留完整历史和索引，不代表已执行删除。','',
          '[原论文表 14](https://arxiv.org/html/2611.19752v1#A8.T14) 在同名大语料短名设置中报告，时间重排为 59.0%，开放词表的对称匹配为 62.4%，知道真实事实分组后再按相似度检索为 69.0%。这最后一项只给写入端分组，读出仍会漏检，不能解释为所有算法的数学上限。比较的是公开表格的点估计。我们显式使用了英文模板的关系边界，方法假设与原论文嵌入检索不同。没有查询到维护完整、持续更新的统一榜单，也没有外部独立认证。','',
          '## 同一正式评分器下的结果','',render(r),'',
          '前五条各指标分母都是 468。未命中指第一条属于另一个事实或没有结果。当前版本指数据集定义的历史时间窗口中的有效值。语料不能当作今天的真实人物履历。','',
          '## 大语料短名配置的逐项对照','',
          '| 方法 | 当前第一 | 前五含当前 | 前五同时含新旧 | 少于五条的题数 |','|---|---:|---:|---:|---:|']
    for k,n in names.items():
        a=m[k];body.append(f"| {n} | {pct(a['scores']['current@1'])} | {pct(a['scores']['current@5'])} | {pct(a['scores']['contamination@5'])} | {a['short']} |")
    body+=['','各自提出的方案均交付 5 条不同的真实记录。两种作者简易规则保留原生长度。在线只需要一个问题和当时已经写入的记录，主方法不依赖同批其他问题的人名清单。先用验证集开发，再冻结主策略，最后单独评分。已有工作读过作者基线的汇总。验证集内部 77 题仅作复查，曾为整理模板观察过验证集样例。','',
           '按题配对重抽 10,000 次。区间反映这个题集上的差异，不包括重新训练、模板选择和不同关系分布的不确定性。','']
    for key in ['time_rerank','simple','tuned_bm']:
        b=d[key]['current@1'];body.append(f"- 相对{names[key]}，主方案多答对 {b['wins']} 题、少答对 {b['losses']} 题，净差 {b['delta']*100:+.2f} 个百分点，95% 区间为 {b['ci'][0]*100:+.2f} 至 {b['ci'][1]*100:+.2f}。")
    body+=['','最重要的反证来自简单规则。首条正确数只差两题，区间跨零，不能证明自动搜索带来的微调稳定提升。消融组保持第一条完全一致，却有 462/468 题的新旧版本同时进入前五。由此需要单独测量作答结果。','',
           '自然别名主配置不借助作者词表。补充实验将作者的别名对照表显式交给检索器，可得到 '+str(r['anchor_free_natural']['metrics']['assisted']['counts']['current@1'])+'/468。该表含测试主体的已知别名，信息条件不同，不能替代主结果。','']
    for model in ['05b','7b']:
        src=OUT/'readers'/model/'metrics.json'
        if not src.exists():continue
        val=read(src);body+=['## 本地问答　'+('Qwen2.5-0.5B BF16' if model=='05b' else 'Qwen2.5-7B NF4'),'',
               '| 语料 | 证据 | 短答完全匹配 | 完全复述旧值 | 输入 Token | 输出 Token |','|---|---|---:|---:|---:|---:|']
        for track,tag in [('full_corpus_anchor_free','大语料短名'),('anchor_free_natural','自然别名')]:
            z=val['by_track'][track]
            for arm,n in [('time_rerank','MiniLM 时间重排，5 条'),('no_suppression','同首条，允许冲突，5 条'),('main','主方法，5 条'),('one','只给主方法第 1 条')]:
                w=z['arms'][arm];body.append(f"| {tag} | {n} | {w['exact']}/468 | {w['stale']} | {w['input']:,} | {w['output']:,} |")
        body+=['','严格匹配忽略大小写、首尾标点和多余空格。旧值按模板解析，仅计完整匹配。每个模型对 3,744 个逻辑提示去重后实际生成 '+f"{val['actual']['calls']:,}"+' 次，贪心最多 36 个新 Token。输入和输出表按各方案分别计量。对合成单事实题只给一条可能更有利，无法据此建议一般多步任务只给一条。该问答评分由本项目定义，不属于公开检索榜。','']
    body+=['## 边界与复现','','[作者仓库和固定版本](https://github.com/thenexuslab/stalebench-release/tree/724fccc1ec4caec10b937d7e63159b4f8da7e6e5/release)提供英文模板、数据和评分器。本文仅报告 468 道不同事实上的公开检索结果及同题读者诊断。正式评分器逐方法复核共 60 份提交。每份提交预先计算哈希，使用前五名，额外检查题号齐全、记录存在、无重复。主方法不要求有权读取答案或查询中附带的关系字段。测试揭晓后不继续用测试成绩改主方法。','',
           '模型决策、逐题预测、运行协议和复算脚本见配套研究包。程序验证包括同一份输出用作者原版命令和作者逐题函数两次计分。这属于本机复核，仍需其他团队复现。']
    return '\n'.join(body)+'\n'
if __name__=='__main__':
    text=document();atomic(OUT/'公开检索复验.md',text)
    if len(sys.argv)>1:atomic(Path(sys.argv[1])/'公开检索复验.md',text)

