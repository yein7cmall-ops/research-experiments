"""Compare GPU exponent packing, dense checkpoints and clean Qwen v3 omission."""

import argparse
import hashlib
import json
from pathlib import Path

import torch
import transformers
import astra_exponent_checkpoint as codec

from astra_exponent_checkpoint import DirectPlan
from audit_lossless_qwen import REPO, audit, compact_comparison, fresh, snapshot, timed


def same_bits(a, b):
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(same_bits(a[k], b[k]) for k in a)
    if isinstance(a, torch.Tensor):
        return (a.shape == b.shape and a.dtype == b.dtype and
                torch.equal(a.reshape(-1).view(torch.uint8), b.reshape(-1).view(torch.uint8)))
    return a == b


def all_bytes(tree):
    if isinstance(tree, dict):
        return sum(all_bytes(v) for v in tree.values())
    return tree.nbytes if isinstance(tree, torch.Tensor) else 0


def inspect(a, b):
    result = compact_comparison(a, b)
    result["all_array_bytes_and_flags_equal"] = same_bits(a, b)
    assert (result["all_array_bytes_and_flags_equal"] and result["all_values_finite"]
            and result["max_abs"] == 0 and result["shape_mismatch_count"] == 0)
    assert (result["array_count"], result["flag_count"]) == (65, 82)
    return result


def measured(operation):
    torch.cuda.synchronize()
    before = torch.cuda.memory_allocated()
    reserved = torch.cuda.memory_reserved()
    torch.cuda.reset_peak_memory_stats()
    value, ms = timed("cuda", operation)
    return value, ms, {
        "allocated_before": before,
        "allocated_peak_increase": torch.cuda.max_memory_allocated() - before,
        "allocated_end_delta": torch.cuda.memory_allocated() - before,
        "reserved_peak_increase": torch.cuda.max_memory_reserved() - reserved,
    }


