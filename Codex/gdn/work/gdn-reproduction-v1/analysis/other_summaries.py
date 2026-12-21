"""Summarize external and exploratory checks separately from the frozen gate."""

import argparse
import json
from pathlib import Path
from statistics import fmean


def load(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def tofu(episodes):
    assert len({e["case"] for e in episodes}) == len(episodes) == 6
    rows = [r for e in episodes for r in e["rows"]]
    methods = list(rows[0]["state_residuals"])
    return {
        "episodes": len(episodes),
        "requests": len(rows),
        "mean_state_residual": {m: fmean(r["state_residuals"][m] for r in rows) for m in methods},
        "mean_answer_nll_gap_to_replay": {
            side: {m: fmean(abs(r[side][m] - r[side]["reference"]) for r in rows) for m in ("unedited", *methods)}
            for side in ("retained_nll", "withdrawn_nll")
        },
        "note": "Public fixed contexts adapted to simultaneous omission; descriptive check, not a paper table reproduction.",
    }


def sketch(episodes):
    assert len({e["index"] for e in episodes}) == len(episodes) == 12
    rows = [r for e in episodes for r in e["results"]]
    methods = list(rows[0]["residual"])
    return {
        "episodes": len(episodes),
        "requests": len(rows),
        "mean_state_residual": {m: fmean(r["residual"][m] for r in rows) for m in methods},
        "stratified": {
            k: {m: fmean(r["residual"][m] for r in rows if len(r["request"]) == k) for m in methods}
            for k in (3, 5)
        },
        "wins_vs_recency_by_episode": sum(
            fmean(r["residual"]["subset_sketch"] - r["residual"]["recency_pairs"] for r in e["results"]) < 0
            for e in episodes
        ),
        "note": "Exploratory new seeds, same synthetic generator; replay-built groups, no online measurements or semantic QA.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tofu", type=Path)
    parser.add_argument("sketch", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    payload = json.dumps({"tofu": tofu(load(args.tofu)), "sketch": sketch(load(args.sketch))}, indent=2) + "\n"
    if args.out:
        with args.out.open("x", encoding="utf-8") as handle:
            handle.write(payload)
    print(payload, end="")
