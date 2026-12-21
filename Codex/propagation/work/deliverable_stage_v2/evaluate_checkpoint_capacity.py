"""Account for extra checkpoints under the same recurrent payload budget."""

import argparse
import json
from itertools import accumulate
from pathlib import Path
from statistics import mean

from optimal_replay_checkpoints import optimal_starts, rewind_tokens


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_bytes())
    audit = json.loads(args.audit.read_bytes())
    measured = audit["records"]
    if not measured:
        raise ValueError("Expected measured checkpoint sizes")
    checkpoint_bytes = {r["dense_bytes"] for r in measured}
    if len(checkpoint_bytes) != 1:
        raise ValueError("Expected one common dense layout")
    dense_bytes = checkpoint_bytes.pop()
    worst_packed = max(r["packed_bytes_including_offsets_and_tensor_data"] for r in measured)
    plan = max(r["shared_plan_tensor_bytes"] for r in measured)

    lengths = [
        len(row["token_ids"][part])
        for row in manifest["records"]
        for part in ("prefix", "victim", "short", "long")
    ]
    baseline = list(range(0, len(lengths), 16))
    budget = dense_bytes * len(baseline)
    count = min(len(lengths), (budget - plan) // worst_packed)
    candidate = optimal_starts(lengths, count, required=baseline)
    raw = rewind_tokens(lengths, baseline)
    packed = rewind_tokens(lengths, candidate)
    suffix = list(accumulate(lengths[::-1], initial=0))[::-1][1:]
    assert all(b <= a for a, b in zip(raw, packed, strict=True))
    print(json.dumps({
        "scope": "Token accounting only for a 128-segment workload constructed from v3 Qwen manifest lengths",
        "byte_capacity_assumption": "Worst observed packed checkpoint plus shared plan; actual new workloads must measure their payload",
        "checkpoint_budget_bytes": budget,
        "packed_bytes_upper_bound_at_observed_size": count * worst_packed + plan,
        "baseline_starts": baseline,
        "packed_starts": candidate,
        "target_count": len(lengths),
        "targets_with_fewer_replayed_tokens": sum(b < a for a, b in zip(raw, packed, strict=True)),
        "targets_with_more_replayed_tokens": sum(b > a for a, b in zip(raw, packed, strict=True)),
        "mean_rewind_tokens": {"dense": mean(raw), "packed": mean(packed)},
        "mean_total_replay_tokens": {
            "dense": mean(a + b for a, b in zip(raw, suffix, strict=True)),
            "packed": mean(a + b for a, b in zip(packed, suffix, strict=True)),
        },
    }, indent=2))


if __name__ == "__main__":
    main()
