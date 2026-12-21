# 1.3B transfer study — paper-grade conclusion and upgrade plan

## Claim that the completed data support

On the pinned `m-a-p/1.3B-100B-GatedDeltaNet-pure` checkpoint (revision `930ed6a…29aa`), the frozen `rebased_0.060` edit improves the same rank-32/every-64 Unwrite protocol over the locally reproduced Unwrite baseline on TOFU episodes 40–79. After four sequential deletions, the pooled residual is 1.2207% versus 1.8398% (−0.6191 percentage points; paired context-bootstrap 95% CI −0.6742 to −0.5714), and unsigned target deviation falls 1.8447%→1.2870%. Forward and reverse deletion orders both improve. Write token rows and resident tracked bytes match.

This is a **cross-checkpoint transfer result**, not proof of scale-only generalization, new-data generalization, best-in-class 1.3B performance, or record-interaction repair. The published 1.0% Propagation result is a separate comparator and was not rerun.

## Mandatory caveat

The v1 retention gate used signed edited-minus-baseline NLL. At 1.3B the candidate is below replay on the official retained probe, so lower loss is not equivalent to smaller replay distance. v1 passes its written rule; it does not establish lossless retention. The supplied post-hoc replay-distance check found an exploratory increase of about 0.00088 nats/token on that probe.

## Why this can be a paper contribution

The defensible contribution is not “a universal SOTA eraser.” It is a small, interpretable, zero-forward **sequential retraction correction** that transfers across two GDN checkpoints under identical online tracking budget, plus a falsification of its original retention criterion and a prospective corrected protocol. The interaction study supplies a separate mechanism result: a same-budget dot feature detects a weak partner-specific subspace signal, while an explicit joint shadow is a positive control, but neither proves four-delete interaction repair.

## Required v2 evidence before a stronger claim

1. Freeze the v2 lock before outcomes: replay-distance noninferiority; signed replay offset reported separately.
2. Use genuinely new held-out contexts or Needle Table 24(b), never episodes 40–79.
3. Add a local Propagation implementation and report it as the strongest same-model comparator.
4. Add at least one new checkpoint (GLA-340M preferred) and retain the pinned 1.3B checkpoint.
5. Pre-register the expected relative fourth-step reduction interval, unsigned-error direction, and both replay-distance retention gates.
6. Report the 24 unused `attn.D` keys in both loads as an implementation compatibility note; baseline reproduction is the validation, not silently ignoring the mismatch.
7. Include exact commit, checkpoint revision, shard hashes, manifest hash, raw-output hash, complete stage/order tables, cluster bootstrap definition, and a ZIP reproduction script.

## Suggested paper structure

- Problem: sequential deletion from recurrent linear-attention state without post-edit replay.
- Method: recurrent delta rebase; derive why the first deletion is unchanged and later edits receive a frozen schedule multiplier; state explicitly that this is not an interaction model.
- Protocol: four deletions, retained gaps, rank/interval, no edit-time forward, pooled answer-NLL residual and replay-distance retention.
- Results: 340M and 1.3B transfer table; direction and stage breakdown; cost table; Propagation comparator only when locally rerun.
- Mechanistic controls: exact CPU counterexample, pairwise dot-feature holdout, joint-shadow positive control.
- Limitations and erratum: signed retention criterion failure; no privacy/free-generation claim; no scale-only or universal SOTA claim.
- Reproducibility: immutable lock, hashes, environment, scripts, raw per-episode records.
