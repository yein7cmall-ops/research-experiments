"""Summarize the frozen study. Episodes, not repeated requests, are the bootstrap unit."""

import argparse
import json
import random
import statistics as stats
from pathlib import Path


def mean(values):
    return stats.fmean(values)


def paired_interval(values, seed=74119, replicates=10_000):
    rng = random.Random(seed)
    resampled = sorted(mean(rng.choices(values, k=len(values))) for _ in range(replicates))
    return [resampled[int((len(resampled) - 1) * q)] for q in (0.025, 0.975)]


def summarize(episodes):
    assert len({x["index"] for x in episodes}) == len(episodes), "duplicate episodes"
    assert len({x["split"] for x in episodes}) == 1, "mixed splits"
    rows = [r for e in episodes for r in e["rows"]]
    methods = tuple(rows[0]["residuals"])
    expected = ("independent", "random", "recency", "lexical", "local_interaction", "all_pairs")
    assert set(methods) == set(expected), methods
    for r in rows:
        assert len(r["omitted"]) in (3, 5) and set(r["residuals"]) == set(methods), r
    assert all(len(e["rows"]) == 4 for e in episodes)
    assert all(len(e["costs"][m]["pairs"]) == 4 for e in episodes for m in expected[1:5])

    def probe_average(method, split, metric):
        return mean(r["probes"][split][method][metric] for r in rows)

    # Do not report an actual removal success rate from a forced-choice of
    # candidates all of which may be absent from the exact context.
    aggregate = {}
    for method in ("replay", "unedited", *methods):
        aggregate[method] = {
            "retained_kl": probe_average(method, "retained", "kl_from_replay"),
            "withdrawn_kl": probe_average(method, "withdrawn", "kl_from_replay"),
            "retained_forced_choice": probe_average(method, "retained", "choice_correct"),
            "withdrawn_original_answer_nll": -probe_average(method, "withdrawn", "original_answer_logp"),
        }
        if method in methods:
            aggregate[method]["state_residual"] = mean(
                mean(r["residuals"][method] for r in e["rows"]) for e in episodes
            )
    candidate = "local_interaction"
    paired = {}
    for baseline in ("independent", "random", "recency", "lexical"):
        delta = [mean(r["residuals"][candidate] - r["residuals"][baseline] for r in e["rows"]) for e in episodes]
        paired[baseline] = {
            "difference": mean(delta), "ci95_episode_bootstrap": paired_interval(delta),
            "relative_reduction": -mean(delta) / aggregate[baseline]["state_residual"],
            "episode_wins": sum(x < -1e-6 for x in delta),
            "episode_ties": sum(abs(x) <= 1e-6 for x in delta),
        }
    warmed = [e for e in episodes if e["index"] != 0] or episodes
    warmed_rows = [r for e in warmed for r in e["rows"]]
    costs = {}
    for method in ("checkpoint", *expected[:5]):
        costs[method] = {
            "write_ms_median": stats.median(e["costs"][method]["write_seconds"] * 1000 for e in warmed),
            "write_token_rows_median": stats.median(e["costs"][method]["write_token_rows"] for e in episodes),
            "persistent_cache_mib_median": stats.median(e["costs"][method]["peak_persistent_cache_bytes"] / 2**20 for e in episodes),
            "delete_ms_median": stats.median(
                r["delete_ms"][method] if method != "checkpoint" else (
                    r["fast_checkpoint_ms"] if r["fast_checkpoint_residual"] < 5e-3 else r["checkpoint_replay_ms"]
                )
                for r in warmed_rows
            ),
        }
    by_size = {
        str(k): {m: mean(r["residuals"][m] for r in rows if len(r["omitted"]) == k) for m in methods}
        for k in (3, 5)
    }
    result = paired["recency"]
    gate = {
        "at_least_5_percent_improvement": result["relative_reduction"] >= 0.05,
        "paired_interval_below_zero": result["ci95_episode_bootstrap"][1] < 0,
        "no_retained_choice_loss": aggregate[candidate]["retained_forced_choice"] >= aggregate["recency"]["retained_forced_choice"],
    }
    return {
        "episodes": len(episodes), "requests": len(rows), "split": episodes[0]["split"],
        "by_method": aggregate, "paired_local_minus_baseline": paired, "by_deletion_count": by_size,
        "candidate_missed_entire_request": sum(r["active_pairs"][candidate] == 0 for r in rows),
        "costs": costs, "gate": gate, "gate_passed": all(gate.values()),
        "max_fast_checkpoint_state_residual": max(r["fast_checkpoint_residual"] for r in rows),
        "excluded_fast_checkpoint_timings": sum(r["fast_checkpoint_residual"] >= 5e-3 for r in rows),
        "segmented_checkpoint_edit_ms_median": stats.median(r["checkpoint_replay_ms"] for r in warmed_rows),
        "max_shadow_equivalence_abs": max((e["shadow_equivalence_max_abs"] or 0) for e in episodes),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("results", type=Path, nargs="+")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    episodes = [json.loads(s) for path in args.results for s in path.read_text(encoding="utf-8").splitlines()]
    payload = json.dumps(summarize(episodes), indent=2) + "\n"
    if args.output is not None:
        with args.output.open("x", encoding="utf-8") as out:
            out.write(payload)
    print(payload, end="")


if __name__ == "__main__":
    main()
