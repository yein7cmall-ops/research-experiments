"""Generate the paper figure from measured results."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

root = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads((root / path).read_text(encoding="utf-8"))


summary = read("longmemeval_s/summary.json")["all"]
rerank = read("rerank/summary.json")
office = read("office_qwen/summary.json")
checks = read("diagnostics.json")
ink, muted, teal = "#182e42", "#496576", "#00766b"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "text.color": ink,
                     "axes.labelcolor": muted, "xtick.color": muted, "ytick.color": ink,
                     "svg.fonttype": "none"})
fig, axes = plt.subplots(1, 3, figsize=(14, 4.05))
fig.subplots_adjust(left=.097, right=.977, top=.69, bottom=.22, wspace=.65)
fig.text(.025, .9, "Agent memory  /  Retrieval, reading and repair", size=17, weight="bold")
fig.text(.025, .815, "LongMemEval-S cleaned   •   Qwen2.5-7B-Instruct, NF4   •   Local office workflow", color=muted)


def panel(ax, title, names, values, ticks, limit, percent=True):
    ax.set_title(title, loc="left", pad=11, size=11, weight="bold", color=ink)
    ax.set_xlim(0, limit)
    ax.set_xticks(ticks)
    ax.set_yticks(range(len(names)), labels=names)
    ax.set_ylim(len(names)-.45, -.55)
    ax.set_axisbelow(True)
    ax.grid(axis="x", color="#e0e6e9", linewidth=.8)
    ax.tick_params(length=0, pad=6, labelsize=9)
    for spine in ax.spines.values():
        spine.set_visible(False)
    for i, value in enumerate(values):
        color = teal if i == len(names)-1 else "#7894a7"
        ax.barh(i, value, height=.44, color=color)
        ax.text(value+limit*.022, i, f"{value:.1f}%" if percent else f"{value:g}",
                va="center", fontsize=10, weight="bold")


panel(axes[0], "A    All evidence in top 5", ["BM25", "BGE", "Fusion", "+ Rerank"],
      [100*r["all@5"] for r in [summary["bm25"], summary["bge"], summary["fusion"], rerank]],
      [0, 25, 50, 75, 100], 119)
panel(axes[1], "B    Exact answer match", ["Excerpt", "User history", "+ Rerank"],
      [100*checks[k]["exact"]/72 for k in ("excerpt", "user_history", "rerank")], [0, 25, 50, 75, 100], 119)
panel(axes[2], "C    Rebuilt nodes per edit", ["Full rebuild", "Selective"],
      [office[k]["recomputed_nodes"] for k in ("full_replay", "selective")], [0, 5, 10, 15, 20], 23, False)
for ax, text in zip(axes, ("470 queries  /  session retrieval", "72 updates  /  short answers",
                           "8 paired tasks  /  local files")):
    fig.text(ax.get_position().x0, .083, text, color=muted, fontsize=9)
fig.savefig(root / "comparison.png", dpi=200)
fig.savefig(root / "comparison.svg")
