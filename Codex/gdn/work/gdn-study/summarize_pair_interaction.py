"""Frozen readout: one fit, one held-out calibration partition, no official test."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def read(path, ids):
    raw = path.read_bytes()
    data = [json.loads(line) for line in raw.splitlines()]
    assert [r["episode"] for r in data] == list(ids)
    assert all({(p["first"], p["second"]) for p in r["pairs"]}
               == {(a, b) for a in range(4) for b in range(4) if a != b}
               and len(r["pairs"]) == 12 for r in data)
    return data, hashlib.sha256(raw).hexdigest()


def assemble(data, key):
    return np.array([[p[key] for p in r["pairs"]] for r in data], dtype=np.float64)


def fit(data, indices):
    g = assemble(data, "gram").sum(axis=(0, 1))[np.ix_(indices, indices)]
    y = assemble(data, "cross").sum(axis=(0, 1))[indices]
    c = np.zeros(3)
    # The tiny fixed regularizer guards rank-deficient feature sets.
    c[indices] = np.linalg.solve(g + np.eye(len(indices)) * np.trace(g) * 1e-8, y)
    return c


def loss(data, coeff, *, wrong=False, state=False):
    assert not (wrong and state)
    g = assemble(data, "gram_wrong" if wrong else "gram")
    cross = assemble(data, "cross_wrong" if wrong else "cross_pair" if state else "cross")
    base = assemble(data, "norms")[..., int(state)]
    return (base - 2 * (cross @ coeff) + (g @ coeff) @ coeff).sum(axis=1)


def ratio(num, den, resamples):
    value = float(num.sum() / den.sum())
    draws = num[resamples].sum(axis=1) / den[resamples].sum(axis=1)
    return {"point": value, "ci95": np.quantile(draws, [0.025, 0.975]).tolist()}


def analyze(train, hold):
    n = assemble(hold, "norms").sum(axis=1)
    idx = np.random.default_rng(20261211).integers(len(hold), size=(20_000, len(hold)))
    fixed, scale, dot = [fit(train, i) for i in ([0], [0, 1], [0, 1, 2])]
    losses = {
        "fixed_scalar": loss(hold, fixed),
        "per_head_dot_scaling": loss(hold, scale),
        "dot_with_direction": loss(hold, dot),
        "dot_with_wrong_partner": loss(hold, dot, wrong=True),
        "oracle_independent_B_head_scales": n[:, 0] - n[:, 3],
    }
    dot_loss = losses["dot_with_direction"]
    return {
        "coefficients": dict(fixed=fixed.tolist(), scale=scale.tolist(), dot=dot.tolist()),
        "interaction_energy_over_deletion_energy": ratio(n[:, 0], n[:, 2], idx),
        "interaction_energy_explained": {k: ratio(n[:, 0] - v, n[:, 0], idx) for k, v in losses.items()},
        "dot_gain_over_fixed": ratio(losses["fixed_scalar"] - dot_loss, n[:, 0], idx),
        "dot_gain_over_scaling": ratio(losses["per_head_dot_scaling"] - dot_loss, n[:, 0], idx),
        "dot_gain_over_wrong_partner": ratio(losses["dot_with_wrong_partner"] - dot_loss, n[:, 0], idx),
        "actual_rank32_pair_state_error_reduction": ratio(n[:, 1] - loss(hold, dot, state=True), n[:, 1], idx),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("training", type=Path)
    p.add_argument("holdout", type=Path)
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    train, train_sha = read(args.training, range(2, 14))
    hold, hold_sha = read(args.holdout, range(14, 26))
    result = json.dumps(dict(train_sha256=train_sha, hold_sha256=hold_sha, **analyze(train, hold)), indent=2, allow_nan=False)
    if args.output:
        with args.output.open("x", encoding="utf-8") as out:
            out.write(result + "\n")
    print(result)
