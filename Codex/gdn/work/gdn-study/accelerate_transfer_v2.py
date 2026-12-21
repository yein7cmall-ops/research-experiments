import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
os.environ.update({
    "PYTHONPATH": os.pathsep.join(str(ROOT / p) for p in ("unwrite-triton37", "unwrite-gdn-env", "unwrite-upstream/unwrite")),
    "CUDA_HOME": str(ROOT / "unwrite-triton37/triton/backends/nvidia"),
    "CC": str(ROOT / "unwrite-triton37/triton/runtime/tcc/tcc.exe"),
    "TRITON_CACHE_DIR": str(ROOT / "gdn-triton-cache37"),
    "TRITON_HOME": str(ROOT / "gdn-triton-home37"),
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
})
sys.path[:0] = [str(ROOT), *os.environ["PYTHONPATH"].split(os.pathsep)]

import argparse
import hashlib
import json
import math
import time
import torch
import gdn_sequential_sota as study

MANIFEST = HERE / "tofu-transfer-v2-manifest.json"
EXPECTED = "66fbdef29c89b43c3cb79bbee22e57652930fc4ee502b30300a85e4e840863fa"
METHODS = {"rank32_every64": 0.0, "rebased_0.060": 0.06, "propagation": 0.0}


def compare(old, new):
    assert old["episode"] == new["episode"]
    errors = []
    for direction in ("forward", "reverse"):
        a, b = old["paths"][direction], new["paths"][direction]
        assert len(a["probes"]) == len(b["probes"]) == 4
        for method in METHODS:
            for key in ("write_forward_token_rows", "peak_dense_cache_bytes"):
                assert a["costs"][method][key] == b["costs"][method][key], (direction, method, key)
        for stage, (x, y) in enumerate(zip(a["probes"], b["probes"], strict=True), 1):
            for key in ("deletions_done", "deleted", "when"):
                left, right = x[key], y[key]
                if key == "deleted":
                    left, right = tuple(left), tuple(right)
                assert left == right, (direction, stage, key, left, right)
            for u, v in [(x["reference"], y["reference"]), (x["no_edit"], y["no_edit"]),
                         *[(x["methods"][m], y["methods"][m]) for m in METHODS]]:
                left = [*u["target_loss"], u["retained_loss"], *u["additional_retained_loss"]]
                right = [*v["target_loss"], v["retained_loss"], *v["additional_retained_loss"]]
                assert len(left) == len(right) == 9 and all(map(math.isfinite, (*left, *right))), (direction, stage)
                errors.extend(abs(i - j) for i, j in zip(left, right, strict=True))
    return {"max_nll_error": max(errors), "compared_values": len(errors),
            "budget_equal": True, "passed": max(errors) <= 1e-6}


def load_rows(paths, manifest_sha256):
    rows = [json.loads(line) for path in paths for line in path.read_text(encoding="utf-8").splitlines()]
    assert len({r["episode"] for r in rows}) == len(rows), "Duplicate completed episodes"
    for row in rows:
        recorded = row.get("manifest_sha256")
        assert recorded in (None, manifest_sha256), "Existing row has a different manifest provenance"
        row.setdefault("manifest_sha256", manifest_sha256)
    return sorted(rows, key=lambda r: r["episode"])


