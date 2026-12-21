"""Chinese conference handout assembled from validated local experimental results."""
import json
from pathlib import Path
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
for face,name in (("CN","msyh"),("Bold","msyhbd")):
    fm.registerFont(TTFont(face,"C:/Windows/Fonts/"+name+".ttc",subfontIndex=0))

def read(name):
    return json.loads((BASE/name).read_text(encoding="utf8"))
W,H=A4
L,R=42,W-42
ink,muted,teal,orange,light,gray,white="#112D44","#455F70","#00766F","#AA4B16","#E6F3F0","#D8E3E8","#FFFFFF"
c=Canvas(str(HERE/"tencent-brief.pdf"),pagesize=A4,invariant=1)
c.setTitle("语义撤回下的智能体记忆一致性")
c.setAuthor("本地研究记录")

def rect(x,y,w,h,col):
    c.setFillColor(HexColor(col))
    c.rect(x,H-y-h,w,h,fill=1,stroke=0)

def rule(y,x=L,x2=R,col=gray):
    rect(x,y,x2-x,.7,col)

def write(x,y,s,size=10,color=ink,b=False,align="left",maxw=None):
    face="Bold" if b else "CN"
    width=fm.stringWidth(s,face,size)
    if maxw and width>maxw:
        raise ValueError((s,width,maxw))
    c.setFont(face,size)
    c.setFillColor(HexColor(color))
    draw={"left":c.drawString,"right":c.drawRightString,"center":c.drawCentredString}[align]
    draw(x,H-y,s)

def para(x,y,s,width=508,size=10.3,step=16.7,color=muted):
    line=""
    for ch in s:
        if fm.stringWidth(line+ch,"CN",size)>width and ch not in "，。！？、）”％":
            write(x,y,line,size,color)
            y+=step
            line=""
        line+=ch
    if line:
        write(x,y,line,size,color)
    return y

def header(n,tag):
    write(L,39,"AGENT MEMORY    /    研究简报",9,teal,True)
    write(R,39,tag,9,muted,False,"right")
    rule(52,col=teal)
    rule(794)
    write(L,813,"本机研究记录     ·     2026.12.12     ·     可复现实验，未经同行评审",8.3,muted)
    write(R,813,str(n).zfill(2)+"    /    02",9,ink,True,"right")

def section(y,n,title):
    write(L,y,n,11,teal,True)
    write(L+27,y,title,13,ink,True)

def table(y,labels,rows,xs,headerh=24,rowh=28):
    rect(L,y,R-L,headerh,ink)
    for i,(lab,x) in enumerate(zip(labels,xs)):
        write(x,y+16,lab,9,white,True,"left" if not i else "right")
    y+=headerh
    for j,row in enumerate(rows):
        if j%2==0:
            rect(L,y,R-L,rowh,"#F0F5F6")
        for i,(v,x) in enumerate(zip(row,xs)):
            write(x,y+rowh*.66,v,10.3,teal if i==len(row)-1 else ink,i==len(row)-1,"left" if not i else "right")
        y+=rowh
    rule(y)
    return y

def page1():
    header(1,"语义撤回    /    检索与推理")
    write(L,92,"撤回一段没读过的对话，答案还有效吗？",21,ink,True)
    write(L,116,"Agent Memory Consistency Under Semantic Retraction",11.5,teal,True)
    para(L,145,"助手把截止日期从 12 月 20 日改到 27 日，相关提醒和草稿都应更新，期间新增的客户资料要保留。更容易漏掉的情况是，一条从未出现在提示词里的记录，也会影响下一次检索。")
    rect(L,181,R-L,86,light)
    write(L+14,205,"一个可复查的例子",10.8,teal,True)
    write(R-14,205,"LongMemEval-S    /    51a45a95",9,muted,False,"right")
    write(L+14,229,"原前五     10   18   36   42   48",11,ink,True)
    write(L+246,229,"撤回第 5 段后     18   26   36   42   48",11,teal,True)
    write(L+14,251,"原有五段内容都没变。语料词频变了，第 26 段取代第 10 段。编号从 0 开始。",9.5,muted)
    section(296,"01","只跟踪原先读过的记录，会漏掉多少变化？")
    s=read("retraction/rank_sensitivity/summary.json")["5"]
    a=s["total"]
    rows=[]
    for key,name in (("bm25","BM25 词法"),("fusion","混合检索"),("bge","固定向量")):
        miss,n=a[key+"_missed"],a[key+"_changed"]
        rows.append([name,f"{n:,}",f"{miss:,}",f"{s[key]['queries'] if key in s else 0} / 470",f"{miss/n:.2%}"])
    table(310,["检索方式","前五变化","其中漏检","涉及问题","漏检占变化"],rows,[L+11,231,322,436,R-11])
    para(L,439,"分母为各检索器的前五变化次数。若分母换成全部 22,419 次整段撤回，混合检索漏检占 1.67%。固定向量结果限于删除，补入新证据时旧的未读记录仍可能进入前五。",size=9.7,step=15)
    section(491,"02","先验证输入与全量重建一致，再计算节省")
    stats=read("retraction/hybrid/summary.json")
    enc=read("retraction/correction_encoding/summary.json")["usage"]
    w=stats["withdraw"]
    a=enc["session"]["tokens"]
    b=enc["passage"]["tokens"]
    table(505,["测量对象","对照","增量处理","变化"],[
        ["检索总耗时 · 整段撤回",f"{w['full_median_ms']/1000:.3f} 秒",f"{w['bounded_median_ms']/1000:.3f} 秒",f"{w['full_median_ms']/w['bounded_median_ms']:.2f} 倍加速"],
        ["编码量 · 538 次更正",f"{a:,}",f"{b:,}",f"减少 {1-b/a:.2%}"],
        ["生成用量 · 24 次办公编辑","2,850","2,850","持平"]],[L+11,312,420,R-11])
    para(L,634,"检索按三轮 CPU 总时间的中位数计。整段与末轮删除合计 43,395 次，增量混合检索选中的会话与片段均与全量一致。编码按有效输入 token 计，对照为重编码整个被编辑会话。",size=9.7,step=15)
    para(L,680,"另在 72 道更正题上，逐 token 前缀复用与全量生成的输出完全一致。相对完整回答缓存，模型少处理 65.23% 的位置。相对 16 token 分块缓存只再减少 1.39%，耗时差异不明确。",size=9.7,step=15)
    rule(720)
    write(L,742,"能说到哪一步",10,teal,True)
    para(L,761,"可以验证受控任务下的可见状态与重建一致。仍需区分回答正确、旧值不再泄露和历史数据彻底擦除。当前没有完整产品排名或 SOTA 结论。",size=9.5,step=14.3)
    c.showPage()

