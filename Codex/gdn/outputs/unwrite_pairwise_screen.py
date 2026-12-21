"""Synthetic screening of pairwise multi-deletion corrections (not an LM reproduction).

Uses exact replay of right-multiplicative delta recurrence with optional state-dependent
erase/gain. Pair selection never sees the sampled evaluation deletion sets. Effect-norm
ranking still requires oracle access to all pairs; key cosine and random do not.
"""
from itertools import combinations
import json

import numpy as np


N, D, SPAN = 12, 20, 2
SEEDS, SETS = 8, 24
BUDGET = 18


def replay(omit, keys, values, feedback):
    """Advance one dense state per omitted subset; skip entire designated spans."""
    state = np.zeros((len(omit), D, D))
    for t, (k, v) in enumerate(zip(keys, values)):
        previous = state @ k
        if feedback:
            gate = 0.15 + 0.85 / (1.0 + np.exp(-4.0 * previous[:, 0]))
        else:
            gate = np.full(len(omit), 0.85)
        # S' = S - beta * (S @ k) k^T + beta * v k^T.
        candidate = state + np.einsum("b,bi,j->bij", gate, v - previous, k)
        state = np.where(omit[:, t // SPAN, None, None], state, candidate)
    return state


def evaluate(seed, rho, feedback):
    rng = np.random.default_rng(seed)
    clusters = np.eye(D)[np.arange(N) % 3]
    raw = rho**0.5 * np.repeat(clusters, SPAN, axis=0) + (1 - rho)**0.5 * rng.normal(
        size=(N * SPAN, D)
    ) / D**0.5
    keys = raw / np.linalg.norm(raw, axis=1, keepdims=True)
    values = rng.normal(size=keys.shape) / D**0.5
    pairs = np.array(list(combinations(range(N), 2)))
    # Each deletion size uses a new randomly sampled held-out set without duplicates.
    sampled = {}
    for k in (1, 3, 5, 8):
        possible = np.array(list(combinations(range(N), k)))
        sampled[k] = possible[rng.choice(len(possible), min(len(possible), SETS), replace=False)]
    eval_sets = [tuple(ids) for sets in sampled.values() for ids in sets]
    branches = [()] + [(i,) for i in range(N)] + list(map(tuple, pairs)) + eval_sets
    omit = np.zeros((len(branches), N), dtype=bool)
    for row, subset in zip(omit, branches):
        row[list(subset)] = True
    states = replay(omit, keys, values, feedback)
    base, single = states[0], states[1:1 + N]
    deltas = single - base
    a, b = pairs.T
    interaction = states[1 + N:1 + N + len(pairs)] - single[a] - single[b] + base
    assert np.allclose(base + deltas[a] + deltas[b] + interaction,
                       states[1 + N:1 + N + len(pairs)])
    effects = np.linalg.norm(interaction, axis=(1, 2))
    pair_keys = keys.reshape(N, SPAN, D)
    pair_similarity = np.abs(pair_keys[a] @ pair_keys[b].transpose(0, 2, 1)).max(axis=(1, 2))
    top_effect = np.argsort(-effects)[:BUDGET]
    top_key = np.argsort(-pair_similarity)[:BUDGET]
    random_budgets = [rng.choice(len(pairs), BUDGET, replace=False) for _ in range(8)]
    rows = []
    targets = states[1 + N + len(pairs):]
    for subset, ref in zip(eval_sets, targets):
        use = np.zeros(N, dtype=bool)
        use[list(subset)] = True
        first = base + deltas[use].sum(axis=0)
        valid = use[a] & use[b]
        denom = np.linalg.norm(ref - base)

        def approximation(budget):
            return first + interaction[budget][valid[budget]].sum(axis=0)

        def error(state):
            return float(np.linalg.norm(state - ref) / max(denom, 1e-15))

        # Readout on keys of undiscarded records is closer to retained-memory behavior
        # than matrix drift alone, though still not semantic QA.
        retained_keys = pair_keys[~use].reshape(-1, D)
        after_all = approximation(np.arange(len(pairs)))
        after_key = approximation(top_key)
        base_read = ref @ retained_keys.T
        denom_read = max(np.linalg.norm(base_read), 1e-15)

        def retain_error(state):
            return float(np.linalg.norm((state - ref) @ retained_keys.T) / denom_read)

        rows.append({
            "k": len(subset), "independent": error(first),
            "all_pairs": error(after_all),
            "effect_top18": error(approximation(top_effect)),
            "key_top18": error(after_key),
            "random18": np.mean([error(approximation(ids)) for ids in random_budgets]),
            "retain_independent": retain_error(first),
            "retain_all_pairs": retain_error(after_all),
            "retain_key18": retain_error(after_key),
            "retain_random18": np.mean([retain_error(approximation(ids)) for ids in random_budgets]),
        })
    assert all(row["independent"] < 1e-12 for row in rows if row["k"] == 1)
    return rows


def main():
    output = {
        "records": N, "tokens_per_record": SPAN, "state_dimension": D,
        "fixed_per_stream_pair_budget": BUDGET,
        "possible_pairs": N * (N - 1) // 2,
        "seeds": SEEDS, "random_rankings_per_seed": 8,
        "state_metric": "median ||estimate-exact||F / ||exact-uncorrected||F (per case)",
        "retain_metric": "median ||(estimate-exact) @ retained_keys.T||F / ||exact @ retained_keys.T||F",
        "note": "Budget is a branch/state-count proxy only; no matched online latency or FLOPs.",
        "conditions": {},
    }
    for rho in (0.0, 0.55, 0.9):
        for feedback in (False, True):
            data = [row for seed in range(SEEDS) for row in evaluate(seed, rho, feedback)]
            cond = {}
            for k in (3, 5, 8):
                rows = [row for row in data if row["k"] == k]
                cond[k] = {"n": len(rows)}
                for key in rows[0]:
                    if key != "k":
                        cond[k][key] = round(float(np.median([row[key] for row in rows])), 4)
            output["conditions"][f"rho={rho}; feedback={feedback}"] = cond
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
