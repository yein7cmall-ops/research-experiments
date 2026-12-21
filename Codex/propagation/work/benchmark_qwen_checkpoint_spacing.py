"""Measure dense and packed sparse replay on one fixed Qwen maintenance tape."""

import argparse
import hashlib
import json
from pathlib import Path

import torch

from astra_exponent_checkpoint import DirectPlan
from astra_qwen_audit import all_bytes, inspect
from audit_lossless_qwen import REPO, audit, fresh, load_model, snapshot, timed
from optimal_replay_checkpoints import optimal_starts


def begin(model, prefix, segments, starts, packed):
    cache, latest = fresh(model, prefix, "cuda")
    plan = DirectPlan(model, cache, audit) if packed else None
    marks = {}
    for index, tokens in enumerate(segments):
        if index in starts:
            marks[index] = plan.pack() if packed else audit.snapshot_cache(model, cache)
        latest = audit.prefill(model, cache, tokens, "cuda")
    return cache, latest, plan, marks


def delete(model, prefix, segments, starts, target, packed):
    cache, latest, plan, marks = begin(model, prefix, segments, starts, packed)
    size = (
        sum(x.nbytes for x in marks.values()) + plan.addresses.nbytes
        if packed else sum(all_bytes(x) for x in marks.values())
    )
    rewind = max(position for position in starts if position <= target)

    def replay():
        if packed:
            plan.restore(marks[rewind])
        else:
            audit.restore_cache(model, cache, marks[rewind])
        out = latest
        for index in range(rewind, len(segments)):
            if index != target:
                out = audit.prefill(model, cache, segments[index], "cuda")
        return out

    out, milliseconds = timed("cuda", replay)
    return snapshot(model, cache, out), size, milliseconds


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(2)
    corpus = REPO / "followup/manifests/qwen_confirmation_20260911.json"
    manifest = json.loads(corpus.read_bytes())
    records = [row["token_ids"] for row in manifest["records"][:8]]
    prefix = records[0]["prefix"]
    segments = [row[part] for row in records for part in ("victim", "short")]
    lengths = [len(tokens) for tokens in segments]
    dense_starts = [0, 4, 8, 12]
    packed_starts = optimal_starts(lengths, len(dense_starts) + 1, required=dense_starts)
    # Reserve the final segment so the end-of-tape logits always come from a
    # retained segment with the same update schedule as the clean rebuild.
    report = {
        "scope": "one Qwen tape constructed from frozen v3 segments",
        "manifest_sha256": hashlib.sha256(corpus.read_bytes()).hexdigest(),
        "dense_starts": dense_starts,
        "packed_starts": packed_starts,
        "segment_lengths": lengths,
        "cases": [],
    }
    model = load_model(args.model, "cuda", tiny=False)
    for target in range(len(segments) - 1):
        cache, out = fresh(model, prefix, "cuda")
        for index, tokens in enumerate(segments):
            if index != target:
                out = audit.prefill(model, cache, tokens, "cuda")
        omitted = snapshot(model, cache, out)
        del cache, out
        cases = {}
        options = [(False, dense_starts), (True, packed_starts)]
        if target % 2:
            options.reverse()
        for packed, starts in options:
            state, size, ms = delete(model, prefix, segments, starts, target, packed)
            last = max(position for position in starts if position <= target)
            cases["packed" if packed else "dense"] = {
                "payload_bytes": size,
                "replay_tokens": sum(lengths[last:]) - lengths[target],
                "replay_ms": ms,
                "exact_audit": inspect(omitted, state),
            }
        assert cases["packed"]["payload_bytes"] <= cases["dense"]["payload_bytes"]
        assert cases["packed"]["replay_tokens"] <= cases["dense"]["replay_tokens"]
        report["cases"].append({"target_index": target, **cases})
        print(target, cases["dense"]["replay_ms"], cases["packed"]["replay_ms"], flush=True)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        audit._atomic_write(args.output, report)
    report["verified"] = True
    audit._atomic_write(args.output, report)


if __name__ == "__main__":
    main()
