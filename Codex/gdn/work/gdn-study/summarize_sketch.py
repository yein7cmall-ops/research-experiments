"""Recompute the locked online-gate and descriptive TOFU transfer summaries."""
import argparse
import json
import math
from pathlib import Path
from statistics import fmean, median

import numpy as np


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def distances(rows):
    methods = rows[0]["state"]
    return {
        "overall": {m: fmean(r["state"][m] for r in rows) for m in methods},
        "by_omission_count": {
            k: {m: fmean(r["state"][m] for r in rows if len(r["omitted"]) == k) for m in methods}
            for k in (3, 5)
        },
    }


def paired(episodes, k=None):
    ds = np.asarray([
        fmean(r["state"]["sketch"] - r["state"]["recency"] for r in e["rows"] if k is None or len(r["omitted"]) == k)
        for e in episodes
    ])
    rng = np.random.default_rng(91321)
    boot = ds[rng.integers(0, len(ds), size=(20000, len(ds)))].mean(axis=1)
    return {
        "sketch_minus_recency": float(ds.mean()),
        "ci95_episode_bootstrap": np.quantile(boot, [0.025, 0.975]).tolist(),
        "episode_wins": int((ds < 0).sum()),
    }


def checked(episodes, start):
    assert [e["index"] for e in episodes] == list(range(start, start + 18))
    assert all(sorted(map(lambda r: len(r["omitted"]), e["rows"])) == [3, 3, 5, 5] for e in episodes)
    rows = [r for e in episodes for r in e["rows"]]
    assert all(math.isfinite(v) and v >= 0 for r in rows for v in r["state"].values())
    return rows


def online(episodes):
    rows = checked(episodes, 0)
    ds = distances(rows)
    p = paired(episodes)
    p["relative_improvement_over_recency"] = -p["sketch_minus_recency"] / ds["overall"]["recency"]
    probes = {
        side: {
            m: {
                "next_token_kl": fmean(r["probe"][side][m]["kl"] for r in rows),
                "mean_answer_nll": -fmean(r["probe"][side][m]["answer_logp"] for r in rows),
                "forced_choice_correct": sum(r["probe"][side][m]["correct"] for r in rows),
            }
            for m in rows[0]["probe"][side]
        }
        for side in ("retained", "withdrawn")
    }
    cost = {
        m: {
            **{k: median(e["write_cost"][m][k] for e in episodes[1:]) for k in e0},
            "edit_ms_median": median(r["edit_ms"][m] for e in episodes[1:] for r in e["rows"]),
        }
        for m, e0 in episodes[0]["write_cost"].items()
    }
    gates = {
        "at_least_5_percent_relative_reduction": p["relative_improvement_over_recency"] >= 0.05,
        "episode_bootstrap_ci_below_zero": p["ci95_episode_bootstrap"][1] < 0,
        "equal_logical_persistent_state_bytes": all(
            e["write_cost"]["sketch"]["persistent_cache_bytes"] == e["write_cost"]["recency"]["persistent_cache_bytes"]
            for e in episodes
        ),
        "no_observed_retained_choice_loss": probes["retained"]["sketch"]["forced_choice_correct"]
        >= probes["retained"]["recency"]["forced_choice_correct"],
    }
    checks = [e["shadow_check_max_abs"] for e in episodes if e["shadow_check_max_abs"] is not None]
    assert len(checks) == 2
    return {
        "episodes": len(episodes), "requests": len(rows),
        "state": ds, "primary_comparison": p, "paired_by_omission_count": {k: paired(episodes, k) for k in (3, 5)},
        "probes": probes, "median_costs": cost, "gate": gates, "gate_passed": all(gates.values()),
        "max_shadow_equivalence_abs": max(checks),
    }


def transfer(episodes):
    rows = checked(episodes, 2000)
    assert len({e["case"] for e in episodes}) == len(episodes)
    return {
        "episodes": len(episodes), "requests": len(rows), "state": distances(rows),
        "absolute_mean_answer_nll_gap_to_replay": {
            side: {m: fmean(abs(r["nll"][side][m] - r["nll"][side]["replay"]) for r in rows) for m in rows[0]["state"]}
            for side in ("retained", "withdrawn")
        },
        "note": "Descriptive adapted TOFU distribution shift; not a reproduction of the sequential Unwrite table.",
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=("online", "transfer"))
    ap.add_argument("raw", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    payload = json.dumps((online if a.kind == "online" else transfer)(read(a.raw)), indent=2, allow_nan=False) + "\n"
    if a.out:
        with a.out.open("x", encoding="utf-8") as out:
            out.write(payload)
    print(payload, end="")
