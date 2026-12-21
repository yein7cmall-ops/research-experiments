"""Post-hoc audit for the revealed v1 transfer data.

This does not alter the v1 decision.  It computes the replay-distance metric
that is locked prospectively in v2, plus per-episode/direction/probe deltas so
pooled cancellations cannot hide regressions.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


BASE = "rank32_every64"
CAND = "rebased_0.060"


def bootstrap(values, seed=192481, draws=20000):
    values = np.asarray(values, dtype=np.float64)
    rng = np.random.default_rng(seed)
    ix = rng.integers(0, len(values), size=(draws, len(values)))
    means = values[ix].mean(axis=1)
    return [float(x) for x in np.quantile(means, [0.025, 0.975])]


def probe_distance(row, name):
    ref = row["reference"][name]
    out = row["methods"][CAND if name == "candidate" else BASE][name]
    return abs(float(out) - float(ref))


def one_probe(probe, key):
    ref = float(probe["reference"][key])
    b = float(probe["methods"][BASE][key])
    c = float(probe["methods"][CAND][key])
    # Positive means the candidate moved farther from exact replay.
    return {"signed_baseline": b - ref, "signed_candidate": c - ref,
            "distance_baseline": abs(b - ref), "distance_candidate": abs(c - ref),
            "distance_delta": abs(c - ref) - abs(b - ref),
            "signed_delta": c - b}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("raw", type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    rows = [json.loads(x) for x in args.raw.read_text(encoding="utf-8").splitlines()]
    assert [x["episode"] for x in rows] == list(range(40, 80))
    records = []
    for ep in rows:
        for direction, path in ep["paths"].items():
            for stage, probe in enumerate(path["probes"], 1):
                assert probe["when"] == "after_gap" and probe["deletions_done"] == stage
                for probe_name in ("retained_loss", "additional_retained_loss"):
                    if probe_name == "retained_loss":
                        x = one_probe(probe, probe_name)
                        records.append({"episode": ep["episode"], "direction": direction,
                                        "stage": stage, "probe": "official", **x})
                    else:
                        for j in range(4):
                            x = one_probe({
                                "reference": {probe_name: probe["reference"][probe_name][j]},
                                "methods": {BASE: {probe_name: probe["methods"][BASE][probe_name][j]},
                                            CAND: {probe_name: probe["methods"][CAND][probe_name][j]}},
                            }, probe_name)
                            records.append({"episode": ep["episode"], "direction": direction,
                                            "stage": stage, "probe": f"extra_{j}", **x})
    final = [x for x in records if x["stage"] == 4]
    def summary(items):
        vals = np.array([x["distance_delta"] for x in items], dtype=np.float64)
        return {"n": int(len(vals)), "mean": float(vals.mean()),
                "median": float(np.median(vals)), "q05": float(np.quantile(vals, .05)),
                "q95": float(np.quantile(vals, .95)), "ci95_mean": bootstrap(vals)}
    by_probe = {pname: summary([x for x in final if x["probe"] == pname])
                for pname in ["official", "extra_0", "extra_1", "extra_2", "extra_3"]}
    by_direction = {d: summary([x for x in final if x["direction"] == d]) for d in ("forward", "reverse")}
    by_episode = {str(e): summary([x for x in final if x["episode"] == e]) for e in range(40, 80)}
    signed = {"official": summary([x for x in final if x["probe"] == "official"])}
    target = []
    for ep in rows:
        for direction, path in ep["paths"].items():
            p4 = path["probes"][3]
            ref, b, c = p4["reference"]["target_loss"], p4["methods"][BASE]["target_loss"], p4["methods"][CAND]["target_loss"]
            target.append({"episode": ep["episode"], "direction": direction,
                           "baseline_abs": float(np.mean(np.abs(np.asarray(b)-ref))),
                           "candidate_abs": float(np.mean(np.abs(np.asarray(c)-ref)))})
    target_delta = np.array([x["candidate_abs"]-x["baseline_abs"] for x in target])
    result = {"source_sha256": hashlib.sha256(args.raw.read_bytes()).hexdigest(),
              "episodes": len(rows), "stage": 4, "replay_distance": by_probe,
              "direction": by_direction, "per_episode": by_episode,
              "target_abs_error_delta": {"mean": float(target_delta.mean()),
                  "median": float(np.median(target_delta)), "q05": float(np.quantile(target_delta,.05)),
                  "q95": float(np.quantile(target_delta,.95)), "ci95_mean": bootstrap(target_delta)},
              "target_regressions": int((target_delta > 0).sum()), "target_n": int(len(target))}
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"official": by_probe["official"], "extra_mean":
                      float(np.mean([by_probe[f"extra_{j}"]["mean"] for j in range(4)])),
                      "target_abs_error": result["target_abs_error_delta"]}, indent=2))


if __name__ == "__main__":
    main()
