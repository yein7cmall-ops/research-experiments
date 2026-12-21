# Fixed-budget counterfactual states for simultaneous record deletion

**A reproducible Gated DeltaNet-340M study · research manuscript, not submitted**

## Abstract

Inference-time deletion from recurrent attention asks for the cache the model would have reached had particular records never arrived. We study simultaneous omissions with only four extra counterfactual branches beyond singleton tracking. On a locked synthetic test, an event-time activation selector produced **higher** normalized cache error than selecting the nearest predecessor (39.22% vs. 38.07%), although evaluating every requested pair offline reduced error to 18.04%. With eight eligible records and four tracked pairs, at most 24 of the 56 possible three-record requests contain any tracked pair. We replace explicit pairs by four online omissions of four-record groups and decode their aggregated interactions without replay at edit time. On a second locked synthetic test, this reduced mean error from 35.95% to 33.21% at the same logical cache size (paired difference −2.74 percentage points, 95% context bootstrap interval [−4.61, −0.93]). Groups helped quintuple deletions but hurt triples. The same directional split appeared on adapted TOFU contexts, where the group method moved the retained-answer loss farther from exact replay despite improving mean state fidelity. We establish a cache reconstruction trade-off, not better agent memory or parameter unlearning.

## 1. Problem and relation to prior work

Let \(F(S)\) be the structured inference cache after the model reads a prefix, eight delimited eligible records other than \(S\), and a common suffix. The gold answer for deletion request \(D\) is \(F(D)\), computed by segmented replay. The approximate methods may maintain branches at write time, but do not access the source tokens at edit time. The checkpoint comparator retains tokens and before-record states. All methods use the same pretrained `m-a-p/340M-20B-GatedDeltaNet-pure-baseline` checkpoint; no training, weight editing or fine-tuning is performed.

Ramesh [4] distinguishes suppressing a record's answer from recovering the state of a run that never read the record, and establishes checkpoint replay as an audit reference. Unwrite [1] already uses counterfactual branches that skip particular records and advances the branches with the model. It studies compaction and, in its sequential TOFU protocol, measures the effect after each edit. We retain the branch idea but isolate a different question: with a **fixed number of full-state branches**, what information should they hold to reconstruct *one simultaneous request* whose members were unknown at write time? Our singleton baseline is an uncompressed independent-delta diagnostic under this simultaneous protocol, not a rerun of every Unwrite technique. The public QA test adapts TOFU [3]; the source dataset's parameter-unlearning definition is not our test setting.

## 2. Explicit pairs and their coverage limit

Write \(F_0=F(\varnothing)\), \(s_i=F(\{i\})-F_0\), and \(p_{ij}=F(\{i,j\})-F_0-s_i-s_j\). For tracked pair set \(E\), the estimator is

\[
\widehat F_E(D)=F_0+\sum_{i\in D}s_i+\sum_{e\in E:\,e\subseteq D}p_e.
\]

**Coverage proposition.** For \(n\) records, a fixed collection of \(b\) pairs can affect no more than \(\min\{\binom nk,b\binom{n-2}{k-2}\}\) of the \(\binom nk\) possible requests of size \(k\ge2\) under this estimator. Each pair belongs to precisely \(\binom{n-2}{k-2}\) such requests, so apply the union bound to their families. For \(n=8,b=4,k=3\), the bound is attained by four disjoint pairs because a triple cannot contain two disjoint pairs. Thus at least 32/56 uniform triple requests receive exactly the singleton estimate, irrespective of the quality of the pair-selection rule. A real request distribution may be nonuniform, and a covered request is not guaranteed to benefit. The proposition applies only to estimators that activate a pair when both endpoints are omitted, not arbitrary decoders.

## 3. Group-omission sketch

We allocate the four extra branches to groups \(G_g\) of four slots. At stream start, a seeded, greedy incidence design chooses groups to favour covering pairs not previously covered. Specifically, selecting each group maximizes \(\sum_{e\subseteq G}(1+c_e)^{-2}\) over unselected four-slot sets, where \(c_e\) counts earlier groups containing \(e\); ties follow a seeded permutation. Neither record content nor deletion requests enter this design. A branch advances on each available record except its four members. We maintain the factual and eight singleton branches in both approaches. At edit time the available group residual is

