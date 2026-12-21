"""Audit packed replay across amendments, admissions and successive deletions."""

import argparse
import hashlib
import json
from pathlib import Path

import torch

from audit_lossless_qwen import (
    REPO, audit, compact_comparison, fresh, load_model, snapshot,
)
from astra_exponent_checkpoint import DirectPlan
from astra_qwen_audit import same_bits
from lossless_qwen_checkpoint import PackedTensor, map_tensors


class Timeline:
    def __init__(self, model, device, prefix, codec):
        self.model = model
        self.device = device
        self.prefix = prefix
        self.cache, out = fresh(model, prefix, device)
        self.last_logits = out.logits[:, -1]
        self.plan = DirectPlan(model, self.cache, audit) if codec == "gpu" else None
        self.records = []
        self.boundaries = []

    def append(self, key, tokens):
        if self.plan is None:
            checkpoint = map_tensors(audit.snapshot_cache(self.model, self.cache), PackedTensor.pack)
        else:
            checkpoint = self.plan.pack()
        self.boundaries.append((
            checkpoint,
            self.last_logits.detach().cpu().clone(),
        ))
        out = audit.prefill(self.model, self.cache, tokens, self.device)
        self.last_logits = out.logits[:, -1]
        self.records.append((key, tokens))

    def edit(self, key, replacement=None):
        cut = next(i for i, (name, _) in enumerate(self.records) if name == key)
        surviving = self.records[cut + 1:]
        if replacement is not None:
            surviving.insert(0, (key, replacement))
        packed, self.last_logits = self.boundaries[cut]
        if self.plan is None:
            checkpoint = map_tensors(packed, lambda x: x.unpack(self.device))
            audit.restore_cache(self.model, self.cache, checkpoint)
        else:
            self.plan.restore(packed)
        # Everything after the changed prefix is rebuilt on the edited branch.
        self.records = self.records[:cut]
        self.boundaries = self.boundaries[:cut]
        for name, tokens in surviving:
            self.append(name, tokens)

    def check(self):
        factual_edit = audit._state_snapshot(self.model, self.cache, self.last_logits)
        reference, out = fresh(self.model, self.prefix, self.device)
        for _, tokens in self.records:
            out = audit.prefill(self.model, reference, tokens, self.device)
        fresh_state = snapshot(self.model, reference, out)
        facts = compact_comparison(fresh_state, factual_edit)
        facts["all_array_bytes_and_flags_equal"] = same_bits(fresh_state, factual_edit)
        assert facts["all_array_bytes_and_flags_equal"]
        assert facts["all_arrays_exact"] and facts["all_flags_equal"]
        assert facts["all_values_finite"] and facts["max_abs"] == 0.0
        assert facts["array_count"] == 65 and facts["flag_count"] == 82
        return facts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=4)
    parser.add_argument("--codec", choices=("gpu", "lz4"), default="gpu")
    args = parser.parse_args()
    torch.set_num_threads(2)
    corpus = REPO / "followup/manifests/qwen_confirmation_20260911.json"
    manifest = json.loads(corpus.read_bytes())
    model = load_model(args.model, "cuda", tiny=False)
    report = {
        "manifest_sha256": hashlib.sha256(corpus.read_bytes()).hexdigest(),
        "scope": "Qwen 4B extension; tapes assembled from frozen v3 token segments",
        "codec": args.codec,
        "cases": [],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for i in range(args.limit):
        a, b, c = [x["token_ids"] for x in manifest["records"][3*i:3*i+3]]
        for reverse in (False, True):
            timeline = Timeline(model, "cuda", a["prefix"], args.codec)
            timeline.append("first", a["victim"])
            timeline.append("retained", a["short"])
            timeline.append("second", b["victim"])
            timeline.append("retained_last", b["short"])
            timeline.edit("first", c["victim"])
            steps = {"amendment": timeline.check()}
            first, second = ("second", "first") if reverse else ("first", "second")
            timeline.edit(first)
            steps["first_deletion"] = timeline.check()
            timeline.append("admission", c["short"])
            steps["admission"] = timeline.check()
            timeline.edit(second)
            steps["second_deletion"] = timeline.check()
            report["cases"].append({"tape_index": i, "reverse_order": reverse, "steps": steps})
            print(i, reverse, "all maintenance states exact", flush=True)
            audit._atomic_write(args.output, report)
    report["verified"] = True
    audit._atomic_write(args.output, report)


if __name__ == "__main__":
    main()
