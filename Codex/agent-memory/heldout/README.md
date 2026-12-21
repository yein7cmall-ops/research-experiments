# Independent held-out validation

The final evaluation combines three checks on the pinned corpus. The vocabulary and relation patterns were adapted to the dataset format, so this is exploratory validation on a different corpus. The 800 instances contain 760 distinct question strings. The single-hop and multi-hop slices reuse the same four contexts.

- [Temporal QA](temporal_run/summary.json) compares the earliest graph, the refreshed answer cache and a clean replay. Both refreshed methods matched 590 of 800 released answers. Full and selective paths agreed on all 800 instances.
- [Serial updates and withdrawals](stream_withdrawal.json) checks every hundred updates and at each sequence end, then removes and reinstates the selected relations one by one. The 108,200 withdrawal checks test equivalence with a fresh traversal and absence of the removed serial number. They have no intervention-specific QA labels.
- [Store replay](store_run/summary.json) applies the same Store used for office edits to all 727 nonempty paths. The other 73 questions remain in the QA denominator. The reference excludes paths containing the withdrawn serial and keeps all unrelated source records, including same-value collisions.

See [reproduction commands](../RETRACTION_RUN.md) for these checks. The lexical diagnostic below records whether a ranked line contains an answer string.

This folder contains an independent public validation run on the conflict-resolution subset of MemoryAgentBench. It is separate from LongMemEval-S and was not used to tune the main retriever.

## Data and provenance

- Dataset: `ai-hyz/MemoryAgentBench`
- Dataset commit: `7ea066982b140a19337e17e60d45d4076e042faf`
- Data file: `Conflict_Resolution-00000-of-00001.parquet`
- Data SHA-256: `24d5c3f09ce0ce15625cb9f8a98f44f0d864ca6c94d7b4ad04eb697ca3a5ff45`
- Official code snapshot: `HUST-AI-HYZ/MemoryAgentBench` commit `538026089d1a8a8eff05121d0db89b388f360eba`
- Official task: FactConsolidation, where newer serial-numbered facts supersede conflicting older facts

The file contains eight 100-question slices at 6k, 32k, 64k, and 262k context lengths for single-hop and multi-hop conflict resolution. The implementation uses all 800 questions. It does not use answers during ranking.

## Metric

`answer_line@k` reports whether at least one of the top-k BM25-ranked context lines contains a normalized released answer string. It measures evidence coverage after retrieval. Multi-hop questions can require several facts and are expected to be undercounted by a one-line evidence metric.

The [author-supplied FactConsolidation scorer](../literature/factconsolidation/summary.json) evaluates answers with `substring_exact_match` after post-processing. Applied locally to the frozen predictions, it scores the earliest graph at 121/800 and both refreshed variants at 590/800. Our separate normalized exact-match check scores 119/800 and 590/800 respectively. These are task-level results for a rule-based solver. LongMemEval uses a different evaluation protocol.

## Reproduce

```powershell
$p = 'C:\Program Files\Tencent\Marvis\MarvisAgent\1.60.3600.846\runtime\python311\python.exe'
$env:PYTHONPATH = (Resolve-Path '.\work\heldout\pydeps').Path
& $p -B .\outputs\agent_memory_experiment\heldout\memoryagentbench_bm25.py `
  --data .\work\heldout\conflict.parquet `
  --output .\outputs\agent_memory_experiment\heldout\bm25_run
```

The released answers are used only after ranking to compute the coverage metric. The run produces a summary, per-question JSON, and CSV.

References:

- [MemoryAgentBench repository](https://github.com/HUST-AI-HYZ/MemoryAgentBench)
- [Pinned dataset](https://huggingface.co/datasets/ai-hyz/MemoryAgentBench/tree/7ea066982b140a19337e17e60d45d4076e042faf)