\[
y_g=F(G_g)-F_0-\sum_{i\in G_g}s_i.
\]

Let \(X_{ge}=\mathbf{1}[e\subseteq G_g]\) for the 28 possible pairs, and \(q_e(D)=\mathbf{1}[e\subseteq D]\). The decoder computes \(w=(XX^\top+I)^{-1}Xq(D)\) and adds \(\sum_gw_g y_g\) to the singleton estimate. It is the ridge projection of request incidence onto the group incidence rows, with regularization fixed to one. It applies the same weights to all cache tensors. If higher-order interaction terms vanished, the group residuals would be \(X\) times the unknown pair effects. In the real model, each group residual also contains its third- and fourth-order interactions; the decoder does not distinguish these. Furthermore, if \(q\) is outside the row span of \(X\), two pair-effect vectors can give identical group observations but different requested corrections: any vector in the null space with nonzero inner product with \(q\) is an example. The method is a bias–coverage trade-off, not lossless recovery, and need not help small, localized deletions.

## 4. Evaluation and scope

- **A, pair selection:** 18 held-out synthetic contexts, eight eligible records apiece, two triple and two quintuple requests per context (72 requests). All four-pair methods share recruitment positions 2, 4, 6 and 7 (zero-based). Compare seeded random, nearest predecessor (recency), lexical Jaccard, and a local activation selector. The last estimates interaction magnitude from changes in earlier singleton-vs-factual state differences at a fixed coordinate subset. Dense all-pairs replays the request's pairs offline; it is a diagnostic, not a lower bound on error or an equal-budget competitor.
- **Exploratory follow-up:** after A, 12 new contexts from the first generator (48 requests) screen replay-built group states. This screen has no edit-behaviour or online performance evidence.
- **B, online group test:** 18 fresh synthetic contexts (72 requests): three new template families by three patterns of entity overlap by two suffix lengths. Probe answers are a forced choice among eight candidate tokens. Method, gate and bootstrap were locked before the run; a disjoint implementation test checked branch equivalence. The pass rule required at least 5% relative mean state-error reduction over recency, a paired 95% interval below zero, equal logical permanent cache bytes, and no drop in observed retained forced-choice accuracy. The accuracy condition is descriptive; it is not a formal non-inferiority test.
- **Public QA:** a descriptive first check on six fixed TOFU contexts evaluates explicit pairs (12 requests). A separate transfer check uses the next 18 fixed TOFU test contexts (72 requests), treats all eight interleaved records as eligible, samples two triples and two quintuples per context, and uses a 512-token common suffix. Underlying items can recur across manifests. Neither check reproduces the upstream sequential-edit TOFU table. No claim of statistical replication is made from the transfer check.

The primary statistic is request-level \(\|\widehat F(D)-F(D)\|_2/\|F_0-F(D)\|_2\), pooling all layers' recurrent tensors, then averaged with equal context weight. The squared denominator is clamped at \(10^{-18}\). Other cache tensors are included when assembling the estimator and when measuring cache bytes. Inference comparisons use paired percentile bootstrap intervals over **contexts**, not individual requests (10,000 draws for A, 20,000 for B); the same checkpoint is shared throughout. We report next-token KL from replay, retained forced-choice accuracy, and replay-relative answer NLL on public QA. The local locks are time-ordered files in the package, not public preregistrations.

The tested environment is one NVIDIA RTX 5070 Ti Laptop GPU, FP32 and TF32 disabled. The loader permits exactly 24 unused legacy `attn.D` tensors and no missing active weights. The segmentation of each gold replay matches online forwards. An optional single-forward checkpoint replay is used for timing only when within 0.005 normalized state error from the segmented reference; otherwise segmented replay time is used. This check originally halted A after 11 completed episodes; the run continued without changing requests, estimators or the primary gate. Four timing samples used the fallback. Timing reflects the implementation, not optimized equivalent FLOPs. Logical branch bytes exclude temporary copies, overlapping caches for comparing methods, and the model itself; checkpoint additionally retains token IDs. B's sketch edit time excludes its small CPU coefficient solve. Token-rows measure forwarded tokens across branch rows, not FLOPs.

