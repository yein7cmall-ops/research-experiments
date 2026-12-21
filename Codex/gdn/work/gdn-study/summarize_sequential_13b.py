"""Validate and score the complete, zero-tuning 1.3B transfer experiment."""
import argparse
import hashlib
import json
from pathlib import Path

from sequential_sota_summary import BASE, cost, episodes, table


HERE = Path(__file__).resolve().parent
LOCK = HERE / "sequential-13b-transfer-lock-v1.json"
CAND = "rebased_0.060"
ORDERS = {"forward": [0, 1, 2, 3], "reverse": [3, 2, 1, 0]}


def validate(rows):
    assert [e["episode"] for e in rows] == list(range(40, 80)), "Need all 40 test episodes in order"
    for e in rows:
        assert set(e["paths"]) == set(ORDERS)
        for name, path in e["paths"].items():
            assert len(path["probes"]) == 4 and set(path["costs"]) == {BASE, CAND}
            for stage, p in enumerate(path["probes"], 1):
                assert (p["deletions_done"], p["when"]) == (stage, "after_gap")
                assert p["deleted"] == sorted(ORDERS[name][:stage])
                assert set(p["methods"]) == {BASE, CAND}
            assert all(len(m["delete_seconds"]) == 4 for m in path["costs"].values())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("raw", nargs="+", type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    lock = json.loads(LOCK.read_bytes())
    rows = episodes(args.raw)
    validate(rows)
    t, costs = table(rows), cost(rows)
    # Preserve the context bootstrap in each direction, without pooling.
    directions = {k: table(rows, direction=k) for k in ORDERS}
    paper = lock["public_unwrite_baseline_pct"]
    margin = lock["retention_margin_nats_per_token"]
    b, m = t[4][BASE], t[4][CAND]
    rules = {
        "local_baseline_reproduced": abs(b["signed_residual_pct"] - paper) <= lock["baseline_tolerance_pp"],
        "point_between_zero_and_published_unwrite": 0 <= m["signed_residual_pct"] < paper,
        "paired_residual_improves": m["paired_difference_ci95_pp"][1] < 0,
        "unsigned_error_does_not_increase": m["absolute_target_error_pct"] <= b["absolute_target_error_pct"],
        "original_retained_probe_noninferior": m["retained_answer_nll_diff"] <= 0
            and m["retained_answer_nll_diff_ci95"][1] <= margin,
        "extra_retained_probes_noninferior": m["other_four_retained_nll_diff"] <= 0
            and m["other_four_retained_nll_diff_ci95"][1] <= margin,
        "matched_tracking_budget": costs[CAND]["identical_dense_cache_bytes_to_baseline"]
            and costs[CAND]["identical_token_rows_to_baseline"],
    }
    payload = dict(
        lock=lock, lock_sha256=hashlib.sha256(LOCK.read_bytes()).hexdigest(),
        raw_sha256={f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in args.raw},
        episodes=len(rows), after_gap=t, by_direction=directions, tracking=costs,
        rules=rules, passed=all(rules.values()),
    )
    text = json.dumps(payload, indent=2, allow_nan=False) + "\n"
    with args.output.open("x", encoding="utf-8") as out:
        out.write(text)
    print(json.dumps(dict(stage4=t[4], rules=rules, passed=all(rules.values())), indent=2))


if __name__ == "__main__":
    main()
