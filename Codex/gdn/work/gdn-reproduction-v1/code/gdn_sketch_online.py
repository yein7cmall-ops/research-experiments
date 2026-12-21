"""Online group shadows, evaluated on a second, freshly locked text generator."""

import argparse
import itertools
import json
import random
import time
from pathlib import Path

import numpy as np
import torch

from gdn_bounded_study import (
    N, Model, build_online, build_checkpoints, checkpoint_replay, fast_checkpoint_replay,
    estimate, recurrent_error, row, score, state_bytes, test_rows_against_replay, warm_step,
)
from gdn_sketch_screen import assemble, fixed_groups, incidence
from evaluate_linear_attention_step0 import rebuild

TEMPLATES = (
    ("Donation register\n", "{name} sent the {item} to", "Toronto"),
    ("Purchase journal\n", "{name} ordered the {item} from", "Houston"),
    ("Travel report\n", "{name} photographed the {item} near", "Chicago"),
)
PEOPLE = ("Irene", "Harry", "Henry", "Rachel", "Laura", "Helen", "Simon", "Peter")
ITEMS = ("sculpture", "painting", "notebook", "pendulum", "lantern", "piano", "flute", "necklace")
PLACES = ("Vancouver", "Chicago", "Austin", "Houston", "Montreal", "Oxford", "Cambridge", "Detroit")
BASELINES = ("independent", "recency", "random")