def page2():
    header(2,"腾讯云开发者交流    /    Cube Sandbox")
    write(L,92,"沙盒回滚后，谁决定哪份记忆有效？",21,ink,True)
    para(L,121,"我们把 Cube 用作可以真实回滚的执行环境。宿主保存已提交的记忆版本和内容摘要。恢复出来的文件即使能读，也要与宿主记录核对，再允许 Agent 发布结果。")
    section(170,"01","一次回滚中，四个时刻分别看什么")
    steps=[
        ("保存快照","客机里是旧日期。宿主和客机都保存初始状态。"),
        ("更正或撤回","宿主提交新版本，客机完成同步。旧任务仍可能在运行。"),
        ("回滚并观察","恢复旧快照，暂缓同步。直接读文件看到旧值，控制层拒绝读写。"),
        ("校验后恢复","宿主回写已提交状态，重新读回核对。旧任务返回的结果仍被拒绝。")]
    for j,(tag,desc) in enumerate(steps):
        y=198+j*31
        if j<3:
            rect(L+8,y-1,1,30,gray)
        c.setFillColor(HexColor(teal if j!=2 else orange))
        c.circle(L+8.5,H-y+3,4.5,fill=1,stroke=0)
        write(L+24,y,tag,10.5,ink,True)
        write(L+124,y,desc,9.5,muted,maxw=388)
    v=read("retraction/window_results.json")
    assert len(v["completed"])==v["trials"]==4 and not v["missing"]
    rect(L,312,R-L,72,light)
    for i,(metric,sub) in enumerate((("4 / 4","进入校验后通过"),("15 次","创建失败"),("2 次","恢复失败"),("21 次","启动尝试合计"))):
        x=L+64+128*i
        write(x,342,metric,17,ink if i!=0 else teal,True,"center")
        write(x,366,sub,9.5,muted,False,"center")
    para(L,405,"本地环境为 Windows、WSL2、嵌套 KVM、OpenCloudOS 开发客机与 Cube v0.9.0。四个案例均刻意保留旧副本的读取窗口。前三例在回写后递增版本，第四例改在回写前。重复尝试集中在少数任务上，无法估计生产成功率。",size=9.7,step=15)
    section(474,"02","和记忆组件配合时，能否挡住半写入？")
    para(L,496,"在 Mem0、Graphiti 和 Letta 本地组件上，每次连续写四项，分别在第 1、2、3 项确认后中断。每个组件各做 72 次。两次完整运行的结果相同，下面只列一次。",size=9.7,step=15)
    table(525,["受控中断","直接读到混合状态","控制层拦截","恢复正确","重复写入"],[["216 次","216 次","216 次","216 次","0 次"]],[L+11,264,365,455,R-11],23,26)
    section(610,"03","和 Cube 创作者讨论的三个接口问题")
    for i,t in enumerate(("能否在恢复完成、业务流量放行前，留出一次宿主记忆版本核验？","快照、分叉和恢复是否能提供稳定的实例代次与事件标识，供宿主去重？","若回写已经生效但确认丢失，应用如何核对状态，再决定是否重试？")):
        write(L+2,636+i*25,str(i+1).zfill(2),9.5,teal,True)
        write(L+28,636+i*25,t,10.2,ink,maxw=482)
    rule(714)
    write(L,738,"建议现场演示",10,teal,True)
    para(L,758,"先改截止日期并保存新客户资料，再恢复旧快照。比较直接读文件与经控制层读取的结果，最后让旧任务尝试提交。外部已发出的邮件需要单独处理。",size=9.5,step=14.3)
    c.showPage()

page1()
page2()
c.save()
