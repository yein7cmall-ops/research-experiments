"""Measure the first save and restore in a fresh process with an empty Triton cache."""

import argparse
import json
import os
import tempfile
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="astra-jit-") as tmp:
        os.environ["TRITON_CACHE_DIR"] = tmp
        import torch
        from astra_qwen_audit import REPO, audit, fresh, same_bits, measured
        from astra_exponent_checkpoint import DirectPlan
        from audit_lossless_qwen import load_model

        torch.set_num_threads(2)
        torch.manual_seed(260906872)
        model = load_model(args.model, "cuda", tiny=False)
        records = json.loads((REPO / "followup/manifests/qwen_confirmation_20260911.json").read_bytes())["records"]
        with torch.inference_mode():
            cache, _ = fresh(model, records[0]["token_ids"]["prefix"], "cuda")
            dense, dense_ms, dense_mem = measured(lambda: audit.snapshot_cache(model, cache))
            plan, plan_ms, plan_mem = measured(lambda: DirectPlan(model, cache, audit))
            frame, save_ms, save_mem = measured(plan.pack)
            for layer in plan.layers:
                layer.conv_states.zero_()
                layer.recurrent_states.zero_()
            _, restore_ms, restore_mem = measured(lambda: plan.restore(frame))
            assert same_bits(dense, audit.snapshot_cache(model, cache))
            _, dense_restore_ms, dense_restore_mem = measured(lambda: audit.restore_cache(model, cache, dense))
        report = {
            "fresh_process": True, "fresh_triton_disk_cache": True, "prefix_index": 0,
            "checkpoint_bits_equal_after_poisoning": True, "model_load_and_prefix_excluded": True,
            "phase_ms": dict(dense_save=dense_ms, dense_restore=dense_restore_ms, gpu_plan=plan_ms,
                             gpu_first_save=save_ms, gpu_first_restore=restore_ms),
            "torch_allocator_bytes": dict(dense_save=dense_mem, dense_restore=dense_restore_mem,
                                          gpu_plan=plan_mem, gpu_first_save=save_mem,
                                          gpu_first_restore=restore_mem),
        }
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
