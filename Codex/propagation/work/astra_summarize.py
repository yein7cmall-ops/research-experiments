"""Summarize paired CUDA checkpoint results and resample whole prefixes."""

import argparse
import json
from pathlib import Path

import numpy as np


def dist(values):
    a = np.asarray(values)
    return {s: float(v) for s, v in zip(("min", "median", "p95", "max"),
                                         np.percentile(a, (0, 50, 95, 100)))}


def summarize_pair(raw, gpu):
    # Rows are independent manifest prefixes. Columns represent suffixes.
    # Within each cell use the median over trial repeats before pooling.
    raw, gpu = np.asarray(raw), np.asarray(gpu)
    ratio = gpu / raw
    means = np.log(ratio).reshape(len(raw), -1).mean(axis=1)
    rng = np.random.default_rng(260906872)
    sample = rng.choice(means, (10000, len(raw)), replace=True)
    interval = np.exp(np.percentile(sample.mean(axis=1), [2.5, 97.5]))
    return {"dense_ms": dist(raw), "gpu_ms": dist(gpu), "paired_gpu_minus_dense_ms": dist(gpu - raw),
            "gpu_faster_pairs": int((gpu < raw).sum()), "pairs": int(raw.size),
            "geometric_mean_gpu_to_dense_ratio": float(np.exp(means.mean())),
            "prefix_cluster_bootstrap_95pct_ratio": interval.tolist()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--write-merged", type=Path)
    args = p.parse_args()
    if args.input.is_dir():
        paths = sorted(args.input.glob("astra_gpu_guarded_[0-9][0-9].json"))
        shards = [json.loads(path.read_bytes()) for path in paths]
        assert shards and all(s.get("verified") for s in shards), "incomplete shard"
        same_fields = ("kernel_implementation", "source_sha256", "manifest_sha256", "model", "device",
                       "torch", "transformers", "triton", "repeat", "phase_repeat", "guarded_same_lineage",
                       "cuda_allocator_trim_before_each_prefix")
        assert all(s[k] == shards[0][k] for s in shards for k in same_fields)
        records = [r for s in shards for r in s["records"]]
        assert [r["prefix_index"] for r in records] == list(range(32))
        assert all([row["suffix"] for row in r["rows"]] == ["short", "long"] for r in records)
        report = dict(shards[0], prefix_start=0, expected_prefixes=32, records=records,
                      shard_sources=[str(path) for path in paths],
                      shard_first_pack_ms=[s["records"][0]["first_pack_for_this_plan_ms_includes_any_JIT"]
                                           for s in shards])
    else:
        report = json.loads(args.input.read_bytes())
    if args.write_merged:
        args.write_merged.write_text(json.dumps(report, indent=2), encoding="utf-8")
    records = report["records"]
    dense = [r["dense_bytes"] for r in records]
    packed = [r["packed_bytes_including_offsets_and_tensor_data"] for r in records]
    result = {
        "source": str(args.input),
        "source_verified": bool(report.get("verified")),
        "prefixes": len(records), "suffix_cases": sum(len(r["rows"]) for r in records),
        "bytewise_arrays_and_flags_equal_vs_dense_and_clean_every_case": all(
            row[k]["all_array_bytes_and_flags_equal"] and row[k]["all_values_finite"] and row[k]["max_abs"] == 0
            for r in records for row in r["rows"] for k in ("dense_vs_clean", "gpu_vs_clean", "gpu_vs_dense")),
        "all_checkpoints_byte_exact_after_poisoning": all(r["checkpoint_bytes_exact"] for r in records),
        "dense_gpu_payload_bytes": dist(dense),
        "packed_gpu_payload_bytes_including_offset_directory": dist(packed),
        "fraction_saved": dist(1 - np.array(packed) / np.array(dense)),
        "shared_device_pointer_table_bytes": dist([r["shared_plan_tensor_bytes"] for r in records]),
        "plan_construction_ms": dist([r["plan_construction_ms"] for r in records]),
        "first_pack_of_each_plan_ms": dist([r["first_pack_for_this_plan_ms_includes_any_JIT"] for r in records]),
        "first_pack_this_process_ms": records[0]["first_pack_for_this_plan_ms_includes_any_JIT"],
        "first_pack_of_each_process_ms": report.get("shard_first_pack_ms", []),
        "allocator_bytes": {},
    }
    for phase in ("save", "restore"):
        series = {}
        for method in ("dense", "gpu"):
            k = phase + "_" + method
            series[method] = [np.median(r["same_boundary_synchronized_ms"][k]) for r in records]
            measurements = [x for r in records for x in r["same_boundary_cuda_allocator_bytes"][k]]
            result["allocator_bytes"][k] = {s: dist([x[s] for x in measurements]) for s in measurements[0]}
        result[phase] = summarize_pair(series["dense"], series["gpu"])
    for condition in ("short", "long", "all"):
        series = {m: [[np.median(row["deletion_ms"][m]) for row in r["rows"]
                       if condition == "all" or row["suffix"] == condition] for r in records]
                  for m in ("dense", "gpu")}
        result["deletion_" + condition] = summarize_pair(series["dense"], series["gpu"])
    for method in ("dense", "gpu"):
        measurements = [x for r in records for row in r["rows"] for x in row["deletion_cuda_allocator_bytes"][method]]
        result["allocator_bytes"]["deletion_" + method] = {
            s: dist([x[s] for x in measurements]) for s in measurements[0]}
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
