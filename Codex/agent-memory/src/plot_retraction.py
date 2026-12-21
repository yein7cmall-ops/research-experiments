"""Draw the manuscript figure directly from the paired observations."""
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]


def data(name):
    return json.loads((ROOT/name).read_text(encoding="utf-8"))


with (ROOT/"retraction/cache_indexed/metrics.csv").open(encoding="utf-8", newline="") as handle:
    usage = list(csv.DictReader(handle))


def tokens(arm, prefix):
    values = [int(r["tokens"]) for r in usage if r["strategy"] == arm and r["case_id"].startswith(prefix)]
    return sum(values) / len(values)
answers = data("baselines/three_arm/answers.json")
paths = data("heldout/temporal_run/summary.json")
ink, grey, teal, orange = "#172f43", "#637889", "#007668", "#ae4f22"
plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": ink, "font.size": 10,
                     "xtick.color": grey, "ytick.color": ink, "svg.fonttype": "none"})
fig, axes = plt.subplots(1, 3, figsize=(14, 4.65), gridspec_kw={"width_ratios": [1.18, 1.09, 1]})
fig.subplots_adjust(left=.083, right=.975, wspace=.55, bottom=.265, top=.715)
fig.text(.022, .91, "Agent memory consistency under semantic retraction", weight="bold", size=17)
fig.text(.022, .84, "Local Qwen2.5-7B-Instruct   /   Structured edits and independent path validation", color=grey)
for ax, title in zip(axes, ["A   Repair tokens per edit", "B   Correct answers out of 24",
                           "C   Public QA exact match"]):
    ax.set_title(title, loc="left", weight="bold", fontsize=11, pad=14)
    ax.tick_params(length=0, pad=5, labelsize=9)
    ax.grid(axis="x", color="#dae2e7", lw=.7)
    ax.set_axisbelow(True)
    for side in ax.spines.values():
        side.set_visible(False)


def series(ax, names, groups, labels, colors, max_x, ticks, fmt):
    ax.set_xlim(0, max_x)
    ax.set_xticks(ticks)
    ax.set_yticks(range(len(names)), names)
    ax.set_ylim(len(names)-.5, -.5)
    gap = .65/len(groups)
    for index, (values, label, color) in enumerate(zip(groups, labels, colors)):
        y = [i + gap*(index-(len(groups)-1)/2) for i in range(len(names))]
        ax.barh(y, values, height=gap*.84, color=color, label=label)
        for pos, value in zip(y, values):
            ax.text(value+max_x*.018, pos, fmt(value), va="center", color=ink, fontsize=8.5)
    ax.legend(loc="upper left", bbox_to_anchor=(-.03, -.16), ncol=1 if len(labels)>2 else 2,
              frameon=False, fontsize=8.4, handlelength=1.1, columnspacing=1.15, labelspacing=.4)


series(axes[0], ["Correction", "Withdrawal", "Mixed"],
       [[tokens(s, prefix) for prefix in ("correct", "forget", "")]
        for s in ("cold_full", "warm_full", "selective")],
       ["Full, no cache", "Full, warm cache", "Selective"], [orange, grey, teal],
       685, [0, 200, 400, 600], lambda x: f"{x:g}")
series(axes[1], ["Mem0", "Graphiti", "Letta"],
       [[answers[b][s]["correct"] for b in ("mem0", "graphiti", "letta")]
        for s in ("item_update", "full_replay", "selective")],
       ["Source only", "Full rebuild", "Selective"], [orange, grey, teal], 28, [0, 8, 16, 24],
       lambda x: str(x))
series(axes[2], ["Single hop", "Multi-hop", "All"],
       [[paths[hop][s]*100 for hop in ("single", "multi", "all")]
        for s in ("earliest_exact", "selective_exact")],
       ["Earliest", "Latest"], [grey, teal], 119, [0, 25, 50, 75, 100], lambda x: f"{x:g}%")
for ext in ("svg", "png"):
    fig.savefig(ROOT/("retraction_comparison."+ext), dpi=160, bbox_inches="tight", pad_inches=.17)
