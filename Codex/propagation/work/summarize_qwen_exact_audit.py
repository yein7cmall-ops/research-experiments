"""Summarize paired GPU checkpoint timings over whole v3 Qwen records."""

import argparse
import json
from pathlib import Path
from random import Random
from statistics import median


def percentile(values, q):
    ordered = sorted(values)
    position = q * (len(ordered) - 1)
    lower = int(position)
    fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[min(lower + 1, len(ordered) - 1)] * fraction


def compare(dense, packed):
    delta = [a - b for a, b in zip(dense, packed, strict=True)]
    rng = Random(260906872)
    bootstrap = [median(rng.choices(delta, k=len(delta))) for _ in range(10000)]
    return {
        "dense_p50_ms": median(dense),
        "packed_p50_ms": median(packed),
        "dense_p95_ms": percentile(dense, .95),
        "packed_p95_ms": percentile(packed, .95),
        "median_paired_improvement_ms": median(delta),
        "paired_improvement_ci95_ms": [percentile(bootstrap, .025), percentile(bootstrap, .975)],
        "records_faster": sum(d > 0 for d in delta),
    }


def summarize(report):
    records = report["records"]
    assert len({r["prefix_index"] for r in records}) == len(records)
    exact = 0
    for record in records:
        assert record["checkpoint_bytes_exact"]
        assert len(record["rows"]) == 2
        assert {row["suffix"] for row in record["rows"]} == {"short", "long"}
        for row in record["rows"]:
            for key in ("dense_vs_clean", "gpu_vs_clean", "gpu_vs_dense"):
                result = row[key]
                assert result["all_array_bytes_and_flags_equal"] and result["all_values_finite"]
                assert result["max_abs"] == 0 and result["shape_mismatch_count"] == 0
                assert (result["array_count"], result["flag_count"]) == (65, 82)
            exact += 1
    sizes = [r["packed_bytes_including_offsets_and_tensor_data"] for r in records]
    storage_reduction = [
        100 * (1 - size / record["dense_bytes"])
        for size, record in zip(sizes, records, strict=True)
    ]
    stages = {}
    for phase in ("save", "restore"):
        stages[phase] = compare(*(
            [median(r["same_boundary_synchronized_ms"][f"{phase}_{m}"]) for r in records]
            for m in ("dense", "gpu")
        ))
    for suffix in ("short", "long"):
        timed = [next(row["deletion_ms"] for row in r["rows"] if row["suffix"] == suffix)
                 for r in records]
        stages[suffix] = compare(*([median(t[m]) for t in timed] for m in ("dense", "gpu")))
    return {
        "manifest_sha256": report["manifest_sha256"],
        "whole_cohort_verified": bool(report.get("verified")) and {
            r["prefix_index"] for r in records
        } == set(range(32)),
        "measured_records": len(records),
        "exact_suffix_evaluations": exact,
        "dense_checkpoint_bytes": sorted({r["dense_bytes"] for r in records}),
        "gpu_plan_bytes": sorted({r["shared_plan_tensor_bytes"] for r in records}),
        "packed_payload_bytes_range": [min(sizes), max(sizes)],
        "storage_reduction_pct": {
            "min": min(storage_reduction),
            "p50": median(storage_reduction),
            "max": max(storage_reduction),
        },
        "timing_statistics": stages,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(json.loads(args.audit.read_bytes())), indent=2))


if __name__ == "__main__":
    main()