def case(idx):
    rng = random.Random(838104 + idx)
    names, items, values = [rng.sample(seq, N) for seq in (PEOPLE, ITEMS, PLACES)]
    overlap = idx % 3
    if overlap == 1:
        names = [names[i // 4] for i in range(N)]
    elif overlap == 2:
        names = [names[i % 2] for i in range(N)]
        items = [items[i // 2] for i in range(N)]
    header, stem, unrelated = TEMPLATES[(idx // 3) % 3]
    queries = [stem.format(name=n, item=t) for n, t in zip(names, items)]
    records = [f"{q} {v}.\n" for q, v in zip(queries, values)]
    tail = f"The meeting in {unrelated} has ended. No new entries.\n" * (1 if idx < 9 else 6)
    requests = [r for size in (3, 5) for r in rng.sample(list(itertools.combinations(range(N), size)), 2)]
    return header, records, queries, values, tail, requests


def build_groups(engine, prefix, inputs, tail, groups):
    """Keep one extra branch per fixed group, and skip its member records online."""
    torch.cuda.synchronize()
    t0 = time.perf_counter()
    groups = list(groups)
    current = rebuild(warm_step(engine, prefix, None), lambda x: x.repeat(len(groups) + 1, *([1] * (x.ndim - 1))))
    keys = [(), *groups]
    token_rows = prefix.numel()
    for index, ids in enumerate(inputs):
        active = [pos for pos, omitted in enumerate(keys) if index not in omitted]
        idx = torch.tensor(active, device=ids.device, dtype=torch.long)
        working = rebuild(current, lambda t: t.index_select(0, idx))
        updated = warm_step(engine, ids.repeat(len(active), 1), working)
        # The new singleton copies the factual state from before this record.
        current = rebuild(
            current, lambda before, after: torch.cat((before, before[:1])).index_copy_(0, idx, after), updated,
        )
        token_rows += ids.numel() * len(active)
        keys.append((index,))
    current = warm_step(engine, tail.repeat(len(keys), 1), current)
    token_rows += tail.numel() * len(keys)
    torch.cuda.synchronize()
    return current, keys, {
        "write_ms": 1000 * (time.perf_counter() - t0),
        "write_token_rows": token_rows,
        "persistent_cache_bytes": state_bytes(current),
    }


def evaluate(engine, idx):
    header, records, queries, answers, tail_text, requests = case(idx)
    prefix, inputs, tail = engine.encode(header), [engine.encode(s) for s in records], engine.encode(tail_text)
    encoded_answers = [engine.encode(" " + x).tolist()[0] for x in answers]
    assert all(len(v) == 2 for v in encoded_answers) and len({v[0] for v in encoded_answers}) == 1
    space, answer_ids = encoded_answers[0][0], [v[1] for v in encoded_answers]
    prompts = [torch.cat((engine.encode(q), prefix.new_tensor([[space]])), 1) for q in queries]
    groups = fixed_groups(137020 + idx)
    timings, packed = {}, {}
    order = ["sketch", "checkpoint", *BASELINES]
    random.Random(7281 + idx).shuffle(order)
    for method in order:
        if method == "sketch":
            group_cache, group_keys, timings[method] = build_groups(engine, prefix, inputs, tail, groups)
        elif method == "checkpoint":
            checkpoints, factual, c = build_checkpoints(engine, prefix, inputs, tail)
            timings[method] = {
                "write_ms": c["write_seconds"] * 1000,
                "write_token_rows": c["write_token_rows"], "persistent_cache_bytes": c["peak_persistent_cache_bytes"],
            }
        else:
            state, keys, c = build_online(
                engine, prefix, inputs, tail, method, random.Random(68912 + idx), [set() for _ in inputs]
            )
            packed[method] = (state, keys)
            timings[method] = {
                "write_ms": 1000 * c["write_seconds"], "write_token_rows": c["write_token_rows"],
                "persistent_cache_bytes": c["peak_persistent_cache_bytes"],
            }
    oracle = lambda omit: checkpoint_replay(engine, checkpoints, inputs, tail, omit)[0] if omit else factual
    check = test_rows_against_replay(group_cache, group_keys, oracle) if idx % 9 == 0 else None
    group_states = {key: row(group_cache, group_keys.index(key)) for key in groups}
    singles = [row(group_cache, group_keys.index((i,))) for i in range(N)]
    group_base = row(group_cache, 0)
    x = incidence(groups)
    w = np.linalg.solve(x @ x.T + np.eye(4), x @ incidence(requests).T).T
    outcomes = []
    for i, omitted in enumerate(requests):
        ref = oracle(omitted)
        candidate = {}
        edit_ms = {}
        for m in ("sketch", *BASELINES, "checkpoint"):
            torch.cuda.synchronize()
            t0 = time.perf_counter()
            if m == "sketch":
                # Timing covers coefficient application to already resident
                # branch states; group coefficients are small CPU matrices.
                candidate[m] = assemble(group_base, singles, group_states, zip(groups, map(float, w[i])), omitted)
            elif m == "checkpoint":
                candidate[m] = fast_checkpoint_replay(engine, checkpoints, inputs, tail, omitted)
            else:
                candidate[m] = estimate(*packed[m], omitted, m)
            torch.cuda.synchronize()
            edit_ms[m] = 1000 * (time.perf_counter() - t0)
        if recurrent_error(candidate["checkpoint"], ref, factual) >= 5e-3:
            torch.cuda.synchronize()
            t0 = time.perf_counter()
            candidate["checkpoint"] = oracle(omitted)
            torch.cuda.synchronize()
            edit_ms["checkpoint"] = 1000 * (time.perf_counter() - t0)
        retain = [j for j in range(N) if j not in omitted][i % (N - len(omitted))]
        drop = omitted[i % len(omitted)]
        measured = ("sketch", *BASELINES)
        distances = {m: recurrent_error(candidate[m], ref, factual) for m in measured}
        caches = [ref, *(candidate[m] for m in measured)]
        probe_outcomes = {}
        for side, j in (("retained", retain), ("withdrawn", drop)):
            values = score(engine, caches, prompts[j], answer_ids, answer_ids[j])
            probe_outcomes[side] = {
                m: {"kl": kl, "answer_logp": p, "correct": correct}
                for m, (kl, p, correct) in zip(("replay", *measured), values)
            }
        outcomes.append({"omitted": omitted, "state": distances, "probe": probe_outcomes, "edit_ms": edit_ms})
    return {"index": idx, "groups": groups, "shadow_check_max_abs": check, "rows": outcomes, "write_cost": timings}


@torch.inference_mode()
def main():
    args = argparse.ArgumentParser()
    args.add_argument("--model", type=Path, required=True)
    args.add_argument("--output", type=Path, required=True)
    args.add_argument("--count", type=int, default=18)
    args.add_argument("--start", type=int, default=0)
    args.add_argument("--smoke", action="store_true", help="exercise all code paths without exposing metrics")
    a = args.parse_args()
    torch.backends.cuda.matmul.allow_tf32 = False
    engine = Model(a.model)
    if a.smoke:
        result = evaluate(engine, -9)
        print({"smoke": "passed", "max_abs_shadow_error": result["shadow_check_max_abs"]}, flush=True)
        return
    with a.output.open("x", encoding="utf-8") as out:
        for i in range(a.start, a.start + a.count):
            out.write(json.dumps(evaluate(engine, i)) + "\n")
            out.flush()
            print(f"online sketch {i + 1}/{a.start + a.count}", flush=True)


if __name__ == "__main__":
    main()
