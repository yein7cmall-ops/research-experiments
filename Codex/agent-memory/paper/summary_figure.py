"""One-page result figure for the local study. No external data requests."""
from pathlib import Path
from reportlab.pdfbase import pdfmetrics as fonts
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
import json

HERE=Path(__file__).resolve().parent
def get(name):
    return json.loads((HERE.parent/name).read_text(encoding="utf8"))
for font,suffix in (("normal",""),("bold","bd")):
    fonts.registerFont(TTFont(font,"C:/Windows/Fonts/msyh"+suffix+".ttc",subfontIndex=0))
ink,teal,blue,orange,muted,rail="#142C43","#00736E","#286199","#AC5016","#466277","#E5EDF1"
W,H=1000,724
c=Canvas(str(HERE/"results-zh.pdf"),pagesize=(W,H),invariant=1)
c.setTitle("语义撤回下的智能体记忆一致性 · 本地实测")
c.setAuthor("研究记录")

def box(x,y,w,h,col):
    c.setFillColor(HexColor(col))
    c.rect(x,H-y-h,w,h,fill=1,stroke=0)

def t(x,y,s,size=13,col=ink,b=False,align="left",width=0):
    font="bold" if b else "normal"
    if width and fonts.stringWidth(s,font,size)>width:
        raise ValueError((s,fonts.stringWidth(s,font,size),width))
    c.setFillColor(HexColor(col))
    c.setFont(font,size)
    {"left":c.drawString,"center":c.drawCentredString,"right":c.drawRightString}[align](x,H-y,s)

def bar(x,y,width,fraction,col):
    assert 0<=fraction<=1
    box(x,y-11,width,12,rail)
    box(x,y-11,width*fraction,12,col)

def section(x,y,n,title):
    t(x,y,n,15,teal,True)
    t(x+34,y,title,17,ink,True)

def rule(y):
    box(36,y,928,1,rail)

t(36,36,"AGENT MEMORY    /    语义撤回下的智能体记忆一致性",13,teal,True)
t(964,36,"本机实测    ·    2026.12.12",12,muted,False,"right")
t(36,78,"修正一条记忆后，哪些内容要重算？",29,ink,True)
t(36,105,"分别评估重建一致性、无关知识保留和计算开销。不同语料、指标与分母分别报告。",13,muted)
rule(124)
section(36,156,"01","只检查已读记录，会漏掉多少检索变化？")
t(36,181,"LongMemEval-S · 470 道题，逐条撤回 22,419 段会话",12,muted)
s=get("retraction/rank_sensitivity/summary.json")["5"]["total"]
for j,(key,name) in enumerate((("bm25","BM25"),("fusion","混合检索"),("bge","固定向量"))):
    y=220+j*40
    a,b=s[key+"_missed"],s[key+"_changed"]
    t(36,y,name,13,ink,True)
    bar(115,y,173,(a/b)/.30,orange)
    t(356,y,f"{a/b:.2%}",13,orange,True,"right")
    t(470,y,f"{a:,} / {b:,}",12,muted,False,"right")
t(115,324,"0%",10,muted)
t(288,324,"30%",10,muted,False,"right")
t(36,352,"分母为前五成员发生变化的次数。增量混合检索在整段和末轮",12,muted)
t(36,372,"删除共 43,395 次干预中，选中的会话与片段均与全量一致。",12,muted)
box(493,144,1,237,rail)
section(520,156,"02","切断目标支持后，误删了多少无关事实？")
t(520,181,"Bemula · 46 段留出对话，采用人工标注的依赖关系",12,muted)
a=get("independent_v2/evaluation/retrieval_summary.json")["test"]
m=get("independent_v2/minimal/summary.json")["test"]
t(520,207,"删除范围",11,muted)
t(724,207,"目标失去支持",11,muted,False,"right")
t(964,207,"无关事实损失 / 1,475",11,muted,False,"right")
for j,(name,row) in enumerate((("相关整段会话",a["session"]["source"]),("全部祖先来源",a["ancestors"]["source"]),("最小损失方案*",m))):
    y=239+34*j
    n=row["unrelated_lost"]
    t(520,y,name,13,ink,True)
    t(724,y,f"{row['target_eliminated']} / {row['target_supported']}",13,teal,True,"right")
    bar(752,y,154,n/600,orange)
    t(964,y,str(n),13,orange,True,"right")

t(752,330,"0",10,muted)
t(906,330,"600",10,muted,False,"right")
t(520,352,"* 事后探索。三组都使用标注，结果仅反映已知支持路径。",12,muted)
t(520,372,"模型能否答出旧值另测，不能从图中推断彻底遗忘。",12,muted)
rule(396)
section(36,429,"03","与全量重建结果一致时，计算开销怎样变化？")
t(964,429,"每行以各自的对照为 100%",12,muted,False,"right")
r=get("retraction/hybrid/summary.json")["withdraw"]
e=get("retraction/correction_encoding/summary.json")["usage"]
o=get("retraction/cache_indexed/summary.json")
p=get("retraction/prefix_reuse/summary.json")["restore"]
assert p["prefix"]["ids_equal"]==p["block_16"]["ids_equal"]==72
for i,(name,scope,a,b,unit) in enumerate((
    ("检索耗时","整段撤回 · 全量排序对照",r["full_median_ms"]/1000,r["bounded_median_ms"]/1000,"秒"),
    ("编码输入","538 次更正 · 整会话编码对照",e["session"]["tokens"],e["passage"]["tokens"],"token"),
    ("模型前向","72 次补回 · 完整回答缓存对照",p["answer_cache"]["processed"],p["prefix"]["processed"],"位置"),
    ("模型前向","同一组补回 · 16 token 分块对照",p["block_16"]["processed"],p["prefix"]["processed"],"位置"),
    ("生成用量","24 次办公编辑 · 完整缓存对照",o["warm_full"]["tokens"],o["selective"]["tokens"],"token"))):
    y=467+38*i
    t(36,y,name,14,ink,True)
    t(128,y,scope,12,muted)
    bar(357,y,244,b/a,teal)
    t(618,y,"持平" if a==b else f"减少 {1-b/a:.2%}",13,teal,True)
    fmt=(lambda v:f"{v:.3f}") if i==0 else (lambda v:f"{v:,}")
    t(964,y,f"{fmt(a)}  →  {fmt(b)}  {unit}",13,ink,True,"right")
rule(641)
t(36,666,"检索取三轮 CPU 重排总耗时中位数。模型前向按实际处理位置计，逐 token 复用与分块复用的耗时差异不明确。",12,muted)
t(36,688,"编码量为有效输入。生成用量含输入和输出，无缓存全量重放使用 10,530 个 token。各行衡量不同阶段，不代表端到端节省。",12,muted)
t(36,709,"未进行云端完整产品排名，当前结果不足以判定 SOTA。",11,muted)
c.save()
