"""Only publish local results after all 40 frozen episodes pass completeness checks."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

from sequential_sota_summary import BASE, episodes, summarize


def fixed_metrics(row):
    for path in row["paths"].values():
        assert [(q["deletions_done"], q["when"]) for q in path["probes"]] == [(i, "after_gap") for i in range(1, 5)]
        assert list(path["costs"]) == [BASE, "rebased_0.060"]
    assert set(row["paths"]) == {"forward", "reverse"}


def text(report, digest):
    a = report["after_gap"]
    method = "rebased_0.060"
    f = a[4][method]
    loss = f["retained_answer_nll_diff"]
    extra = f["other_four_retained_nll_diff"]
    ci = f["paired_difference_ci95_pp"]
    gates = report["gate"][method]
    lines = [
        "# GDN-340M: Four sequential TOFU retractions without edit-time replay",
        "",
        "**Verdict: " + ("frozen benchmark gate passed**" if gates["passed"] else "frozen benchmark gate not passed**"),
        "",
        "Figure of merit: pooled target answer residual effect, Unwrite arXiv:2612.04321, Table 24(a). "
        "The published GDN-340M comparator is the rank-32, interval-64 configuration; the quoted fourth-step "
        "reference is 4.8%. This is normalized answer-loss residual, not the fraction of leaked responses.",
        "",
        "| After deletion and new retained gap | Local rank-32 Unwrite | Rebased rank-32 |",
        "|---|---:|---:|",
    ]
    lines += [f"| {i} | {a[i][BASE]['signed_residual_pct']:.3f}% | {a[i][method]['signed_residual_pct']:.3f}% |"
              for i in range(1, 5)]
    lines += [
        "",
        f"Paired fourth-step difference: **{f['difference_vs_baseline_pp']:+.3f} percentage points** "
        f"(95% context bootstrap CI {ci[0]:+.3f} to {ci[1]:+.3f}).",
        f"Fourth-step unsigned target-loss error, on the same normalized scale: "
        f"{a[4][BASE]['absolute_target_error_pct']:.3f}% → {f['absolute_target_error_pct']:.3f}%.",
        "",
        f"Retained-answer loss difference, candidate minus local baseline: {loss:+.6f} nats/token "
        f"(95% CI {f['retained_answer_nll_diff_ci95'][0]:+.6f} to {f['retained_answer_nll_diff_ci95'][1]:+.6f}); "
        f"on the four extra retained records: {extra:+.6f} "
        f"(95% CI {f['other_four_retained_nll_diff_ci95'][0]:+.6f} to {f['other_four_retained_nll_diff_ci95'][1]:+.6f}).",
        "",
        "## Frozen decision checks",
        "",
        *[f"- {'PASS' if ok else 'FAIL'}: {name.replace('_',' ')}" for name, ok in gates["rules"].items()],
        "",
        "## Design and limits",
        "",
        "Same pretrained GDN‑340M checkpoint, same official 40 TOFU test contexts, both forward and reverse paths, "
        "four withdrawals with original retained-text gaps. At edit k the candidate multiplies the selected recurrent "
        "delta (but not the convolution-state delta) by `1 + 0.06*(k−1)/3`. Neither arm makes a model forward call "
        "within an edit. Gold replay and unedited states are used only for evaluation.",
        "",
        "Both arms use the same tracking count, rank and interval, dense cache layout and write token-rows. "
        "GPU host timings are descriptive and not comparable directly to the H200 edit-only microbenchmark from the paper. "
        "The local optimized mixed projection was audited against the direct author Tracker on calibration "
        "context 0 (maximum per-answer NLL difference 0.000202 nats/token).",
        "",
        "Inference clusters pair the two orderings within each context. The retention guard addresses teacher-forced "
        "answer loss with a 0.001-nat/token margin and also requires a non-increasing point estimate; "
        "it does not establish free-generation correctness or privacy erasure. Results do not imply superiority at "
        "other parameter counts, other datasets, or under arbitrary insertions of new tracked records.",
        "",
        f"Raw results SHA‑256: `{digest}`.",
        "",
    ]
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--resume-state", action="store_true", help="print only the validated count, without reading metrics out")
    a = p.parse_args()
    root = a.root
    study = root / "work" / "gdn-study"
    primary = study / "sequential-test-locked-v1.jsonl"
    paths = [p for p in [primary, *sorted(study.glob("sequential-test-locked-v1-resume-*.jsonl"))] if p.is_file()]
    data = sorted(episodes(paths), key=lambda r: r["episode"])
    for row in data:
        fixed_metrics(row)
    assert [e["episode"] for e in data] == list(range(40, 40 + len(data))) and len(data) <= 40
    if a.resume_state:
        print(len(data))
        return
    report = summarize(data, confirmatory=True)
    combined = "".join(json.dumps(row, allow_nan=False) + "\n" for row in data).encode("utf-8")
    digest = hashlib.sha256(combined).hexdigest()
    out = root / "outputs"
    summary = json.dumps(report, indent=2, allow_nan=False) + "\n"
    rationale = text(report, digest)
    summary_file = out / "gdn340m_sequential_test_summary.json"
    manuscript = out / "gdn340m_sequential_test.md"
    archive = out / "gdn340m_sequential_reproduction.zip"
    assert not any(x.exists() for x in (summary_file, manuscript, archive))
    with summary_file.open("x", encoding="utf-8") as f:
        f.write(summary)
    with manuscript.open("x", encoding="utf-8") as f:
        f.write(rationale)
    selected = {
        "raw/sequential-dev-v2.jsonl": study / "sequential-dev-v2.jsonl",
        "raw/sequential-dev-v3.jsonl": study / "sequential-dev-v3.jsonl",
        "raw/sequential-coomission-dev.jsonl": study / "sequential-coomission-dev.jsonl",
        "sequential-test-lock-v1.json": study / "sequential-test-lock-v1.json",
        "reproduction_environment.json": study / "reproduction.json",
        "sequential_sota_summary.py": study / "sequential_sota_summary.py",
        "check_coomission.py": study / "check_coomission.py",
        **{f"code/{n}": root / "work" / n for n in (
            "gdn_sequential_sota.py","gdn_bounded_study.py","gdn_tofu_screen.py"
        )},
    }
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as f:
        for target, source in selected.items():
            f.write(source, target)
        f.writestr("raw/" + primary.name, combined)
        f.writestr("raw/test-shard-sha256.json", json.dumps({
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths
        }, indent=2))
        f.writestr(summary_file.name, summary)
        f.writestr(manuscript.name, rationale)
        f.writestr("REPRODUCE.txt", """\
No GPU required: python -B sequential_sota_summary.py --confirmatory raw/sequential-test-locked-v1.jsonl
For inference, install the dependencies in reproduction_environment.json and put the original
Unwrite unwrite/ directory (pinned commit) on PYTHONPATH. Obtain the pinned checkpoint and TOFU
files (locuslab/TOFU; both file hashes are checked by the runner).

python -B code/gdn_sequential_sota.py --model <snapshot> --manifest <upstream>/runs/tofu_multi/manifest.json --tofu <data> --output rerun.jsonl --split test --count 40 --gains 0.06 --mixed-projection --after-gap-only
""")
    with zipfile.ZipFile(archive) as f:
        assert f.testzip() is None
    print(rationale)


if __name__ == "__main__":
    main()
