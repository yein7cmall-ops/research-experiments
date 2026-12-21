"""Compare packed checkpoint replay with the v3 dense checkpoint and omission."""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import torch

from lossless_qwen_checkpoint import PackedTensor, map_tensors, packed_tensors

ROOT = Path(__file__).resolve().parent
REPO = ROOT / "delta-attention-record-omission"
sys.path.insert(0, str(REPO / "code"))
from gemma_sv import qwen_replay_audit as audit


def timed(device, operation):
    if device == "cuda":
        torch.cuda.synchronize()
    start = time.perf_counter()
    value = operation()
    if device == "cuda":
        torch.cuda.synchronize()
    return value, 1000 * (time.perf_counter() - start)


def fresh(model, prefix, device):
    owner = audit._rope_owner(model)
    if owner is not None:
        owner.rope_deltas = None
    cache = audit._new_cache(model)
    out = audit.prefill(model, cache, prefix, device)
    return cache, out


def snapshot(model, cache, out):
    return audit._state_snapshot(model, cache, out.logits[:, -1])


def compact_comparison(reference, candidate):
    comparison = audit.compare_snapshots(reference, candidate)
    return {key: comparison[key] for key in (
        "all_arrays_exact", "all_flags_equal", "all_values_finite", "max_abs",
        "array_count", "flag_count", "shape_mismatch_count",
    )}


def scenario(model, tokens, suffix, device):
    cache, _ = fresh(model, tokens["prefix"], device)
    dense, save_ms = timed(device, lambda: audit.snapshot_cache(model, cache))
    packed, pack_ms = timed(device, lambda: map_tensors(dense, PackedTensor.pack))
    fields = list(packed_tensors(packed))
    restored, unpack_ms = timed(device, lambda: map_tensors(packed, lambda x: x.unpack(device)))
    tensor_bytes_match = []

    def collect(value, restored_value):
        if isinstance(value, dict):
            for key, child in value.items():
                collect(child, restored_value[key])
        elif isinstance(value, torch.Tensor):
            tensor_bytes_match.append(torch.equal(
                value.reshape(-1).view(torch.uint8),
                restored_value.reshape(-1).view(torch.uint8),
            ))

    collect(dense, restored)
    del restored
    audit.prefill(model, cache, tokens["victim"], device)
    audit.prefill(model, cache, tokens[suffix], device)

    def restore_and_replay(checkpoint):
        audit.restore_cache(model, cache, checkpoint)
        return audit.prefill(model, cache, tokens[suffix], device)

    raw, raw_ms = timed(device, lambda: restore_and_replay(dense))
    raw_state = snapshot(model, cache, raw)
    del cache, raw, dense

    # Recreate the factual state for the second deletion. Both methods enter
    # the same restore, crop and surviving-suffix schedule.
    cache, _ = fresh(model, tokens["prefix"], device)
    audit.prefill(model, cache, tokens["victim"], device)
    audit.prefill(model, cache, tokens[suffix], device)
    edited, edited_ms = timed(device, lambda: restore_and_replay(
        map_tensors(packed, lambda x: x.unpack(device))
    ))
    edited_state = snapshot(model, cache, edited)
    del cache, edited
    omitted, _ = fresh(model, tokens["prefix"], device)
    out = audit.prefill(model, omitted, tokens[suffix], device)
    omitted_state = snapshot(model, omitted, out)
    del omitted, out, _
    repeated, _ = fresh(model, tokens["prefix"], device)
    out = audit.prefill(model, repeated, tokens[suffix], device)
    repeated_state = snapshot(model, repeated, out)
    return {
        "suffix": suffix,
        "suffix_tokens": len(tokens[suffix]),
        "checkpoint_bytes_equal_on_restore": all(tensor_bytes_match),
        "checkpoint_tensor_count": len(fields),
        "dense_payload_bytes": sum(x.raw_bytes for x in fields),
        "packed_payload_bytes_plus_codec_tags": sum(len(x.data) + 1 for x in fields),
        "compressed_tensors": sum(x.codec != "raw" for x in fields),
        "dense_save_ms": save_ms,
        "additional_pack_ms": pack_ms,
        "unpack_ms": unpack_ms,
        "dense_replay_ms": raw_ms,
        "packed_replay_ms": edited_ms,
        "dense_vs_omitted": compact_comparison(omitted_state, raw_state),
        "repeat_vs_omitted": compact_comparison(omitted_state, repeated_state),
        "packed_vs_dense": compact_comparison(raw_state, edited_state),
        "packed_vs_omitted": compact_comparison(omitted_state, edited_state),
    }


