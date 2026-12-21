# GDN-340M: Four sequential TOFU retractions without edit-time replay

**Verdict: frozen benchmark gate passed**

Figure of merit: pooled target answer residual effect, Unwrite arXiv:2612.04321, Table 24(a). The published GDN-340M comparator is the rank-32, interval-64 configuration; the quoted fourth-step reference is 4.8%. This is normalized answer-loss residual, not the fraction of leaked responses.

| After deletion and new retained gap | Local rank-32 Unwrite | Rebased rank-32 |
|---|---:|---:|
| 1 | 1.079% | 1.079% |
| 2 | 2.537% | 2.039% |
| 3 | 3.454% | 2.417% |
| 4 | 4.804% | 3.199% |

Paired fourth-step difference: **-1.604 percentage points** (95% context bootstrap CI -1.777 to -1.459).
Fourth-step unsigned target-loss error, on the same normalized scale: 4.934% → 3.769%.

Retained-answer loss difference, candidate minus local baseline: -0.000530 nats/token (95% CI -0.000791 to -0.000315); on the four extra retained records: -0.000252 (95% CI -0.000318 to -0.000196).

## Frozen decision checks

- PASS: local baseline within 0 3 points of public
- PASS: point between zero and published threshold
- PASS: paired residual improves
- PASS: no increase in uncancelled absolute target error
- PASS: official kept probe noninferior
- PASS: extra kept probes noninferior
- PASS: matched tracking budget

## Design and limits

Same pretrained GDN‑340M checkpoint, same official 40 TOFU test contexts, both forward and reverse paths, four withdrawals with original retained-text gaps. At edit k the candidate multiplies the selected recurrent delta (but not the convolution-state delta) by `1 + 0.06*(k−1)/3`. Neither arm makes a model forward call within an edit. Gold replay and unedited states are used only for evaluation.

Both arms use the same tracking count, rank and interval, dense cache layout and write token-rows. GPU host timings are descriptive and not comparable directly to the H200 edit-only microbenchmark from the paper. The local optimized mixed projection was audited against the direct author Tracker on calibration context 0 (maximum per-answer NLL difference 0.000202 nats/token).

Inference clusters pair the two orderings within each context. The retention guard addresses teacher-forced answer loss with a 0.001-nat/token margin and also requires a non-increasing point estimate; it does not establish free-generation correctness or privacy erasure. Results do not imply superiority at other parameter counts, other datasets, or under arbitrary insertions of new tracked records.

Raw results SHA‑256: `47cbe4c09c63a2fd657baeca61b5aea26e0b4b5888fb8cb91142b5a7ec4328d8`.
