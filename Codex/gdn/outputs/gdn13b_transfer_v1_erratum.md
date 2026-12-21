# 1.3B transfer result — erratum and scope

The frozen 1.3B transfer run passes every gate written in `sequential-13b-transfer-lock-v1.json`. Its fourth-stage matched-method result is **1.2207%**, versus **1.8398%** for local Unwrite rank-32/every-64; the paired difference is **−0.6191 percentage points** (95% CI −0.6742 to −0.5714). Absolute target error also falls from 1.8447% to 1.2870%.

That supports the narrow claim: the 340M `rebased_0.060` method transferred to this pinned 1.3B checkpoint and improved the same Unwrite protocol on the already locked TOFU episodes 40–79, with matched tracking cost.

It does not support “best on 1.3B,” because the published Propagation comparator is 1.0% and was not rerun here. It does not establish scale-only generalization: there is one checkpoint per size, and training-token count is confounded with parameter count. Episodes 40–79 were already revealed in the 340M study, so this is not new-data generalization.

## Retention-direction caveat

The v1 gate tested signed `NLL_candidate - NLL_baseline <= 0`. That is valid as a written non-increase-in-loss rule, but it is not always equivalent to being closer to replay. At 1.3B the candidate's official retained-probe loss is below replay, so the signed rule can pass while replay distance worsens. The post-hoc distance recomputation supplied after unblinding found the official probe distance increased by about 0.00088 nats/token (bootstrap CI approximately [0.00062, 0.00116]); this is an exploratory correction, not a replacement of the locked v1 decision.

Therefore: **v1 passes as written; “retained facts are lossless” is not claimed.** The prospective v2 lock uses absolute distance to replay and will be applied only to new data.
