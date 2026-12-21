"""Mechanism study only: immediate pair interventions, not Table 24(a).

Freeze features and split before looking at pair outcomes. Exact counterfactuals
are evaluator labels only. Online features use the three existing cache rows.
"""
import argparse
import hashlib
import itertools
import json
import time
from pathlib import Path

import torch

import evaluate_linear_attention_tofu as tofu
from evaluate_linear_attention_step0 import leaves, rebuild
from gdn_bounded_study import Model
from gdn_sequential_sota import BatchedTracker, WriteRunner
from gdn_tofu_screen import read_records
from run_sequential_deletion import build_episode


def features(a, b):
    """Per-head dot features, computed without counterfactual pair labels."""
    ad, bd = a.float(), b.float()
    aa = ad.square().sum(dim=(-2, -1), keepdim=True)
    bb = bd.square().sum(dim=(-2, -1), keepdim=True)
    ab = (ad * bd).sum(dim=(-2, -1), keepdim=True)
    denom = (aa * bb).sqrt().clamp_min(1e-20)
    cosine = (ab / denom).clamp(-1, 1)
    orth = ad - ab / bb.clamp_min(1e-20) * bd
    # 0: fixed scale on B, 1: overlap-dependent scale on B,
    # 2: context-conditioned correction not parallel to B per head.
    return torch.stack((bd, cosine * bd, cosine * orth))


def replay(runner, case, omitted):
    stream = list(case["prefix"])
    for j in range(4):
        if j not in omitted:
            stream.extend(case["target_tokens"][j])
        stream.extend(case["between"][j])
    stream.extend(case["gaps"][0])
    model_input = torch.tensor([stream], device="cuda")
    cache = runner.step(model_input, None).past_key_values
    return [t[0].clone() for t in leaves(cache) if tofu.is_recurrent_state(t)]


def as_list(tensor):
    return tensor.cpu().tolist()


def measure(engine, case, seed):
    runner = WriteRunner(engine.model)
    tracker = BatchedTracker(runner, "cuda", 32, 64, seed)
    tracker.write(case["prefix"])
    for j in range(4):
        tracker.write_target(j, case["target_tokens"][j])
        tracker.write(case["between"][j])
    tracker.write(case["gaps"][0])
    tracker._truncate()
    tracked = [t for t in leaves(tracker.cache) if tofu.is_recurrent_state(t)]
    assert all(t.size(0) == 5 for t in tracked)
    write_rows = runner.token_rows
    evaluator = WriteRunner(engine.model)
    full = replay(evaluator, case, ())
    singles = [replay(evaluator, case, (j,)) for j in range(4)]
    matrix = []
    for a, b in itertools.combinations(range(4), 2):
        joint = replay(evaluator, case, (a, b))
        for i, j in ((a, b), (b, a)):
            gram = torch.zeros((3, 3), device="cuda", dtype=torch.float64)
            cross = torch.zeros((3,), device="cuda", dtype=torch.float64)
            cross_pair = torch.zeros_like(cross)
            cross_wrong = torch.zeros_like(cross)
            gram_wrong = torch.zeros_like(gram)
            norms = torch.zeros(4, device="cuda", dtype=torch.float64)
            wrong_i = min(set(range(4)) - {i, j})
            for h, f, x, y, xy in zip(tracked, full, singles[i], singles[j], joint, strict=True):
                delta_i, delta_j = h[i + 1] - h[0], h[j + 1] - h[0]
                interaction = (xy.double() - x.double() - y.double() + f.double()).flatten()
                residual = (xy.double() - h[i + 1].double() - h[j + 1].double() + h[0].double()).flatten()
                phi = features(delta_i, delta_j).reshape(3, -1).double()
                wrong = features(h[wrong_i + 1] - h[0], delta_j).reshape(3, -1).double()
                gram += phi @ phi.mT
                cross += phi @ interaction
                cross_pair += phi @ residual
                gram_wrong += wrong @ wrong.mT
                cross_wrong += wrong @ interaction
                norms[0] += interaction.square().sum()
                norms[1] += residual.square().sum()
                norms[2] += (xy.double() - f.double()).square().sum()
                # Oracle: remove *any* independent per-head scaling of the B edit.
                dv = delta_j.double()
                iv = interaction.reshape_as(dv)
                power = dv.square().sum(dim=(-2, -1))
                projection = (dv * iv).sum(dim=(-2, -1)).square()
                norms[3] += (projection / power.clamp_min(1e-30)).sum()
            matrix.append(dict(first=i, second=j, wrong_first=wrong_i,
                               gram=as_list(gram), cross=as_list(cross), cross_pair=as_list(cross_pair),
                               gram_wrong=as_list(gram_wrong), cross_wrong=as_list(cross_wrong), norms=as_list(norms)))
    assert runner.token_rows == write_rows
    return {"pairs": matrix, "write_token_rows": write_rows}


@torch.inference_mode()
def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--tofu", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--start", type=int, required=True, choices=(2, 14))
    p.add_argument("--count", type=int, default=12)
    a = p.parse_args()
    assert 0 < a.count <= 12
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    BatchedTracker.mixed_projection = True
    raw = a.manifest.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "b4cb2536d8c921b6c2fe2efee9df8ee6cb3d500560fb234dc8212114c105a504"
    manifest = json.loads(raw)
    plans = [x for x in manifest["episodes"] if x["split"] == "calibration"][a.start:a.start + a.count]
    assert [x["episode"] for x in plans] == list(range(a.start, a.start + a.count))
    forget, retain = [read_records(a.tofu / manifest[f"{n}_file"], manifest[f"{n}_sha256"]) for n in ("forget", "retain")]
    engine = Model(a.model)
    with a.output.open("x", encoding="utf-8") as out:
        for plan in plans:
            t = time.perf_counter()
            case = build_episode(engine.tok, plan, forget, retain, 4, 512)
            result = measure(engine, case, manifest["seed"] * 1000 + plan["episode"])
            out.write(json.dumps({"episode": plan["episode"], **result}, allow_nan=False) + "\n")
            out.flush()
            print(f"pair context {plan['episode']}: {time.perf_counter() - t:.1f}s", flush=True)


if __name__ == "__main__":
    main()
