"""Render vector figures from the archived trial summaries using ReportLab."""
import json
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf8"))

ink,muted,rule,blue,teal,amber = "#142C43","#485E71","#DCE4EB","#215C97","#087D76","#A45013"

def label(c,x,y,s,size=10,weight=False,color=ink,align="left"):
    font="Helvetica-Bold" if weight else "Helvetica"
    c.setFont(font,size)
    c.setFillColor(HexColor(color))
    {"left":c.drawString,"right":c.drawRightString,"center":c.drawCentredString}[align](x,y,str(s))

def line(c,x,y,a,b,color=rule,width=.7):
    c.setStrokeColor(HexColor(color))
    c.setLineWidth(width)
    c.line(x,y,a,b)

def start(fname,title,w,h):
    c=canvas.Canvas(str(HERE/fname),pagesize=(w,h),invariant=1)
    c.setTitle(title)
    c.setAuthor("Research draft")
    return c

def overview():
    s=read("retraction/rank_sensitivity/summary.json")
    runs=read("retraction/hybrid/summary.json")
    c=start("retrieval.pdf","When does a withdrawal change the reader input?",622,224)
    label(c,3,206,"A    Changes missed by tracking only prior reads",12,True)
    label(c,354,206,"B    Hybrid reranking time",12,True)
    label(c,3,188,"Share of changed top-k sets, with 95% intervals",10,False,muted)
    label(c,354,188,"Median seconds for each complete sweep",10,False,muted)
    line(c,339,2,339,221)
    for t in range(0,41,10):
        y=43+t*2.9
        line(c,36,y,318,y)
        label(c,30,y-3,str(t)+"%",9,False,muted,"right")
    for j,k in enumerate(("1","3","5","10")):
        x=72+70*j
        label(c,x,27,"k = "+k,10,True,ink,"center")
        for arm,dx,col in (("bm25",-11,blue),("fusion",0,amber),("bge",11,teal)):
            a=s[k]["total"]
            p=100*a[arm+"_missed"]/a[arm+"_changed"]
            lo,hi=s[k].get(arm,{}).get("interval",(0,0))
            left=x+dx
            line(c,left,43+lo*290,left,43+hi*290,col,1.3)
            for h in (lo,hi):
                line(c,left-3,43+h*290,left+3,43+h*290,col,1.3)
            c.setFillColor(HexColor(col))
            if arm=="bm25":
                c.rect(left-3,40+p*2.9,6,6,fill=1,stroke=0)
            else:
                c.circle(left,43+p*2.9,3.1,fill=1,stroke=0)
    for x,s0,col in ((42,"BM25",blue),(130,"Hybrid",amber),(223,"Fixed dense",teal)):
        c.setFillColor(HexColor(col))
        c.rect(x,6,7,7,stroke=0,fill=1)
        label(c,x+12,6,s0,9.5,True,col)
    for y,kind,lab in ((151,"withdraw","Withdraw a session"),(74,"redact_last_exchange","Remove the last exchange")):
        r=runs[kind]
        label(c,354,y+8,lab,10,True)
        for j,(method,key,col) in enumerate((("Full","full",blue),("Bounded","bounded",teal))):
            value=r[key+"_median_ms"]/1000
            yy=y-11-j*20
            label(c,354,yy,method,9.5,False,muted)
            c.setFillColor(HexColor(col))
            c.rect(406,yy-1,20.6*value,10,fill=1,stroke=0)
            label(c,412+20.6*value,yy,f"{value:.3f}",10,True,col)
        ratio=r["full_median_ms"]/r["bounded_median_ms"]
        label(c,616,y+8,f"{ratio:.2f}x",10,True,teal,"right")
    label(c,354,6,"Frozen cosines and shared tokenization in both arms",9,False,muted)
    c.save()

def support():
    s=read("independent_v2/evaluation/retrieval_summary.json")["test"]
    m=read("independent_v2/minimal/retrieval_summary.json")["structural"]["test"]
    c=start("support.pdf","Selective forgetting with observed and annotated sources",622,164)
    label(c,3,148,"Policy",11,True)
    label(c,160,148,"Supported targets removed",11,True)
    label(c,400,148,"Unrelated facts lost",11,True)
    label(c,160,132,"More is better   /   249 initially supported",9.5,False,muted)
    label(c,400,132,"Fewer is better   /   1,475 initially present",9.5,False,muted)
    line(c,3,124,617,124)
    for i,(method,name) in enumerate((("lexical","Request BM25"),("linked","Direct links"),("ancestors","All ancestors"),
                                       ("session","Whole sessions"),("minimal","Minimum loss*"))):
        row=m if method=="minimal" else s[method]["source"]
        y=105-i*23
        label(c,3,y,name,10.7,method=="minimal")
        for x,w,f,n,col in ((160,148,"target_eliminated",249,teal),(400,149,"unrelated_lost",1475,amber)):
            num=row[f]
            c.setFillColor(HexColor("#EBF0F4"))
            c.rect(x,y,w,9,fill=1,stroke=0)
            c.setFillColor(HexColor(col))
            c.rect(x,y,w*num/n,9,fill=1,stroke=0)
            label(c,x+w+7,y,f"{num:,}",10.8,True,col)
    c.save()

if __name__=="__main__":
    overview()
    support()
