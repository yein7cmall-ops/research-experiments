"""Exact request-geometry diagnostic; no model load or observed losses."""
import argparse
import itertools
import json
from pathlib import Path

import numpy as np


def evaluate(records):
    pairs = list(itertools.combinations(range(8), 2))
    recency = [pairs.index((j - 1, j)) for j in (2, 4, 6, 7)]

    def incidence(subsets):
        return np.asarray([[p[0] in s and p[1] in s for p in pairs] for s in subsets], dtype=float)

    out = {}
    for k in (3, 5):
        q = incidence(itertools.combinations(range(8), k))
        recent_projection = np.zeros_like(q)
        recent_projection[:, recency] = q[:, recency]
        energy = np.square(q).sum(axis=1)
        fractions = []
        for r in records:
            x = incidence(r["groups"])
            rank = int(np.linalg.matrix_rank(x))
            projection = q @ x.T @ np.linalg.solve(x @ x.T + np.eye(4), x)
            fractions.append((
                (np.linalg.norm(q @ x.T, axis=1) > 0).mean(),
                (np.square(q - projection).sum(axis=1) / energy).mean(),
                rank,
            ))
        out[k] = {
            "request_count": len(q),
            "recency_activation_fraction": float((np.linalg.norm(recent_projection, axis=1) > 0).mean()),
            "sketch_incidence_activation_fraction": float(np.mean(fractions, axis=0)[0]),
            "recency_unexplained_incidence_energy": float((np.square(q - recent_projection).sum(axis=1) / energy).mean()),
            "sketch_unexplained_incidence_energy": float(np.mean(fractions, axis=0)[1]),
            "sketch_rank_min": min(r[2] for r in fractions),
        }
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("online_raw", type=Path)
    a = parser.parse_args()
    records = [json.loads(x) for x in a.online_raw.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 18
    print(json.dumps(evaluate(records), indent=2))
