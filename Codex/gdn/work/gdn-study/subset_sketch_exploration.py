"""Exploratory synthetic follow-up: can four joint shadow states cover more requests?"""
from itertools import combinations
import json

import numpy as np

N, D = 8, 16
PAIRS = tuple(combinations(range(N), 2))
REQUESTS = {k: tuple(combinations(range(N), k)) for k in (3, 5)}
BLOCKS = tuple(combinations(range(N), 4))


def incidence(groups):
    return np.asarray([[set(p) <= set(b) for p in PAIRS] for b in groups], dtype=float)


def choose_blocks(rng):
    x = incidence(BLOCKS)
    remaining = np.arange(len(BLOCKS))
    remaining = rng.permutation(remaining)
    coverage = np.zeros(len(PAIRS))
    chosen = []
    for _ in range(4):
        j = remaining[np.argmax(x[remaining] @ (1 / (1 + coverage) ** 2))]
        chosen.append(BLOCKS[j])
        coverage += x[j]
        remaining = remaining[remaining != j]
    return chosen


def test(seed, rho):
    rng = np.random.default_rng(seed)
    centers = np.eye(D)[np.arange(N) % 3]
    key = rng.normal(0.0, 1 / D**0.5, size=(N, D)) * (1 - rho) ** .5 + rho**.5 * centers
    key /= np.linalg.norm(key, axis=1, keepdims=True)
    values = rng.normal(size=(N, D)) / D**0.5
    blocks = choose_blocks(rng)
    subs = ((), *((i,) for i in range(N)), *PAIRS, *blocks, *REQUESTS[3], *REQUESTS[5])
    present = np.array([[i not in s for i in range(N)] for s in subs])
    state = np.zeros((len(subs), D, D))
    for i, (k, v) in enumerate(zip(key, values)):
        old = state @ k
        beta = 0.15 + 0.85 / (1 + np.exp(-4 * old[:, 0]))
        state += np.einsum("b,bi,j->bij", present[:, i] * beta, v - old, k)
    lookup = dict(zip(subs, state))
    full = lookup[()]
    singles = np.array([lookup[(i,)] - full for i in range(N)])
    def naive(group):
        return full + singles[list(group)].sum(axis=0)
    pair_resid = np.array([lookup[p] - naive(p) for p in PAIRS])
    sketches = np.array([lookup[b] - naive(b) for b in blocks])
    x = incidence(blocks)
    gram = x @ x.T + np.eye(4)
    fixed = [PAIRS.index((j - 1, j)) for j in (2, 4, 6, 7)]
    errors = {}
    for k, groups in REQUESTS.items():
        y = incidence(groups)
        w = np.linalg.solve(gram, x @ y.T).T
        n = np.array([naive(g) for g in groups])
        expected = np.array([lookup[g] for g in groups])
        scale = np.linalg.norm(expected - full, axis=(1, 2))
        estimates = {
            "independent": n,
            "recency_pairs": n + np.einsum("bp,pij->bij", y[:, fixed], pair_resid[fixed]),
            "subset_sketch": n + np.einsum("bp,pij->bij", w, sketches),
            "all_pairs": n + np.einsum("bp,pij->bij", y, pair_resid),
        }
        errors[k] = {m: float(np.mean(np.linalg.norm(s - expected, axis=(1, 2)) / scale)) for m, s in estimates.items()}
    return errors


if __name__ == "__main__":
    result = {}
    for rho in (0.0, 0.55, 0.9):
        samples = [test(seed, rho) for seed in range(40)]
        result[rho] = {k: {m: round(float(np.mean([r[k][m] for r in samples])), 5)
                            for m in samples[0][k]} for k in (3, 5)}
    print(json.dumps(result, indent=2))
