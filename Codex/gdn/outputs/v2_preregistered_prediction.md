# v2 预注册预测记录（Pre-registered Prediction）

**写入时间：2026-12-11 21:20（本地时间）**
**写入时状态：GLA-340M confirmatory run 尚未启动，`tofu-transfer-v2-gla340m*.jsonl` 不存在**

依据 `work/gdn-study/sequential-transfer-v2-lock.json` → `prediction` 字段：

> "Before opening outcomes, record the expected relative fourth-step reduction interval,
>  whether absolute target error remains non-increasing, and whether both
>  retention-distance gates pass."

---

## 0. 锁定配置

| 项 | 值 |
|---|---|
| 候选方法 | `rebased_0.060`（340M 锁定，gain / schedule / rank / projection 一律不改） |
| 目标 checkpoint | `m-a-p/340M-20B-GLA-pure-baseline` rev `c59b1ec11520f15c69c8db04b596bd1ec9ed32ae` |
| checkpoint sha256 | `67a7fc6be0fee52f7295ae1fee07b4da5e6b852387fd2f8bdbd9f6e139ce024c` |
| manifest | seed `20261211`, SHA256 `66fbdef29c89b43c3cb79bbee22e57652930fc4ee502b30300a85e4e840863fa` |
| 匹配预算对照 | 本地 rank-32/every-64 Unwrite |
| 最强同模型对照 | 本地重跑 Propagation |
| 保留性门 | 官方 probe 与 4 个 extra probe 均值：点估计 ≤ 0 且 95% CI 上界 ≤ 0.001 nats/token |

---

## 1. 预测一：第四次删除的相对下降区间

**预测：10% – 40%，点预期约 25%**

| 参考 | 相对下降 |
|---|---|
| GDN 1.3B v2 实测（本轮已完成） | **38.5%**（1.5740% → 0.9680%） |
| GDN 1.3B v1 | 33.6%（1.8398% → 1.2207%） |
| **本次预测（GLA-340M）** | **10% – 40%，点预期 25%** |

**理由**：

- 机制本身与架构无关：`RebasedTracker` 对递归 delta 施加冻结乘子 `factor = 1 + count/3 * gain`，只依赖「状态对输入仿射」这一性质，GLA 同样满足。
- 但 `gain = 0.060` 是在 **GDN-340M** 上调出来的。GLA 的门控结构与 GDN 不同，同一增益未必最优。
- 区间下界 10% 对应「机制几乎不迁移」，上界 40% 对应「与 1.3B 同等强度」。
- 已知论文对照（Table 24(a)，第 4 次删除，r=32）：GLA-340M 基线约 **7.0%**，GDN-340M 约 4.8%，GDN-1.3B 约 1.8%。基线残差越大，同样的绝对改善对应的相对比例越不稳定。

**证伪条件**：若实测相对下降 < 10%，则「跨架构迁移」不成立；若 > 40%，则本预测过于保守。

---

## 2. 预测二：absolute target error 是否保持非增

**预测：是（不增加）**

| | 1.3B 实测 |
|---|---|
| 基线 absolute_target_error | 1.5740% |
| 候选 absolute_target_error | 1.0578% |
| 差 | −0.5162 pp |

**理由**：rebase 机制的设计目的就是减小已删目标上的偏差；1.3B 上已观察到显著下降。未见任何机制性理由使 GLA 上反向。

**风险**：若 GLA 的门控使 delta 的线性传播假设失效，absolute error 可能反而上升。

---

## 3. 预测三：两个保留性门是否都通过

**预测：官方 probe 门不通过；extra probe 门通过。整体 `passed: false`。**

| 门 | 1.3B 实测 | GLA-340M 预测 |
|---|---|---|
| `candidate_official_replay_distance_noninferior` | **false**（点估计 +0.000866，CI 上界 +0.001026） | **false** |
| `candidate_extra_replay_distance_noninferior` | true（点估计 −0.000341） | **true** |

**理由**：

- 官方 probe 的退化是**方法属性，不是 checkpoint 属性**。`retained_first` 是 `retain[plan["retained_before"][0]]`，即前缀中最靠前的保留记录 —— 它在所有 context 中处于相同结构位置，1.3B 上稳定退化（CI 严格为正），换 checkpoint 大概率复现。
- extra probes 的均值在 1.3B 上已为负（候选更接近 replay），该方向预计保持。
- 1.3B 上的失败已经证明 `gain=0.060` 无法同时满足两个门；锁文件禁止调 gain，因此**本次跑之前即可预判整体不通过**。

**证伪条件**：若官方 probe 门在 GLA-340M 上通过，则说明该失败与架构相关而非方法属性 —— 那是一个有价值的正面结果，需要重新解释 1.3B 的失败。

---

## 4. 附加预测（未在锁文件中要求，供事后对照）

| 项 | 预测 |
|---|---|
| 候选 vs 本地 Propagation | 候选**不优于** Propagation，CI 大概率跨零 |
| 基线绝对值 | stage4 signed residual 约 **6% – 8%** |
| 审计 | CUDA Graph 等价性应保持 `max_nll_error = 0.0` |

**依据**：`rebased-prop-340m-smoke2-summary.json`（单 episode smoke，1 个 context）中 `rank32_every64` 的 stage4 signed residual 为 **7.387%**，与论文 GLA-340M 的 7.0% 同量级。

---

## 5. 诚实披露

1. **本预测在 1.3B v2 结果全部打开之后写下。** 它对 GLA-340M 是前瞻的，但对「rebased_0.060 在 1.3B 上的表现」不是盲的。这限制了它作为独立验证的效力。

2. **一个 340M smoke 测试已在本预测之前运行**（`rebased-prop-340m-smoke2-summary.json`，**仅 1 个 episode**）。它暴露了基线量级（7.387%），但未运行 `rebased_0.060` 候选，也未运行 Propagation，因此 confirmatory 的三方对比结果仍属未打开。

3. **astra 已实现的 `rank_propagation` 不在 confirmatory 路径中**（`v2_resolution_status.md` 记录其「remained worse than full Propagation」）。本预测只针对锁定的 `rebased_0.060`。

4. **P0-1 协议问题已由 astra 解决**：v2 manifest（`66fbdef2`）与 v1 manifest（`b4cb2536`）hash 不同，episode 标签 40–79 相同不构成复用；驱动与汇总脚本已改为校验 manifest 声明的 test ID。

---

## 6. 结果回填区（运行完成后填写）

```
运行启动时间      :
运行完成时间      :
merged SHA256     :

stage4 signed residual (%)   基线 ____ / 候选 ____ / Propagation ____
相对下降 (%)                  ____   预测 10–40%，点预期 25%  → 命中 / 未命中

absolute_target_error (%)    基线 ____ / 候选 ____
是否非增                      ____   预测「是」            → 命中 / 未命中

official 门 点估计 ____  CI上界 ____  → 通过 / 未通过   预测「未通过」
extra   门 点估计 ____  CI上界 ____  → 通过 / 未通过   预测「通过」
整体 passed                    ____   预测 false

候选 − Propagation (pp)  ____  CI95 [____, ____]
```