def load_model(path, device, tiny):
    from transformers.models.qwen3_5 import modeling_qwen3_5 as kernels

    # The v3 cohort used the Transformers fallback for these four operations.
    # This host also has FLA for the GDN benchmark, so select the fallback
    # explicitly before constructing either test model.
    kernels.chunk_gated_delta_rule = None
    kernels.fused_recurrent_gated_delta_rule = None
    kernels.causal_conv1d_fn = None
    kernels.causal_conv1d_update = None
    kernels.FusedRMSNormGated = None
    kernels.is_fast_path_available = False
    if tiny:
        model, _ = audit._load_tiny_model({"model": {"id": str(path), "revision": None}})
    else:
        from transformers import Qwen3_5ForConditionalGeneration
        model = Qwen3_5ForConditionalGeneration.from_pretrained(
            path, dtype=torch.bfloat16, attn_implementation="sdpa",
            low_cpu_mem_usage=True, use_safetensors=True, local_files_only=True,
        )
    model.eval()
    if tiny or device == "cpu":
        model.to(device)
    else:
        # The manifest contains text only, so the unused vision tower can
        # stay on the host. Both methods use the same GPU language model.
        model.model.language_model.to(device)
        model.lm_head.to(device)
    return model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cuda")
    parser.add_argument("--tiny", action="store_true")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    torch.set_num_threads(2)
    source = REPO / "followup/manifests/qwen_confirmation_20260911.json"
    manifest = json.loads(source.read_bytes())
    torch.manual_seed(260906872)
    import transformers
    model = load_model(args.model, args.device, args.tiny)
    report = {
        "scope": "v3 Qwen matched-schedule audit",
        "manifest_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "model": str(args.model),
        "tiny_random_weights": args.tiny,
        "device": args.device,
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "gpu": torch.cuda.get_device_name() if args.device == "cuda" else None,
        "text_only_device_placement": not args.tiny and args.device == "cuda",
        "cpu_threads": torch.get_num_threads(),
        "expected_evaluations": 2 * len(manifest["records"][:args.limit]),
        "kernel_implementation": audit._kernel_implementation(),
        "rows": [],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for index, item in enumerate(manifest["records"][:args.limit]):
        for suffix in ("short", "long"):
            row = scenario(model, item["token_ids"], suffix, args.device)
            report["rows"].append({"record_index": index, **row})
            audit._atomic_write(args.output, report)
            print(index, suffix, row["packed_vs_omitted"], flush=True)
    for row in report["rows"]:
        assert row["checkpoint_bytes_equal_on_restore"]
        for name in ("dense_vs_omitted", "repeat_vs_omitted", "packed_vs_dense", "packed_vs_omitted"):
            facts = row[name]
            assert facts["all_arrays_exact"] and facts["all_flags_equal"]
            assert facts["all_values_finite"] and facts["max_abs"] == 0
            assert facts["shape_mismatch_count"] == 0
            if not args.tiny:
                assert facts["array_count"] == 65 and facts["flag_count"] == 82
    assert len(report["rows"]) == report["expected_evaluations"]
    report["verified"] = True
    audit._atomic_write(args.output, report)


if __name__ == "__main__":
    main()