## 5. Results

### A: choosing four individual pairs did not pass

| Estimator | Mean normalized state error | Retained accuracy | Retained next-token KL |
|---|---:|---:|---:|
| Independent singleton | 43.48% | 17/72 | 0.01569 |
| Four random pairs | 40.40% | 19/72 | 0.01290 |
| Four recent pairs | 38.07% | 19/72 | 0.01141 |
| Four lexical pairs | 39.20% | 18/72 | 0.01279 |
| Four local activation pairs | 39.22% | 19/72 | 0.01339 |
| All requested pairs, offline | 18.04% | 21/72 | 0.00693 |
| Exact replay | 0% | 23/72 | 0 |

Local selection minus recency: **+1.157 percentage points**, paired 95% interval \([+0.066,+2.568]\) points. Local selection had no active pair in 28 of the 72 requests. The dense diagnostic changes state error and KL but remains substantially short of exact replay. On the first six public test contexts, dense pairs reduced state error from 21.19% (singletons) to 3.92%, and reduced mean absolute answer NLL gap to replay from 0.01117 to 0.00179 on retained probes and 0.03765 to 0.00526 nats/token on withdrawn probes. Four recent or local pairs were practically unchanged from singletons there.

In the exploratory replay-built experiment, the group sketch improved the pooled state residual versus recency (32.72% vs. 35.32%), but the direction differed by size: 27.55% vs. 23.70% on triples and 37.89% vs. 46.93% on quintuples. This evidence motivated B and is not part of B's gate.

### B: same logical cache; opposite effect by request size

| Online estimator | All requests | Triples | Quintuples | Retained forced choice | Retained next-token KL |
|---|---:|---:|---:|---:|---:|
| Independent singleton | 39.98% | 28.04% | 51.91% | 12/72 | 0.01393 |
| Four random pairs | 36.53% | 24.40% | 48.67% | 10/72 | 0.01168 |
| Four recent pairs | 35.95% | **24.40%** | 47.50% | 10/72 | 0.01156 |
| Four group branches | **33.21%** | 27.08% | **39.35%** | 14/72 | 0.00818 |
| Exact replay | 0% | 0% | 0% | 15/72 | 0 |

The pooled sketch reduced state error by 7.62% relative to recency and won on 14 of 18 contexts. The paired subgroup differences were +2.68 points for triples (95% interval [+0.72,+4.73]) and −8.16 points for quintuples (interval [−11.67,−4.86]); intervals are descriptive and not adjusted for multiplicity. This reproduces the direction observed in the exploratory screen. The pooled reduction is tied to the balanced request mix. The retained accuracy count passed the descriptive gate, but with only 15 correct even under exact replay, the probe provides weak evidence about semantic quality. On withdrawn answers, NLL was 9.241 nats for the sketch and 9.219 for recency versus 9.507 for exact replay; groups did not match exact omission.

| Method | Logical cache MiB | Write token-rows | Write ms | Edit ms |
|---|---:|---:|---:|---:|
| Exact checkpoint replay | 226.125 + tokens | 146 | 733.48 | 120.55 |
| Independent singleton | 226.125 | 961 | 765.41 | 13.59 |
| Four recent pairs | 326.625 | 1325 | 827.96 | 11.07 |
| Four group branches | 326.625 | 1389 | 802.22 | 23.69 |

Medians exclude the first context. The sketch used more token-row work than four recent pairs and took roughly twice as long to edit. Its faster edit than checkpoint replay is not a claim of overall wall-clock savings: checkpoint replay was exact, performed much less write work, and retained raw token IDs. CUDA branch-vs-replay checks gave maximum absolute recurrent-coordinate differences of \(7.15\times10^{-7}\) in A and \(4.976\times10^{-4}\) in B. The B maximum passed the fixed \(5\times10^{-4}\) threshold narrowly; it is numerical agreement on two audited contexts, not bitwise equivalence or verification of every request.

