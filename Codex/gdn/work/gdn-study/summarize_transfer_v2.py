"""Prospective v2 summary: replay-distance retention + Propagation comparator."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from sequential_sota_summary import BASE, cost, episodes, table

CAND = "rebased_0.060"
PROP = "propagation"
MARGIN = 0.001


def check(rows, expected_ids):
    assert len(rows) == len(expected_ids)
    assert {x["episode"] for x in rows} == set(expected_ids)
    for x in rows:
        assert set(x["paths"]) == {"forward", "reverse"}
        for direction, path in x["paths"].items():
            assert len(path["probes"]) == 4
            assert set(path["costs"]) == {BASE, CAND, PROP}
            for stage, p in enumerate(path["probes"], 1):
                assert p["deletions_done"] == stage and p["when"] == "after_gap"
                assert set(p["methods"]) == {BASE, CAND, PROP}
                expected = list(range(stage)) if direction == "forward" else list(range(4 - stage, 4))
                assert list(p["deleted"]) == expected
                for outcome in (p["reference"], p["no_edit"], *p["methods"].values()):
                    assert len(outcome["target_loss"]) == len(outcome["additional_retained_loss"]) == 4
                    assert all(map(math.isfinite, (*outcome["target_loss"], outcome["retained_loss"],
                                                   *outcome["additional_retained_loss"])))


def bootstrap(values, seed=192481):
    values = np.asarray(values, dtype=np.float64)
    rng = np.random.default_rng(seed)
    ix = rng.integers(len(values), size=(20000, len(values)))
    return [float(v) for v in np.quantile(values[ix].mean(1), [0.025, 0.975])]


def retention(rows, method):
    out = {"official": [], **{f"extra_{i}": [] for i in range(4)}}
    for e in rows:
        context = {name: [] for name in out}
        for path in e["paths"].values():
            p = path["probes"][3]
            for key, index in [("retained_loss", None), *[("additional_retained_loss", i) for i in range(4)]]:
                name = "official" if index is None else f"extra_{index}"
                ref = p["reference"][key] if index is None else p["reference"][key][index]
                base = p["methods"][BASE][key] if index is None else p["methods"][BASE][key][index]
                val = p["methods"][method][key] if index is None else p["methods"][method][key][index]
                context[name].append((abs(val - ref) - abs(base - ref), val - ref))
        for name, values in context.items():
            out[name].append(np.mean(values, axis=0))
    result = {}
    for name, values in out.items():
        d = np.asarray([x[0] for x in values])
        s = np.asarray([x[1] for x in values])
        result[name] = {"distance_delta_mean": float(d.mean()), "distance_delta_ci95": bootstrap(d),
                        "signed_offset_mean": float(s.mean()), "signed_offset_ci95": bootstrap(s)}
    extra = np.mean([[v[0] for v in values] for n, values in out.items() if n.startswith("extra_")], axis=0)
    result["extra_mean"] = {"distance_delta_mean": float(extra.mean()), "distance_delta_ci95": bootstrap(extra)}
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("raw", nargs="+", type=Path)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--model-type", choices=("gdn13b", "gla340m"), required=True)
    a = p.parse_args()
    rows = episodes(a.raw)
    manifest = json.loads(a.manifest.read_text(encoding="utf-8"))
    expected_ids = [x["episode"] for x in manifest["episodes"] if x["split"] == "test"]
    check(rows, expected_ids)
    manifest_sha256 = hashlib.sha256(a.manifest.read_bytes()).hexdigest()
    assert manifest_sha256 == "66fbdef29c89b43c3cb79bbee22e57652930fc4ee502b30300a85e4e840863fa"
    t, c = table(rows), cost(rows)
    b, cand = t[4][BASE], t[4][CAND]
    retention_c = retention(rows, CAND)
    target_abs = {name: t[4][name]["absolute_target_error_pct"] for name in (BASE, CAND, PROP)}
    public_reference = 1.8 if a.model_type == "gdn13b" else 7.0
    public_diagnostics = {
        "public_baseline_pct": public_reference,
        "local_baseline_within_0_3_pp": abs(b["signed_residual_pct"] - public_reference) <= .3,
        "candidate_below_public_point": 0 <= cand["signed_residual_pct"] < public_reference,
        "interpretation": "Model-specific comparison for context only. The original script applies the GDN 1.8% checks to both checkpoints; those checks are not an architecture-specific test for GLA.",
    }
    rules = {
        "local_baseline_reproduced": abs(b["signed_residual_pct"] - 1.8) <= .3,
        "candidate_signed_point_below_unwrite": 0 <= cand["signed_residual_pct"] < 1.8,
        "candidate_paired_signed_improves": cand["paired_difference_ci95_pp"][1] < 0,
        "candidate_unsigned_error_not_higher": cand["absolute_target_error_pct"] <= b["absolute_target_error_pct"],
        "candidate_official_replay_distance_noninferior": retention_c["official"]["distance_delta_mean"] <= 0
            and retention_c["official"]["distance_delta_ci95"][1] <= MARGIN,
        "candidate_extra_replay_distance_noninferior": retention_c["extra_mean"]["distance_delta_mean"] <= 0
            and retention_c["extra_mean"]["distance_delta_ci95"][1] <= MARGIN,
        "matched_budget_candidate_only": c[CAND]["identical_dense_cache_bytes_to_baseline"]
            and c[CAND]["identical_token_rows_to_baseline"],
    }
    prop_delta = []
    for e in rows:
        numerator, denominator = 0.0, 0.0
        for path in e["paths"].values():
            final = path["probes"][3]
            for j in final["deleted"]:
                numerator += final["methods"][PROP]["target_loss"][j] - final["methods"][CAND]["target_loss"][j]
                denominator += final["reference"]["target_loss"][j] - final["no_edit"]["target_loss"][j]
        prop_delta.append((numerator, denominator))
    prop_delta = np.asarray(prop_delta)
    ix = np.random.default_rng(192481).integers(len(rows), size=(20000, len(rows)))
    delta = 100 * prop_delta[:, 0].sum() / prop_delta[:, 1].sum()
    boot_delta = 100 * prop_delta[ix, 0].sum(1) / prop_delta[ix, 1].sum(1)
    prop_comparison = {"candidate_minus_propagation_pp": float(delta),
                       "paired_ci95_pp": [float(v) for v in np.quantile(boot_delta, [.025, .975])],
                       "candidate_unsigned_error_not_higher": target_abs[CAND] <= target_abs[PROP]}
    out = {"manifest_sha256": manifest_sha256,
           "model_type": a.model_type, "public_reference_diagnostics": public_diagnostics,
           "candidate_vs_propagation": prop_comparison, "bootstrap_unit": "40 contexts, paired directions and retained probes kept together",
           "raw_sha256": {str(x): hashlib.sha256(x.read_bytes()).hexdigest() for x in a.raw}, "episodes": len(rows),
           "after_gap": t, "tracking": c, "target_abs_error_pct": target_abs,
           "retention_distance": {CAND: retention_c, PROP: retention(rows, PROP)},
           "locked_retention_gate_passed": rules["candidate_official_replay_distance_noninferior"]
               and rules["candidate_extra_replay_distance_noninferior"],
           "decision_rule_note": "The original script's two 1.8% public-point checks are preserved without change, including for GLA. Model-specific public diagnostics do not replace them. Retention confidence intervals resample contexts as required by the v2 manifest lock.",
           "rules": rules, "passed": all(rules.values())}
    a.output.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"stage4": {x: t[4][x]["signed_residual_pct"] for x in (BASE, CAND, PROP)},
                      "retention": retention_c, "rules": rules, "passed": out["passed"]}, indent=2))


if __name__ == "__main__":
    main()