@torch.inference_mode()
def record(model, tok, repeat, phase_repeat, row_id):
    cache, _ = fresh(model, tok["prefix"], "cuda")
    dense = audit.snapshot_cache(model, cache)
    plan, plan_ms = timed("cuda", lambda: DirectPlan(model, cache, audit))
    frame, first_pack_ms = timed("cuda", plan.pack)
    for layer_obj in plan.layers:
        layer_obj.conv_states.zero_()
        layer_obj.recurrent_states.zero_()
    plan.restore(frame)
    assert same_bits(dense, audit.snapshot_cache(model, cache))
    layer = next(iter(dense["linear"].values()))
    rows = []

    stages = {
        "save_dense": lambda: audit.snapshot_cache(model, cache),
        "save_gpu": plan.pack,
        "restore_dense": lambda: audit.restore_cache(model, cache, dense),
        "restore_gpu": lambda: plan.restore(frame),
    }
    times = {k: [] for k in stages}
    allocator = {k: [] for k in stages}
    for k, op in stages.items():
        timed("cuda", op)
    for i in range(phase_repeat):
        keys = list(stages)
        if (i + row_id) % 2:
            keys.reverse()
        for k in keys:
            temporary, ms, alloc = measured(stages[k])
            times[k].append(ms)
            allocator[k].append(alloc)
            del temporary
    for j, suffix in enumerate(("short", "long")):
        reference_cache, _ = fresh(model, tok["prefix"], "cuda")
        out = audit.prefill(model, reference_cache, tok[suffix], "cuda")
        omission = snapshot(model, reference_cache, out)
        del reference_cache, out
        out_states = {}
        end_to_end = {"dense": [], "gpu": []}
        deletion_alloc = {"dense": [], "gpu": []}
        # Each deletion starts after the same full factual sequence. Alternate
        # ordering so drift is not mechanically assigned to the GPU candidate.
        for trial in range(repeat):
            methods = ("gpu", "dense") if (row_id + j + trial) % 2 else ("dense", "gpu")
            for method in methods:
                audit.restore_cache(model, cache, dense)
                audit.prefill(model, cache, tok["victim"], "cuda")
                audit.prefill(model, cache, tok[suffix], "cuda")
                def delete():
                    if method == "dense":
                        audit.restore_cache(model, cache, dense)
                    else:
                        plan.restore(frame)
                    return audit.prefill(model, cache, tok[suffix], "cuda")
                out, ms, alloc = measured(delete)
                end_to_end[method].append(ms)
                deletion_alloc[method].append(alloc)
                candidate = snapshot(model, cache, out)
                assert same_bits(omission, candidate)
                if trial == 0:
                    out_states[method] = candidate
        rows.append({"suffix": suffix, "suffix_tokens": len(tok[suffix]),
                     "dense_vs_clean": inspect(omission, out_states["dense"]),
                     "gpu_vs_clean": inspect(omission, out_states["gpu"]),
                     "gpu_vs_dense": inspect(out_states["gpu"], out_states["dense"]),
                     "deletion_ms": end_to_end, "deletion_cuda_allocator_bytes": deletion_alloc})
    return {
        "prefix_index": row_id,
        "checkpoint_bytes_exact": True,
        "field_format": {k: {"shape": list(v.shape), "dtype": str(v.dtype)} for k, v in layer.items()
                         if isinstance(v, torch.Tensor)},
        "dense_bytes": all_bytes(dense),
        "packed_bytes_including_offsets_and_tensor_data": frame.nbytes,
        "shared_plan_tensor_bytes": plan.addresses.nbytes,
        "plan_construction_ms": plan_ms,
        "first_pack_for_this_plan_ms_includes_any_JIT": first_pack_ms,
        "same_boundary_synchronized_ms": times,
        "same_boundary_cuda_allocator_bytes": allocator,
        "rows": rows,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--limit", type=int)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--phase-repeat", type=int, default=3)
    args = p.parse_args()
    if min(args.repeat, args.phase_repeat) < 1:
        p.error("repetition counts must be positive")
    import triton
    from transformers.models.qwen3_5 import modeling_qwen3_5 as kernels
    from transformers import Qwen3_5ForConditionalGeneration
    for key in ("chunk_gated_delta_rule", "fused_recurrent_gated_delta_rule", "causal_conv1d_fn",
                "causal_conv1d_update", "FusedRMSNormGated"):
        setattr(kernels, key, None)
    kernels.is_fast_path_available = False
    torch.set_num_threads(2)
    torch.manual_seed(260906872)
    model = Qwen3_5ForConditionalGeneration.from_pretrained(
        args.model, dtype=torch.bfloat16, attn_implementation="sdpa",
        low_cpu_mem_usage=True, use_safetensors=True, local_files_only=True,
    ).eval()
    model.model.language_model.to("cuda")
    model.lm_head.to("cuda")
    source = REPO / "followup/manifests/qwen_confirmation_20260911.json"
    if args.start < 0:
        p.error("start must be non-negative")
    records = json.loads(source.read_bytes())["records"][args.start:][:args.limit]
    assert records
    result = {"model": str(args.model), "device": torch.cuda.get_device_name(), "torch": torch.__version__,
              "transformers": transformers.__version__, "triton": triton.__version__, "repeat": args.repeat,
              "phase_repeat": args.phase_repeat,
              "prefix_start": args.start,
              "guarded_same_lineage": True,
              "cuda_allocator_trim_before_each_prefix": True,
              "source_sha256": {name: hashlib.sha256(Path(path).read_bytes()).hexdigest() for name, path in (
                  ("codec", codec.__file__), ("driver", __file__))},
              "kernel_implementation": audit._kernel_implementation(), "text_only_device_placement": True,
              "manifest_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
              "codec_tile_words": 128, "expected_prefixes": len(records), "records": []}
    for i, r in enumerate(records, start=args.start):
        torch.cuda.empty_cache()
        row = record(model, r["token_ids"], args.repeat, args.phase_repeat, i)
        result["records"].append(row)
        audit._atomic_write(args.output, result)
        print(i, row["dense_bytes"], row["packed_bytes_including_offsets_and_tensor_data"], flush=True)
    result["verified"] = True
    audit._atomic_write(args.output, result)


if __name__ == "__main__":
    main()