**Geometry versus behavioural state error.** Enumerating all 56 triples and all 56 quintuples for the 18 deployed designs, all requests intersected at least one group in at least two positions. The recency pair designs activated on 41.1% of triples and 92.9% of quintuples. Without fitting or running the language model, the group decoder left 77.5% of triple incidence energy and 59.0% of quintuple incidence energy unexplained under an unweighted squared edge-coefficient metric; recency left 85.7% in either case. Yet the group estimator was worse on model states for triples. Geometry is a design diagnostic, not a surrogate for cache fidelity; edge interactions are not isotropic and group residuals are not pure pair measurements.

### Transfer: the size split recurs; retained-answer fidelity regresses

| Estimator | State error, overall | Triples | Quintuples | Retained answer gap | Withdrawn answer gap |
|---|---:|---:|---:|---:|---:|
| Independent singleton | 22.78% | 18.02% | 27.53% | 0.01737 | 0.02808 |
| Four random pairs | 20.60% | **15.81%** | 25.40% | 0.01560 | 0.02444 |
| Four recent pairs | 20.66% | 16.14% | 25.18% | **0.01374** | 0.02226 |
| Four group branches | **19.21%** | 16.46% | **21.97%** | 0.02725 | **0.01819** |

On 18 adapted TOFU contexts, group branches again improved mean state error over recent pairs on quintuples and slightly worsened it on triples. Answer gaps are mean absolute differences in teacher-forced NLL from replay, in nats/token; smaller is closer to replay, not necessarily more correct. The sketch better matched replay on withdrawn answers but nearly doubled the gap on retained answers. This falsifies the simple extrapolation from lower pooled state residual to better preservation of retained-answer behaviour. These are paired descriptive results on one checkpoint, not a second statistical confirmation or a generalization claim.

## 6. Limits and decision

The identified effect is request-dependent. Low sparse-pair activation is a structural weakness, but it does not predict which estimator wins: even when many triples activate no pair, their group readout may incorporate unrelated higher-order terms. On quintuples, four exact pairs capture only a subset of the ten requested pair interactions; broader group coverage can trade increased reconstruction bias for a better fit to that request regime. These are mechanisms consistent with the observations, not identified causal decompositions of the model's residuals.

An adequate follow-up would vary group size and branch budget, compare against diverse/disjoint pair placements and an equally tuned compressed checkpoint or delta baseline, replicate on a second checkpoint with stronger exact-replay QA, and test nonuniform/semantic requests and long, interleaved write-delete streams. Neither four-branch estimator is demonstrated as a persistent editor: its auxiliary branches refer to the pre-edit stream and cannot be assumed valid for a subsequent edit. In addition, caches can still contain information about records; omitting a record from the reconstructed factual state is not a proof of its erasure from those auxiliary branches. Future timings should include actual peak allocator bytes and edit latency including coefficient calculation. The present evidence supports a narrow fixed-budget technical result, not a claim of being state of the art, of semantic erasure, or of matching the breadth of Unwrite's evaluation.

## References

1. Yihao Qiao and Sihao Hu. *Unwrite: Deleting Records from Linear Attention Memory without Replay*. arXiv:2612.04321. Upstream code revision `7690c408844eb132aae460dfd0c65280f2156b21`.
2. Songlin Yang, Jan Kautz, and Ali Hatamizadeh. *Gated Delta Networks: Improving Mamba2 with Delta Rule*. arXiv:2412.06464.
3. Pratyush Maini et al. *TOFU: A Task of Fictitious Unlearning for LLMs*. arXiv:2401.06121.
4. Vishwajith Ramesh. *Exact Record Omission in Delta Attention: A Transport Criterion, Its Cost, and a Replay Certificate*. arXiv:2609.06872.

Exact revisions, replay instructions, test protocols, per-request outputs and analysis code are in the reproduction package. Test inputs were synthetic or public; no personal memory or live agent data were used.
