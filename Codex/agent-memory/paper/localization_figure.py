"""Plot frozen action counts and the separately computed static prefix bound."""
from pathlib import Path
import json
from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/"independent_v2/localize"
def read(name):
    return json.loads((BASE/name).read_text(encoding="utf8"))["test"]
r=read("run/summary.json")
bound=read("bound/summary.json")
assert bound["eligible"]==250 and all(m["target_supported"]==249 and m["unrelated_facts"]==1475 for m in r.values())
ink,teal,blue,amber,gray,rail="#142C43","#00736E","#285D99","#AD5017","#425D73","#E2EAF0"
for family,name in (("cn","msyh"),("cn-bold","msyhbd")):
    fm.registerFont(TTFont(family,"C:/Windows/Fonts/"+name+".ttc",subfontIndex=0))
W,H=830,330

def render(zh):
    fn="source-tradeoff-zh.pdf" if zh else "source-tradeoff.pdf"
    c=Canvas(str(HERE/fn),pagesize=(W,H),invariant=1)
    def lang(en,cn):
        return cn if zh else en
    c.setTitle(lang("Source selection and budget limits","撤回来源定位与删除预算"))
    c.setAuthor("Local research")
    def text(x,y,value,size=11,b=False,col=ink,align="left",width=None):
        family=(("cn-bold" if b else "cn") if zh else ("Helvetica-Bold" if b else "Helvetica"))
        c.setFont(family,size)
        c.setFillColor(HexColor(col))
        if width is not None:
            assert fm.stringWidth(str(value),family,size)<=width,(value,width)
        {"left":c.drawString,"right":c.drawRightString,"center":c.drawCentredString}[align](x,H-y,str(value))
    def line(x,y,x2,y2,col=rail,w=.7):
        c.setStrokeColor(HexColor(col))
        c.setLineWidth(w)
        c.line(x,H-y,x2,H-y2)
    def bar(x,y,w,h,col):
        c.setFillColor(HexColor(col))
        c.rect(x,H-y-h,w,h,fill=1,stroke=0)
    text(5,18,lang("A    Which source policy preserves more unrelated facts?","A    只给撤回请求，哪些方法少误删？"),13.4,True,ink,width=430)
    text(469,18,lang("B    How restrictive is a three-turn budget?","B    每次最多删三条，理论上够吗？"),13.2,True,ink,width=357)
    text(5,41,lang("46 dialogues, up to three deletions per request. End-of-dialogue counts.","46 段对话，每条请求最多删三条。按对话末状态计。"),11,False,gray,width=438)
    text(469,41,lang("Static prefixes with all labels available. Each request resets.","使用完整标注，每次从未编辑前缀重新计算。"),11,False,gray,width=354)
    line(450,4,450,319)
    text(5,68,lang("Method","方法"),11,True,gray)
    text(239,68,lang("Targets blocked / 249","切断目标 / 249"),11,True,teal,"center")
    text(380,68,lang("Other facts lost / 1,475","无关损失 / 1,475"),10.8,True,amber,"center")
    line(5,77,440,77)
    rows=(("bm25_3","BM25","BM25"),("bge_3","BGE","BGE"),
          ("rrf_3","Rank fusion","倒数排名融合"),("cross_raw","Full request, CE","完整请求交叉编码"),
          ("cross_focus","Object only, CE","请求宾语交叉编码"),("focus_gate","Thresholded CE","宾语打分加阈值"),
          ("lexical","Lexical rules","手写词法匹配"),("hybrid","Rules + gated CE","词法优先，阈值补位"),
          ("hybrid_cap","Rules + fill to three","词法优先，补满三条"))
    for i,(k,en,cn) in enumerate(rows):
        y=97+22*i
        text(5,y,lang(en,cn),11.4,k=="hybrid",ink,width=150)
        for key,x,cap,col in (("target_eliminated",172,80,teal),("unrelated_lost",320,60,amber)):
            n=r[k][key]
            bar(x,y-9,91,9,rail)
            bar(x,y-9,91*n/cap,9,col)
            text(x+117,y,n,11.2,True,col,"right")
    line(5,285,440,285)
    text(5,304,lang("Bar ranges: 0-80 targets and 0-60 losses. CE = cross-encoder.","两列横条刻度分别为 0 至 80 和 0 至 60，标注为实际个数。"),10.4,False,gray,width=435)
    text(5,322,lang("Only thresholded or rule-based policies may return fewer than three.","阈值与词法策略可以少删。对照组每次都删满三条。"),10.4,False,gray,width=435)
    for v in range(0,251,50):
        y=258-v*.72
        line(506,y,826,y)
        text(500,y+3.6,v,10.4,False,gray,"right")
    for i,k in enumerate((1,3,5,10,20)):
        x=521+64*i
        m=bound["curve"][str(k)]
        h=m["blocked"]*.72
        col=teal if k==3 else blue
        bar(x,258-h,31,h,col)
        text(x+15.5,251-h,m["blocked"],11.3,True,col,"center")
        text(x+15.5,275,k,11.4,True,ink,"center")
    text(469,66,lang("Maximum targets blocked / 250","最多可切断的目标数 / 250"),11,True,blue)
    text(661,298,lang("Maximum utterances deleted per request","每条指令的删除条数上限"),11.5,True,gray,"center")
    text(661,320,lang("At three, 110 of 250 targets can lose all support.","每次最多删三条，即使知道全部依赖也只能切断 110 项。"),10.6,False,gray,"center",width=345)
    c.save()

if __name__=="__main__":
    render(False)
    render(True)
