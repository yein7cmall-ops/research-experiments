"""Recalculate Unwrite Table 24a and paired quality guards from immutable episode rows."""
import argparse
import json
from pathlib import Path
from statistics import median

import numpy as np


BASE = "rank32_every64"
PAPER = 4.8
RETENTION_MARGIN = 0.001


def episodes(paths):
    rows = [json.loads(line) for f in paths for line in f.read_text(encoding="utf-8").splitlines()]
    ids = [e["episode"] for e in rows]
    assert len(set(ids)) == len(ids), "Repeated episodes in input"
    return rows


def table(rows, direction=None):
    assert rows
    final0 = rows[0]["paths"]["forward"]["probes"][-1]
    methods = list(final0["methods"])
    assert BASE in methods
    out = {}
    for stage in (1, 2, 3, 4):
        store = []
        for episode in rows:
            paths = episode["paths"]
            selected = paths.values() if direction is None else (paths[direction],)
            context = [p for path in selected for p in path["probes"]
                       if p["deletions_done"] == stage and p["when"] == "after_gap"]
            if not context:
                continue
            assert len(context) == (2 if direction is None else 1)
            cur = {}
            for m in methods:
                num, abserr, den = 0.0, 0.0, 0.0
                retained, extra, retained_abs = [], [], []
                for p in context:
                    ref, orig, score = p["reference"], p["no_edit"], p["methods"][m]
                    assert len(p["deleted"]) == stage
                    for j in p["deleted"]:
                        delta = ref["target_loss"][j] - score["target_loss"][j]
                        num += delta
                        abserr += abs(delta)
                        den += ref["target_loss"][j] - orig["target_loss"][j]
                    retained.append(score["retained_loss"])
                    retained_abs.append(abs(score["retained_loss"] - ref["retained_loss"]))
                    extra.extend(score["additional_retained_loss"])
                cur[m] = num, den, abserr, float(np.mean(retained)), float(np.mean(extra)), float(np.mean(retained_abs))
            store.append(cur)
        if not store:
            continue
        assert len(store) == len(rows)
        arrays = {m: np.array([r[m] for r in store]) for m in methods}
        rng = np.random.default_rng(192481)
        idx = rng.integers(0, len(store), (20000, len(store)))
        out[stage] = {}
        base = arrays[BASE]
        base_ratio = 100 * base[:, 0].sum() / base[:, 1].sum()
        base_boot = 100 * base[idx, 0].sum(axis=1) / base[idx, 1].sum(axis=1)
        ci = lambda arr: [float(x) for x in np.quantile(arr, [0.025, 0.975])]
        for m, a in arrays.items():
            total = a.sum(0)
            ratio = float(100.0 * total[0] / total[1])
            scores = 100 * a[idx, 0].sum(axis=1) / a[idx, 1].sum(axis=1)
            hold = a[:, 3] - base[:, 3]
            extras = a[:, 4] - base[:, 4]
            out[stage][m] = {
                "signed_residual_pct": ratio,
                "signed_residual_ci95": ci(scores),
                "difference_vs_baseline_pp": ratio - base_ratio,
                "paired_difference_ci95_pp": ci(scores - base_boot),
                "absolute_target_error_pct": float(100.0 * total[2] / total[1]),
                "retained_answer_nll": float(a[:, 3].mean()),
                "retained_answer_nll_diff": float(hold.mean()),
                "retained_answer_nll_diff_ci95": ci(hold[idx].mean(axis=1)),
                "other_four_retained_nll_diff": float(extras.mean()),
                "other_four_retained_nll_diff_ci95": ci(extras[idx].mean(axis=1)),
                "retained_answer_absolute_nll_gap_to_replay": float(a[:, 5].mean()),
            }
    return out


def cost(rows):
    by_path = [p["costs"] for e in rows for p in e["paths"].values()]
    methods = by_path[0]
    return {
        m: {
            "matched_rank_and_interval": [32, 64],
            "identical_token_rows_to_baseline": all(p[m]["write_forward_token_rows"] == p[BASE]["write_forward_token_rows"] for p in by_path),
            "no_more_token_rows_than_baseline": all(p[m]["write_forward_token_rows"] <= p[BASE]["write_forward_token_rows"] for p in by_path),
            "identical_dense_cache_bytes_to_baseline": all(p[m]["peak_dense_cache_bytes"] == p[BASE]["peak_dense_cache_bytes"] for p in by_path),
            "peak_dense_cache_bytes": max(p[m]["peak_dense_cache_bytes"] for p in by_path),
            "median_token_rows": median(p[m]["write_forward_token_rows"] for p in by_path),
            "median_write_ms": median(p[m]["write_seconds"] * 1000 for p in by_path),
            "median_delete_ms": median(t * 1000 for p in by_path for t in p[m]["delete_seconds"]),
        }
        for m in methods
    }


def summarize(rows, confirmatory):
    if confirmatory:
        assert sorted(e["episode"] for e in rows) == list(range(40, 80)), "Need all 40 official test episodes"
    t, c = table(rows), cost(rows)
    b = t[4][BASE]
    gates = {}
    for m, s in t[4].items():
        if m != BASE:
            test = {
                "local_baseline_within_0_3_points_of_public": abs(b["signed_residual_pct"] - PAPER) <= 0.3,
                "point_between_zero_and_published_threshold": 0 <= s["signed_residual_pct"] < PAPER,
                "paired_residual_improves": s["paired_difference_ci95_pp"][1] < 0,
                "no_increase_in_uncancelled_absolute_target_error": s["absolute_target_error_pct"] <= b["absolute_target_error_pct"],
                "official_kept_probe_noninferior": s["retained_answer_nll_diff"] <= 0 and
                    s["retained_answer_nll_diff_ci95"][1] <= RETENTION_MARGIN,
                "extra_kept_probes_noninferior": s["other_four_retained_nll_diff"] <= 0 and
                    s["other_four_retained_nll_diff_ci95"][1] <= RETENTION_MARGIN,
                "matched_tracking_budget": c[m]["no_more_token_rows_than_baseline"] and c[m]["identical_dense_cache_bytes_to_baseline"],
            }
            gates[m] = {"rules": test, "passed": confirmatory and all(test.values())}
    return {"episodes": len(rows), "confirmatory": confirmatory, "after_gap": t, "tracking_and_latency": c, "gate": gates}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("raw", nargs="+", type=Path)
    p.add_argument("--confirmatory", action="store_true")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    report = json.dumps(summarize(episodes(a.raw), a.confirmatory), indent=2, allow_nan=False) + "\n"
    if a.out:
        with a.out.open("x", encoding="utf-8") as output:
            output.write(report)
    print(report, end="")
