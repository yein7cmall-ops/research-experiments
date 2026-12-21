# Paper claims ledger (v1 transfer)

This file is the claim boundary for the completed 1.3B transfer run. It is
deliberately narrower than a generic SOTA claim.

## Supported

- On the already exposed TOFU episodes 40–79, fixed `rebased_0.060` lowers the
  pooled fourth-stage signed residual on the pinned 1.3B checkpoint from 1.8398%
  to 1.2207% against local Unwrite rank-32/every-64.
- The paired improvement is −0.6191 percentage points (95% context bootstrap
  CI −0.6742 to −0.5714), with lower pooled unsigned target error and matched
  tracked rows/cache.
- The same frozen method improves both forward and reverse deletion orders.

## Not supported

- Not a claim of beating Propagation (published 1.0% at 1.3B; not rerun).
- Not new-data generalization, because episodes 40–79 were exposed during the
  340M study.
- Not scale-only generalization: parameter count and training-token count are
  confounded and there is one checkpoint per size.
- Not a proof that record-to-record interaction is solved.
- Not a claim of lossless retention, free-generation correctness, privacy
  erasure, or regulatory deletion.

## Retention correction

The v1 written rule tested signed loss change. At 1.3B the candidate is below
replay on the official retained probe, so lower NLL can be farther from replay.
The v2 protocol therefore uses absolute replay distance and reports signed offset
separately. The v1 decision remains unchanged; the correction is prospective.

## Required v2 result table

Report, separately for each checkpoint, order, stage, and retained probe:

1. signed target residual;
2. unsigned target error;
3. signed retained offset from replay;
4. absolute retained distance and candidate-minus-baseline distance delta;
5. per-episode deltas and quantiles;
6. token rows, resident cache bytes, edit forward count and latency.