@torch.inference_mode()
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", choices=("13b", "gla340m"), required=True)
    p.add_argument("--audit-only", action="store_true")
    p.add_argument("--micro", action="store_true")
    a = p.parse_args()
    assert hashlib.sha256(MANIFEST.read_bytes()).hexdigest() == EXPECTED
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    plans = [r for r in manifest["episodes"] if r["split"] == "test"]
    expected_test_count = int(manifest["test"])
    assert len(plans) == expected_test_count
    assert len({r["episode"] for r in plans}) == expected_test_count
    assert all(r["split"] == "test" for r in plans)
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    study.BatchedTracker.mixed_projection = True
    model_dir = "gdn13b-930ed6a" if a.model == "13b" else "gla340m-c59b1ec"
    engine = study.Model(ROOT / model_dir)
    prop = study.Propagator(row=0)
    forget, retain = [study.read_records(HERE / "tofu" / manifest[f"{n}_file"], manifest[f"{n}_sha256"])
                      for n in ("forget", "retain")]
    if a.micro:
        case = study.build_episode(engine.tok, plans[0], forget, retain, 4, 512)
        runner = study.WriteRunner(engine.model)
        slow = study.PropagationTracker(runner, prop)
        slow.write(case["prefix"])
        pool = torch.cuda.graph_pool_handle()
        for count in range(1, 5):
            slow.write_target(count - 1, case["target_tokens"][count - 1][:8])
            fast = study.PropagationTracker(study.WriteRunner(engine.model), prop)
            study.fork_tracker(slow, fast)
            tokens = case["between"][count - 1][:16]
            torch.cuda.synchronize()
            t = time.perf_counter()
            graph = study.PropagationGraph(engine.model, prop, fast.cache, list(fast.saved_differences.values()), pool)
            torch.cuda.synchronize()
            capture = time.perf_counter() - t
            t = time.perf_counter()
            fast.cache = graph.run(tokens, fast.cache, list(fast.saved_differences.values()))
            torch.cuda.synchronize()
            seconds = time.perf_counter() - t
            t = time.perf_counter()
            slow.write(tokens)
            torch.cuda.synchronize()
            old_seconds = time.perf_counter() - t
            err = max(float((x - y).abs().max()) for x, y in zip(study.leaves(slow.cache), study.leaves(fast.cache), strict=True))
            diff_err = max(float((x - y).abs().max()) for key in slow.saved_differences
                           for x, y in zip(slow.saved_differences[key], fast.saved_differences[key], strict=True))
            offsets = [(x._seen_tokens, y._seen_tokens) for x, y in zip(slow.cache.layers, fast.cache.layers, strict=True)]
            assert all(x == y for x, y in offsets)
            print(json.dumps({"count": count, "capture_seconds": capture, "graph_seconds": seconds,
                              "original_seconds": old_seconds, "max_cache_error": err,
                              "max_difference_error": diff_err, "offsets_equal": True,
                              "allocated_gb": torch.cuda.memory_allocated() / 1e9}), flush=True)
            assert err <= 1e-6 and diff_err <= 1e-6
            del graph, fast
            torch.cuda.empty_cache()
        return
    study.PropagationTracker.graphs = {}
    study.PropagationTracker.graph_pool = torch.cuda.graph_pool_handle()
    existing_paths = sorted(HERE.glob(f"tofu-transfer-v2-{a.model}*.jsonl"))
    existing_paths = [f for f in existing_paths if "graph-audit" not in f.name]
    completed = load_rows(existing_paths, EXPECTED)
    old_by_id = {r["episode"]: r for r in completed}
    audit_id = min(old_by_id) if old_by_id else plans[0]["episode"]
    plan = next(r for r in plans if r["episode"] == audit_id)
    t = time.perf_counter()
    fast = study.eval_context(engine, plan, forget, retain, METHODS, manifest["seed"] * 1000 + audit_id,
                              True, False, True, prop)
    fast["manifest_sha256"] = EXPECTED
    fast["manifest_seed"] = manifest["seed"]
    seconds = time.perf_counter() - t
    if old_by_id:
        original = old_by_id[audit_id]
    else:
        study.PropagationTracker.graphs = None
        t = time.perf_counter()
        original = study.eval_context(engine, plan, forget, retain, METHODS, manifest["seed"] * 1000 + audit_id,
                                      True, False, True, prop)
        original["manifest_sha256"] = EXPECTED
        original["manifest_seed"] = manifest["seed"]
        original_seconds = time.perf_counter() - t
        study.PropagationTracker.graphs = {}
        print(f"Original {a.model} audit context {audit_id}: {original_seconds:.1f}s", flush=True)
    audit = compare(original, fast)
    audit.update(model=a.model, episode=audit_id, fast_seconds=seconds,
                 implementation_sha256=hashlib.sha256((ROOT / "gdn_sequential_sota.py").read_bytes()).hexdigest(),
                 input_shard_sha256={f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in existing_paths},
                 peak_gpu_bytes=torch.cuda.max_memory_allocated())
    (HERE / f"graph-audit-{a.model}.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(audit), flush=True)
    assert audit["passed"], "Numerical equivalence audit failed; no continuation permitted"
    if a.audit_only:
        return
    if not old_by_id:
        completed.append(fast)
    remaining = [r for r in plans if r["episode"] not in {row["episode"] for row in completed}]
    raw_path = HERE / f"tofu-transfer-v2-{a.model}-graph-{time.strftime('%H%M%S')}.jsonl"
    with raw_path.open("x", encoding="utf-8") as out:
        if not old_by_id:
            out.write(json.dumps(fast, allow_nan=False) + "\n")
            out.flush()
        for plan in remaining:
            t = time.perf_counter()
            row = study.eval_context(engine, plan, forget, retain, METHODS,
                                     manifest["seed"] * 1000 + plan["episode"], True, False, True, prop)
            row["manifest_sha256"] = EXPECTED
            row["manifest_seed"] = manifest["seed"]
            out.write(json.dumps(row, allow_nan=False) + "\n")
            out.flush()
            completed.append(row)
            print(f"test context {plan['episode']}: {time.perf_counter() - t:.1f}s; {len(completed)}/{len(plans)} complete", flush=True)
    merged = sorted(completed, key=lambda r: r["episode"])
    assert [r["episode"] for r in merged] == [r["episode"] for r in plans]
    final = HERE / f"merged-v2-{a.model}.jsonl"
    with final.open("x", encoding="utf-8") as out:
        for row in merged:
            out.write(json.dumps(row, allow_nan=False) + "\n")
    import summarize_transfer_v2
    summary = ROOT.parent / "outputs" / f"{a.model}_transfer_v2_checked_summary.json"
    assert not summary.exists(), "Refusing to overwrite a previous checked summary"
    sys.argv = ["summarize_transfer_v2", str(final), "--manifest", str(MANIFEST),
                "--model-type", "gdn13b" if a.model == "13b" else "gla340m", "--output", str(summary)]
    summarize_transfer_v2.main()
    print(f"COMPLETE {a.model}: {len(merged)} contexts, merged SHA256 {hashlib.sha256(final.read_bytes()).hexdigest()}", flush=True)


if __name__ == "__main__":
    main()
