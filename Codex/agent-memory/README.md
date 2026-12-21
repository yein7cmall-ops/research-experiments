# Agent Memory Consistency Under Semantic Retraction

## 论文与会议材料

[英文工作论文](paper/manuscript.pdf) · [LaTeX 源文件](paper/manuscript.tex) · [腾讯云交流简报](paper/tencent-brief.pdf) · [Cube 离线交互演示](paper/demo/index.html) · [实验与文献索引](literature/README.md)

研究问题是用户撤回或更正一条事实后，怎样判断哪些回答和草稿还有效。证据分三层。首先核对可见状态和阅读输入能否复现全量重建。随后评分目标记忆和无关知识各保留多少。最后在相同输入上比较实际推理工作量。正式 LongMemEval 裁判和 Zep 云端实测待配置，当前没有 SOTA 结论。

![三个研究问题的实测对照](paper/results-zh.png)

[中文矢量图](paper/results-zh.pdf) · [图表数据生成脚本](paper/summary_figure.py)

| 想看的结果 | 原始证据与复核入口 |
|---|---|
| 未读记录为什么会影响回答 | [四种阅读预算、归一化对照与跨语料复核](RANK_SENSITIVITY.md) |
| 复用旧提示词前缀能再省多少推理 | [140 次单样本生成与强缓存对照](PREFIX_RESULTS.md) |
| 撤回目标时误删了多少无关事实 | [Bemula 与 MEME 的划分、结果和代码](independent_v2/README.md) |
| 用户只给撤回指令时，能定位多少条来源 | [九种文本策略和等数量对照](independent_v2/localize/README.md) · [按预算计算的上限](independent_v2/localize/bound/README.md) |
| 旧值会不会从替换指令里重新出现 | [逐请求审计](independent_v2/temporal_audit/README.md) · [替换写回实验](independent_v2/replacement/README.md) |
| 时间倒序和文本截断是否影响读入 | [数据顺序与实际时刻](order_audit/README.md) |
| 作者提供的问答评分器跑出了什么 | [FactConsolidation 逐题复计](literature/factconsolidation/README.md) · [LongMemEval 待评记录](official/README.md) |
| 旧任务、分支或快照能否覆盖新结果 | [43 项一致性回归](consistency_audit/README.md) · [Cube 在 WSL2 上的实测](CUBE_WSL.md) |

## 其他实验与复现

[公开题的三后端对照和中断恢复](COMPONENT_UPDATES.md) · [配对回答图](component_comparison.svg) · [并发发布与恢复实现](src/publication.py)

[事后更正与新增证据](TEXT_CORRECTIONS.md) · [真实编码开销](retraction/correction_encoding/summary.json) · [配对问答与更正前后的差异](retraction/correction_answers/summary.json)

[三种检索器的同口径对比](HYBRID_RETRACTION.md) · [论文矢量图](hybrid_comparison.svg) · [真实回答与用量](retraction/hybrid_reader/summary.json)

[动态检索与语义撤回实验](RETRIEVAL_IMPACT.md) 覆盖 43,395 次独立编辑和 4,700 步连续编辑，另含原始阅读输入的证据排序与会话干预。

主实验见[论文研究报告](research_report.md)、[复现入口](RETRACTION_RUN.md)和[对比图](retraction_comparison.svg)。主实验核验命令为 `python -B src/verify_study.py`，使用本机工作目录的公开数据。

真实模型、公开评测及 Cube 接入请从 [研究报告](research_report.md) 和 [复现说明](REAL_RUN.md) 开始。`run_live.ps1` 是实测入口。根目录 `summary.json`、`trial_metrics.csv` 和下文对应早期模拟，`real_local` 是暴露旧日期残留的开发记录。

## Original synthetic benchmark

This directory contains a self-contained synthetic benchmark for comparing four ways to correct an Agent memory after an important fact changes.

The benchmark is intentionally independent of any model provider. It evaluates state transitions, dependency handling, stale-memory visibility, preservation of unrelated memories, recomputation cost, and external side-effect compensation. An existing Agent implementation can be connected later through the adapter boundary in `src/experiment.py`.

## Research question

When one semantic fact changes, can a memory control layer update only the affected derived artifacts while preserving unrelated state and preventing stale information from being retrieved?

## Hypotheses

- **H1 — selective correctness**. Semantic selective retraction lowers stale-memory leakage and preserves unrelated post-snapshot memories better than item deletion and runtime rollback.
- **H2 — cost**. Full replay reaches comparable answer correctness but recomputes more artifacts and consumes more estimated tokens than dependency-closure recomputation.
- **H3 — side effects**. A side-effect ledger with compensation records fewer uncompensated external actions after a fact correction.
- **H4 — scaling**. As the number of unrelated memories grows, runtime rollback loses more state while selective recomputation keeps the affected recomputation set approximately constant.

## Experimental assumptions

1. Facts and derived artifacts form a directed acyclic dependency graph.
2. A correction creates a new fact version and retracts the old version from the active branch.
3. Retrieval only sees active nodes in the selected branch.
4. Tool calls are represented in a side-effect ledger. A real external system would require idempotency keys and a provider-specific compensating action.
5. The synthetic generator uses deterministic text templates so the benchmark measures state-control behavior rather than language-model variance.

## Strategies

- `naive_delete` removes the old fact but leaves derived artifacts unchanged.
- `full_replay` applies the correction and regenerates every derived artifact.
- `runtime_rollback` restores a pre-change environment snapshot, applies the correction, and regenerates artifacts. Post-snapshot unrelated additions are lost.
- `semantic_selective` retracts the old fact, computes its descendant closure, regenerates only affected descendants, preserves unrelated additions, and records compensation for the old external action.

## Run

From this directory:

```powershell
python .\src\experiment.py --trials 100 --min-unrelated 5 --max-unrelated 25 --seed 7 --output ..\..\outputs\agent_memory_experiment
```

The command writes `trial_metrics.csv`, `summary.json`, and `example_trace.json` to the output directory.

## Primary metrics

- `affected_update_accuracy` — affected outputs contain the new value and do not contain the old value.
- `unrelated_retention` — fraction of post-snapshot unrelated memories still present.
- `stale_leakage` — whether the old value remains visible in active memory or derived artifacts.
- `recomputed_nodes` — number of derived artifacts regenerated after correction.
- `estimated_token_cost` — deterministic proxy based on the text regenerated after correction.
- `uncompensated_side_effects` — old external actions without a recorded compensation.

The synthetic numbers are engineering validation for the control logic. They are not publication results until the same protocol is run with the actual Agent implementation and a fixed model/version.
