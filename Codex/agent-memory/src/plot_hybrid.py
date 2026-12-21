"""Render a comparison of read-set misses, ranking work and measured generation."""
from pathlib import Path
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

root = Path(__file__).resolve().parents[1]
def read(folder):
    return json.loads((root/"retraction"/folder/"summary.json").read_text(encoding="utf8"))

hy, projections, reader = read("hybrid"), read("projections"), read("hybrid_reader")
ink, sub, teal, blue, amber, pale = "#152E41", "#506678", "#007667", "#416589", "#B04C21", "#DBE5EA"
plt.rcParams.update({"font.family":"DejaVu Sans", "svg.fonttype":"none", "font.size":10,
                     "text.color":ink, "xtick.color":sub, "ytick.color":ink})
fig = plt.figure(figsize=(14.2, 5.55))
axes = [fig.add_axes(pos) for pos in ((.092,.284,.226,.437), (.433,.284,.195,.437), (.754,.284,.212,.437))]
fig.text(.029,.91,"Indirect dependencies in agent memory",size=19,weight="bold")
fig.text(.03,.843,"LongMemEval-S   /   470 question histories   /   43,395 independent edits per retriever",color=sub,size=11)
for a, title in zip(axes, ("A    Missed input changes", "B    Fusion ranking time", "C    Qwen repair tokens")):
    a.set_title(title, fontsize=11.5, weight="bold", loc="left", pad=15)
    a.spines[:].set_visible(False)
    a.set_axisbelow(True)
    a.tick_params(length=0,pad=7,labelsize=9.4)
    a.grid(axis="x",color=pale,lw=.7)

modes = ("withdraw", "redact_last_exchange")
labels = ("Session withdrawal", "Last exchange removed")
a = axes[0]
a.set_xlim(0,.355)
a.set_xticks([0,.1,.2,.3])
a.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
a.set_yticks([0,1,2],["BM25","Fusion","BGE"])
a.set_ylim(2.48,-.48)
for j, m in enumerate(modes):
    vals = [projections[m][k]["missed"]/projections[m][k]["changed"] for k in ("bm25","fusion","bge")]
    yy = [i+(j-.5)*.32 for i in range(3)]
    a.barh(yy, vals, height=.26, color=(blue,teal)[j], label=labels[j])
    for y, v in zip(yy, vals):
        a.text(v+.007,y,f"{v:.1%}",va="center",size=9.3)
a.legend(loc="upper left",bbox_to_anchor=(-.04,-.135),frameon=False,fontsize=8.6,handlelength=1.3)
a = axes[1]
a.set_xlim(0,10.4)
a.set_xticks([0, 2, 4, 6, 8, 10])
a.set_yticks([0,1],["Session","Exchange"])
a.set_ylim(1.45,-.45)
for j,key in enumerate(("full", "bounded")):
    vals = [hy[m][key+"_median_ms"]/1000 for m in modes]
    yy = [i+(j-.5)*.31 for i in range(2)]
    a.barh(yy,vals,height=.25,color=(sub,teal)[j],label=("Score all", "Bounded search")[j])
    for y, v in zip(yy, vals):
        a.text(v+.18,y,f"{v:.2f} s",va="center",size=9.3)
a.legend(loc="upper left",bbox_to_anchor=(-.04,-.135),frameon=False,fontsize=8.6,handlelength=1.3)
a = axes[2]
vals = [reader[k]["tokens"] for k in ("cold", "warm", "indexed")]
a.set_yticks(range(3),["Full","Full + cache","Indexed"])
a.set_ylim(2.48,-.48)
a.set_xlim(0,max(vals)*1.28)
a.barh(range(3),vals,height=.43,color=[amber,sub,teal])
a.ticklabel_format(style="plain",axis="x")
a.xaxis.set_major_locator(plt.MaxNLocator(4))
for i, v in enumerate(vals):
    a.text(v+max(vals)*.02,i,f"{v:,}",va="center",size=9.3)
a.text(0,-.236,"24 paired edits on 8 selected questions",transform=a.transAxes,color=sub,size=8.8)
a.text(0,-.332,"Initialization excluded",transform=a.transAxes,color=sub,size=8.8)
fig.text(.03,.046,"A   Share of changed prompts missed by direct read tracking. Identical excerpt policy across all rankers.      B   CPU time per sweep.      C   Measured generation.",color=sub,size=8.7)
for ext in ("png","svg"):
    fig.savefig(root/("hybrid_comparison."+ext),dpi=150)
