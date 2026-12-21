"""Make the retrieval and evidence figure from verified tables."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

root = Path(__file__).resolve().parents[1]


def get(name):
    return json.loads((root/"retraction"/name/"summary.json").read_text(encoding="utf-8"))


impact = get("impact")
sources = get("natural_sources")["all"]
omission = get("omission")
dark, ink, mid, grid = "#132E41", "#334F62", "#627787", "#DBE4E8"
rust, teal, blue = "#B44F27", "#007468", "#405E86"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "svg.fonttype": "none",
                     "text.color": dark, "xtick.color": mid, "ytick.color": ink})
fig, ax = plt.subplots(2, 2, figsize=(13.8, 8.4))
fig.subplots_adjust(left=.145, right=.958, bottom=.122, top=.792, wspace=.53, hspace=.86)
fig.text(.038, .933, "When does a memory edit require a new answer?", size=19, weight="bold")
fig.text(.039, .885, "LongMemEval-S   /   470 answerable questions   /   72 paired knowledge-update trials",
         size=11, color=mid)
labels = ["Withdraw session", "Redact last turn pair"]
modes = ["withdraw", "redact_last_exchange"]
for a, title in zip(ax.flat, ["A   Missed invalidations", "B   BM25 ranking time",
                             "C   Annotated sources recovered", "D   Answer sensitivity to omission"]):
    for side in a.spines.values():
        side.set_visible(False)
    a.set_axisbelow(True)
    a.tick_params(length=0, pad=6, labelsize=9)
    a.set_title(title, weight="bold", fontsize=12, loc="left", pad=14)
    a.grid(axis="y" if a == ax[1, 0] else "x", color=grid, lw=.8)


def group(a, names, seq, limit, ticks, fmt):
    a.set_ylim(len(names)-.48, -.52)
    a.set_xlim(0, limit)
    a.set_xticks(ticks)
    a.set_yticks(range(len(names)), names)
    for j, (label, values, color) in enumerate(seq):
        positions = [i + (j-(len(seq)-1)/2)*.31 for i in range(len(names))]
        a.barh(positions, values, height=.24, color=color, label=label)
        for y, value in zip(positions, values):
            a.text(value+limit*.017, y, fmt(value), va="center", size=9, color=dark)
    a.legend(frameon=False, loc="upper left", bbox_to_anchor=(-.025, -.17), ncol=2,
             fontsize=9, columnspacing=1.4, handlelength=1.25)


a = ax[0, 0]
a.set_yticks([0, 1], labels)
a.set_ylim(1.48, -.52)
a.set_xlim(0,  .4)
a.set_xticks([0, .1, .2, .3, .4])
a.xaxis.set_major_formatter(PercentFormatter(1))
for i, mode in enumerate(modes):
    row = impact[mode]
    n, total = row["missed_by_readset"], row["invalidations"]
    a.barh(i, n/total, color=rust, height=.36)
    a.text(n/total+.007, i, f"{n/total:.1%}", va="center", weight="bold")
    a.text(.007, i, f"{n:,} / {total:,}", color="white", size=8.5, va="center", weight="bold")
a.text(0., -.293, "Share missed by tracking only the five sessions read", transform=a.transAxes,
       color=mid, size=9)
group(ax[0, 1], labels, [(label, [impact["timings"][m][k+"_median_ms"] for m in modes], color)
      for k, label, color in [("full", "Score all sessions", blue), ("probe", "Bounded search", teal)]],
      2100, [0, 500, 1000, 1500, 2000], lambda x: f"{x:,.0f} ms")
a = ax[1, 0]
for name, label, color, marker in [("fusion", "Retrieval order", mid, "s"),
                                    ("question", "Question", blue, "^"),
                                    ("question_answer", "Question + answer", teal, "o")]:
    y = [sources[name][str(k)]["hits"]/sources["references"] for k in range(1, 6)]
    a.plot(range(1, 6), y, marker=marker, color=color, lw=1.9, label=label, ms=5)
a.set_xlim(.9, 5.15)
a.set_ylim(.40, 1)
a.set_xticks(range(1, 6))
a.set_yticks([.4, .6, .8, 1.])
a.yaxis.set_major_formatter(PercentFormatter(1))
a.legend(frameon=False, loc="lower right", fontsize=8.5)
a.set_xlabel("Sessions selected per question", size=9, color=mid, labelpad=8)
subset = [omission["subset_"+x] for x in ("annotated", "unannotated")]
group(ax[1, 1], [f"Annotated (n={subset[0]['n']})", f"Other (n={subset[1]['n']})"],
      [(name, [r[k]/r["n"] for r in subset], color)
       for k, name, color in [("changed", "Wording changed", blue), ("numbers_changed", "Digits changed", rust)]],
      1.16, [0, .25, .5, .75, 1.], lambda x: f"{x:.1%}")
ax[1, 1].xaxis.set_major_formatter(PercentFormatter(1))
fig.text(.038, .027, "A–B   Dynamic BM25 corpus, aggregate CPU time per sweep (median of five)."
         "     C–D   Frozen fusion retrieval. Changes in text do not establish factual error.", color=mid, size=9)
for ext in ("png", "svg"):
    fig.savefig(root/("retrieval_impact."+ext), dpi=155)
