"""Paired text correction figure from the audited model and retrieval tables."""
from pathlib import Path
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[1]
def read(folder):
    return json.loads((ROOT/"retraction"/folder/"summary.json").read_text(encoding="utf8"))

enc, qa = read("correction_encoding"), read("correction_answers")
ink, sub, muted, blue, teal, orange = "#152E41","#566B7C","#DBE4EA","#42668C","#00746A","#AE4A22"
plt.rcParams.update({"font.family":"DejaVu Sans","svg.fonttype":"none","text.color":ink,
                     "xtick.color":sub,"ytick.color":ink,"font.size":9.6})
fig=plt.figure(figsize=(14.8,5.45))
fig.text(.032,.91,"When a corrected memory enters the reading context",fontsize=18,weight="bold")
fig.text(.033,.84,"LongMemEval-S   /   470 questions, 538 controlled edits   /   BGE and Qwen2.5-7B-Instruct",fontsize=11,color=sub)
axes=[fig.add_axes(pos) for pos in ((.107,.285,.222,.418),(.434,.285,.19,.418),(.756,.285,.21,.418))]
for ax,title in zip(axes,("A    Encoder input tokens", "B    Changes missed by read tracking",
                          "C    Final-answer exact matches")):
    ax.set_title(title,loc="left",weight="bold",size=11,pad=15)
    ax.tick_params(length=0,pad=6,labelsize=9)
    ax.spines[:].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(axis="x",color=muted,lw=.75)

a=axes[0]
a.set_xscale("log")
a.set_xlim(50000, 170000000)
a.minorticks_off()
a.set_xticks([1e5,1e6,1e7,1e8],["100k","1M","10M","100M"])
a.set_yticks(range(3),["Full corpus","Edited session","New passage"])
a.set_ylim(2.45,-.45)
for i,(key,color) in enumerate(zip(("full","session","passage"),(orange,blue,teal))):
    n=enc["usage"][key]["tokens"]
    a.hlines(i,50000,n,color=color,lw=2)
    a.scatter(n,i,s=53,color=color,zorder=3)
    a.text(n*1.28,i,f"{n/1e6:.2f}M" if n>1e6 else f"{n/1e3:.1f}k",va="center",fontsize=9.2)
a.text(0,-.29,"Log scale. Excludes initial indexing.",transform=a.transAxes,color=sub,size=9)

def pairs(ax,groups,series,names,limit,ticks):
    ax.set_xlim(0,limit)
    ax.set_xticks(ticks)
    ax.set_yticks(range(len(groups)),groups)
    ax.set_ylim(len(groups)-.50,-.50)
    for j,(seq,name) in enumerate(zip(series,names)):
        ys=[i+.31*(j-.5) for i in range(len(groups))]
        ax.barh(ys,seq,height=.24,color=[blue,teal][j],label=name)
        for y,n in zip(ys,seq):
            ax.text(n+limit*.024,y,str(n),va="center",size=9.4)
    ax.legend(loc="upper left",bbox_to_anchor=(-.045,-.145),frameon=False,fontsize=8.6,
              handlelength=1.1,ncol=1)

pairs(axes[1],["Update restored","Random restore"],
      [[enc[g][k]["missed"] for g in ("restore","random_restore")] for k in ("bge","fusion")],
      ["BGE","Hybrid"],14,[0,3,6,9,12])
pairs(axes[2],["Restore (72)","Correct (68)"],
      [[qa[g][k] for g in ("restore","correct")] for k in ("direct_em","indexed_em")],
      ["Direct read tracking","Recomputed view"],52,[0,10,20,30,40,50])
fig.text(.032,.05,"A   Encoder tokens only.     B   Counts among 72 targeted and 398 random restorations.     C   Local normalized exact match. The two groups overlap. Official scoring is pending.",
         size=9,color=sub)
for ext in ("png","svg"):
    fig.savefig(ROOT/("correction_comparison."+ext),dpi=155)
