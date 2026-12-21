"""Exploratory GDN screening of four group measurements vs four explicit pairs.

Group states are constructed by replay in this diagnostic. There is no measured
online latency for sketches; all groups are fixed before the requested omission.
"""

import argparse
import itertools
import json
import random
from pathlib import Path

import numpy as np
import torch

from gdn_bounded_study import (
    N, Model, build_checkpoints, checkpoint_replay, recurrent_error,
    make_case, SLOTS,
)
from evaluate_linear_attention_step0 import rebuild

PAIRS = tuple(itertools.combinations(range(N), 2))
GROUPS = tuple(itertools.combinations(range(N), 4))


def incidence(groups):
    return np.asarray([[set(pair) <= set(group) for pair in PAIRS] for group in groups], dtype=float)


def fixed_groups(seed):
    x = incidence(GROUPS)
    remaining = np.random.default_rng(seed).permutation(len(GROUPS))
    coverage = np.zeros(len(PAIRS))
    chosen = []
    for _ in range(4):
        best = remaining[np.argmax(x[remaining] @ (1 / (1 + coverage) ** 2))]
        chosen.append(GROUPS[best])
        coverage += x[best]
        remaining = remaining[remaining != best]
    return chosen


def assemble(base, singles, states, group_weights, request):
    coefficients = [float(i in request) for i in range(N)]
    baseline = 1 - len(request)
    active = []
    for subset, weight in group_weights:
        if weight:
            baseline += (len(subset) - 1) * weight
            for j in subset:
                coefficients[j] -= weight
            active.append((states[subset], weight))
    weighted = [(s, w) for s, w in zip(singles, coefficients) if w] + active
    def combine(factual, *ts):
        result = factual * baseline
        for t, (_, w) in zip(ts, weighted):
            result.add_(t, alpha=w)
        return result
    return rebuild(base, combine, *(s for s, _ in weighted))


def evaluate(engine, index):
    stratum, prologue, lines, _, _, requests, tail_chunks = make_case("test", index)
    prefix, records, tail = engine.encode(prologue), [engine.encode(s) for s in lines], engine.encode("".join(tail_chunks))
    checkpoints, factual, _ = build_checkpoints(engine, prefix, records, tail)
    fixed = fixed_groups(325711 + index)
    recent = [(j - 1, j) for j in SLOTS]
    rng = random.Random(9931 + index)
    random_pairs = [(rng.randrange(j), j) for j in SLOTS]
    by_omission = {}

    def replay(omitted):
        if omitted not in by_omission:
            by_omission[omitted] = checkpoint_replay(engine, checkpoints, records, tail, omitted)[0]
        return by_omission[omitted]

    singles = [replay((i,)) for i in range(N)]
    for b in [*fixed, *recent, *random_pairs]:
        replay(b)
    x = incidence(fixed)
    w = np.linalg.solve(x @ x.T + np.eye(4), x @ incidence(requests).T).T
    results = []
    for delset, coeffs in zip(requests, w):
        gold = replay(delset)
        budgets = {
            "independent": [],
            "recency_pairs": [(p, 1) for p in recent if set(p) <= set(delset)],
            "random_pairs": [(p, 1) for p in random_pairs if set(p) <= set(delset)],
            "subset_sketch": list(zip(fixed, map(float, coeffs))),
        }
        results.append({
            "request": delset,
            "residual": {
                m: recurrent_error(assemble(factual, singles, by_omission, groups, delset), gold, factual)
                for m, groups in budgets.items()
            },
        })
    return {"index": index, "stratum": stratum, "groups": fixed, "results": results}


@torch.inference_mode()
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    torch.backends.cuda.matmul.allow_tf32 = False
    engine = Model(args.model)
    with args.output.open("x", encoding="utf-8") as out:
        for idx in range(1008, 1020):
            out.write(json.dumps(evaluate(engine, idx)) + "\n")
            out.flush()
            print(f"subset-sketch {idx - 1007}/12", flush=True)


if __name__ == "__main__":
    main()
