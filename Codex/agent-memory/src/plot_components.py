"""Paired native-prompt validity and QA outcomes, with the common reader policy."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

root=Path(__file__).resolve().parents[1]
table=json.loads((root/"baselines/public_updates/summary.json").read_text(encoding="utf8"))
inc=json.loads((root/"baselines/interrupted/summary.json").read_text(encoding="utf8"))
dark,secondary,teal,rust,grid="#142F43","#536C7C","#007568","#A54C21","#D9E5E9"
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":9.3,"svg.fonttype":"none",
                     "text.color":dark,"xtick.color":secondary,"ytick.color":dark})
fig=plt.figure(figsize=(14.1,6.05))
fig.text(.03,.91,"Does the cached answer survive a memory update?",weight="bold",size=18)
fig.text(.031,.843,"LongMemEval-S   /   72 restored updates   /   One Qwen reader, up to five dated records per question",
         color=secondary,size=11)
names=["mem0","graphiti","letta","shared"]
labels=["Mem0 · dense","Graphiti · text","Letta · recent","Shared hybrid"]
axes=[fig.add_axes(rect) for rect in ((.146,.335,.195,.37),(.434,.335,.20,.37),(.73,.335,.208,.37))]
for j,(ax,title) in enumerate(zip(axes,("A   Missed prompt changes","B   Matches to fresh answers",
                                       "C   Matches to reference answers"))):
    ax.set_title(title,loc="left",size=11,weight="bold",pad=16)
    ax.spines[:].set_visible(False)
    ax.set_ylim(3.48,-.48)
    ax.set_yticks(range(4),labels if j==0 else [""]*4)
    ax.set_axisbelow(True)
    ax.grid(axis="x",color=grid,lw=.75)
    ax.tick_params(length=0,pad=7)
    ax.axhline(2.5,lw=.85,ls="--",color="#A9BBC0")
    if not j:
        highest=max(table["restore"][k]["missed"] for k in names)
        ax.set_xlim(0,highest+3)
        ax.set_xticks([0,4,8,12,16])
        for y,name in enumerate(names):
            value=table["restore"][name]["missed"]
            ax.barh(y,value,color=rust,height=.38)
            ax.text(value+.34,y,str(value),va="center",size=9.6)
    else:
        ax.set_xlim(0,85 if j==1 else 57)
        ax.set_xticks([0,18,36,54,72] if j==1 else [0,10,20,30,40,50])
        for y,name in enumerate(names):
            info=table["restore"][name]
            for offset,field,color in ((-.15,"readset",rust),(.15,"view",teal)):
                value=info[field+("_agreement" if j==1 else "_em")]
                ax.barh(y+offset,value,height=.25,color=color)
                ax.text(value+(.9 if j==1 else .7),y+offset,str(value),size=8.8,va="center")
fig.legend(handles=[Line2D([0],[0],color=c,lw=7,label=l) for c,l in
           [(rust,"Track only records previously read"),(teal,"Recheck the current retrieval result")]],
           loc="center",bbox_to_anchor=(.535,.225),ncol=2,frameon=False,handlelength=1.25,columnspacing=3)
fig.text(.032,.144,"A–B   Input and answer consistency relative to a fresh rebuild.    C   Normalized local exact match, out of 72. Identical prompts share one generation.",
         color=secondary,size=9)
total=sum(v["trials"] for v in inc.values())
ok=sum(v["final_exact"] for v in inc.values())
fig.text(.032,.077,f"Separate office test    /    {ok} of {total} interrupted edits recovered on the three local components. "
         "The shared ranker is reported once.",size=9.5,weight="bold")
for ext in ("png","svg"):
    fig.savefig(root/("component_comparison."+ext),dpi=150)
