"""Positive control: preselected pair, both orders, online exact joint shadow.

Three shadows for two covered records (not the singleton tracker's budget).
All counterfactuals are advanced at write time; replay occurs in evaluator only.
"""
import argparse
import hashlib
import json
from pathlib import Path

import torch

import evaluate_linear_attention_tofu as tofu
from evaluate_linear_attention_step0 import leaves, rebuild
from gdn_bounded_study import Model, cat, state_bytes
from gdn_sequential_sota import WriteRunner, losses, probes
from gdn_tofu_screen import read_records
from run_sequential_deletion import Tracker, build_episode


def stream(case, deleted, gaps):
    parts = list(case["prefix"])
    for j in range(4):
        if j not in deleted:
            parts.extend(case["target_tokens"][j])
        parts.extend(case["between"][j])
    for gap in case["gaps"][:gaps]:
        parts.extend(gap)
    return parts


class ExactPair:
    def __init__(self, writer):
        self.runner = writer
        self.rows = {0: None}
        self.omitted = 0

    def write(self, tokens, target_bit=0):
        if target_bit:
            assert not any(k & target_bit for k in self.rows)
            assert len(self.rows) <= 2
            self.rows.update({k | target_bit: c for k, c in self.rows.items()})
        keys = [k for k in self.rows if not k & target_bit]
        if keys:
            old = [self.rows[k] for k in keys]
            assert len(old) == 1 or all(c is not None for c in old)
            batch = self.runner.step(
                torch.tensor([tokens], device="cuda").repeat(len(keys), 1),
                old[0] if len(old) == 1 else cat(old),
            ).past_key_values
            self.rows.update({k: rebuild(batch, lambda t: t[j:j + 1].clone())
                              for j, k in enumerate(keys)})

    def delete(self, target_bit):
        assert target_bit in (1, 2) and not (self.omitted & target_bit)
        self.omitted |= target_bit
        self.rows = {k: v for k, v in self.rows.items() if k & self.omitted == self.omitted}
        assert self.omitted in self.rows

    def state(self):
        return self.rows[self.omitted]


def state_sq(first, second):
    pairs = [(a, b) for a, b in zip(leaves(first), leaves(second), strict=True)
             if tofu.is_recurrent_state(a)]
    return float(sum((a.double() - b.double()).square().sum() for a, b in pairs))


def measure(engine, case, pair):
    common_runner, exact_runner = [WriteRunner(engine.model) for _ in range(2)]
    baseline = Tracker(common_runner, "cuda", None, 64, 0)
    candidate = ExactPair(exact_runner)
    baseline.write(case["prefix"])
    candidate.write(case["prefix"])
    for j in range(4):
        tokens = case["target_tokens"][j]
        if j in pair:
            baseline.write_target(j, tokens)
            candidate.write(tokens, 1 << pair.index(j))
        else:
            baseline.write(tokens)
            candidate.write(tokens)
        baseline.write(case["between"][j])
        candidate.write(case["between"][j])
    baseline.write(case["gaps"][0])
    candidate.write(case["gaps"][0])
    assert len(candidate.rows) == 4
    eval_runner = WriteRunner(engine.model)

    def replay(deleted, gaps):
        ids = torch.tensor([stream(case, deleted, gaps)], device="cuda")
        return eval_runner.step(ids, None).past_key_values

    def segmented_reference(deleted, gaps):
        segments = [case["prefix"]]
        for j in range(4):
            if j not in deleted:
                segments.append(case["target_tokens"][j])
            segments.append(case["between"][j])
        segments.extend(case["gaps"][:gaps])
        cache = None
        for part in segments:
            cache = eval_runner.step(torch.tensor([part], device="cuda"), cache).past_key_values
        return cache

    audit = []
    peak = [state_bytes(baseline.cache), sum(map(state_bytes, candidate.rows.values()))]
    batches = probes(engine, [case["targets"][j] for j in pair] + [case["retained_first"]])
    for order in (pair, pair[::-1]):
        base_writer, joint_writer = [WriteRunner(engine.model) for _ in range(2)]
        base = Tracker(base_writer, "cuda", None, 64, 0)
        base.cache, base.tracked = baseline.cache, baseline.tracked.copy()
        joint = ExactPair(joint_writer)
        joint.rows = candidate.rows.copy()
        for step, j in enumerate(order, 1):
            old_counts = [base_writer.token_rows, joint_writer.token_rows]
            base.delete(j)
            joint.delete(1 << pair.index(j))
            assert old_counts == [base_writer.token_rows, joint_writer.token_rows]
            assert len(joint.rows) == 2 ** (2 - step)
            base.write(case["gaps"][step])
            joint.write(case["gaps"][step])
            gold = replay(order[:step], step + 1)
            full = replay((), step + 1)
            den = state_sq(full, gold)
            assert den > 0
            b, c, g = losses(engine, [base.state(), joint.state(), gold], batches)
            segmented = segmented_reference(order[:step], step + 1)
            audit.append(dict(order=order, step=step, baseline_error=(state_sq(base.state(), gold) / den)**.5,
                              joint_error=(state_sq(joint.state(), gold) / den)**.5,
                              joint_error_vs_segmented=(state_sq(joint.state(), segmented) / den)**.5,
                              segmented_error_vs_contiguous=(state_sq(segmented, gold) / den)**.5,
                              joint_max_probe_difference=max(abs(x-y) for x, y in zip(c, g)),
                              baseline_max_probe_difference=max(abs(x-y) for x, y in zip(b, g)),
                              write_token_rows=[common_runner.token_rows + base_writer.token_rows,
                                                exact_runner.token_rows + joint_writer.token_rows]))
    return {"pair": pair, "peak_cache_bytes": peak, "audit": audit}


@torch.inference_mode()
def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "manifest", "tofu", "output"):
        p.add_argument("--" + key, required=True, type=Path)
    a = p.parse_args()
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    raw = a.manifest.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "b4cb2536d8c921b6c2fe2efee9df8ee6cb3d500560fb234dc8212114c105a504"
    data = json.loads(raw)
    forget, retain = [read_records(a.tofu / data[f"{k}_file"], data[f"{k}_sha256"]) for k in ("forget", "retain")]
    engine = Model(a.model)
    with a.output.open("x", encoding="utf-8") as out:
        for episode, pair in zip(range(26, 30), ((0, 1), (0, 3), (1, 2), (2, 3)), strict=True):
            plan = next(r for r in data["episodes"] if r["episode"] == episode and r["split"] == "calibration")
            case = build_episode(engine.tok, plan, forget, retain, 4, 512)
            result = measure(engine, case, pair)
            out.write(json.dumps({"episode": episode, **result}, allow_nan=False) + "\n")
            out.flush()
            print(f"joint shadow control: context {episode} complete", flush=True)


if __name__ == "__main__":
    main()
