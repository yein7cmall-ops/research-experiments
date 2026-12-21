"""External, descriptive shift to public TOFU records, using untouched manifest contexts."""
import argparse
import itertools
import json
import random
from pathlib import Path

import numpy as np
import torch

from gdn_bounded_study import (
    Model, build_checkpoints, build_online, checkpoint_replay, estimate, recurrent_error, row,
)
from gdn_sketch_online import build_groups
from gdn_sketch_screen import assemble, fixed_groups, incidence
from gdn_tofu_screen import RECORD, question_nll, read_records

BASELINES = ("independent", "recency", "random")
METHODS = ("sketch", *BASELINES)


def evaluate(engine, case, index, forget, retain):
    all_records = [r for pair in zip(
        [forget[i] for i in case["targets"][:4]], [retain[i] for i in case["between"][:4]],
    ) for r in pair]
    inputs = [engine.encode(RECORD.format(**r)) for r in all_records]
    prefix = engine.encode("".join(RECORD.format(**retain[i]) for i in case["retained_before"]))
    tail = engine.encode("".join(RECORD.format(**retain[i]) for i in case["after"][:20]))[:, :512]
    assert len(all_records) == 8 and tail.numel() == 512
    checkpoints, factual, _ = build_checkpoints(engine, prefix, inputs, tail)
    rng = random.Random(742158 + index)
    requests = [r for k in (3, 5) for r in rng.sample(list(itertools.combinations(range(8), k)), 2)]
    groups = fixed_groups(137020 + index)
    group_cache, keys, cost = build_groups(engine, prefix, inputs, tail, groups)
    group_states = {g: row(group_cache, keys.index(g)) for g in groups}
    singles = [row(group_cache, keys.index((i,))) for i in range(8)]
    baselines = {}
    for m in BASELINES:
        state, ks, c = build_online(engine, prefix, inputs, tail, m, random.Random(68912 + index), [set() for _ in inputs])
        baselines[m] = state, ks
        if m != "independent":
            assert cost["persistent_cache_bytes"] == c["peak_persistent_cache_bytes"]
    x = incidence(groups)
    coeff = np.linalg.solve(x @ x.T + np.eye(4), x @ incidence(requests).T).T
    out = []
    for i, req in enumerate(requests):
        gold = checkpoint_replay(engine, checkpoints, inputs, tail, req)[0]
        alt = [assemble(row(group_cache, 0), singles, group_states, zip(groups, map(float, coeff[i])), req)]
        alt += [estimate(*baselines[m], req, m) for m in BASELINES]
        kept = [j for j in range(8) if j not in req]
        probe = {
            side: dict(zip(("replay", *METHODS), question_nll(engine, [gold, *alt], all_records[j])))
            for side, j in (("retained", kept[i % len(kept)]), ("withdrawn", req[i % len(req)]))
        }
        out.append({"omitted": req, "state": {m: recurrent_error(v, gold, factual) for m, v in zip(METHODS, alt)}, "nll": probe})
    return {"case": case["episode"], "index": index, "groups": groups, "rows": out}


@torch.inference_mode()
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--tofu", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    manifest = json.loads(a.manifest.read_text(encoding="utf-8"))
    forget, retain = [read_records(a.tofu / manifest[f"{n}_file"], manifest[f"{n}_sha256"]) for n in ("forget", "retain")]
    cases = [e for e in manifest["episodes"] if e["split"] == "test"][6:24]
    assert len(cases) == 18
    torch.backends.cuda.matmul.allow_tf32 = False
    engine = Model(a.model)
    with a.output.open("x", encoding="utf-8") as handle:
        for i, case in enumerate(cases):
            result = evaluate(engine, case, 2000 + i, forget, retain)
            handle.write(json.dumps(result) + "\n")
            handle.flush()
            print(f"TOFU transfer {i + 1}/18", flush=True)


if __name__ == "__main__":
    main()
