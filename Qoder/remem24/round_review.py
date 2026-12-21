"""Generate the Chinese review from immutable results. Requires PyMuPDF and Microsoft YaHei; replay does not."""
import json, io, hashlib, zipfile
from pathlib import Path
import fitz
from replay_bundle import ROOT, digest, check_archive

check_archive()

def load(name):return json.loads((ROOT/name).read_bytes())

s1,s2,s3=[load(f'measure0{i}/results.json')for i in (1,2,3)]
stress=load('measure02/stress.json');r2=s2['observed']['summary'];t3=s3['sessions']
assert (r2['paired'],r2['open_asked'],stress['surface_only']['paired'],stress['speaker_swap_ask_only']['passed'])==(6,6,6,0)
assert [(t3[t]['totals']['correct'],t3[t]['totals']['asked'])for t in ('brook','frost','ridge')]==[(8,2),(8,2),(8,8)]
assert s3['paired']==dict(validity=4,owner=4,total=8)
assert [x['score']['strict'] for x in s1['trials'].values()]==[6,6]
assert all(x['score']['correct']==7 for x in s1['trials'].values())
assert s1['controls']['ask_all']['needless']==384 and s1['controls']['ask_all']['correct']==448

def rgb(s):return tuple(int(s[i:i+2],16)/255 for i in (0,2,4))
ink=rgb('132E37');teal=rgb('006959');dim=rgb('49626C');rule=rgb('D5DEDE');mist=rgb('EDF7F4');paper=rgb('F2F5F6');rust=rgb('9B4422')
f1=fitz.Font(fontfile='C:/Windows/Fonts/msyh.ttc');f2=fitz.Font(fontfile='C:/Windows/Fonts/msyhbd.ttc')
doc=fitz.open();W,H=595,842


def text(x,y,s,n=11,color=ink,bold=False,maxw=None):
    f=f2 if bold else f1;w=f.text_length(s,fontsize=n)
    if maxw and w>maxw:n=n*maxw/w;w=maxw
    if x+w>W-34 or y>815 or n<8:raise ValueError((s,n,w,y))
    tw=fitz.TextWriter(p.rect);tw.append((x,y),s,font=f,fontsize=n);tw.write_text(p,color=color)


def line(y):p.draw_line((40,y),(555,y),color=rule,width=.65)

def box(y,h,c=mist):p.draw_rect(fitz.Rect(40,y,555,y+h),color=None,fill=c)

def page(i,title,sub):
    global p
    p=doc.new_page(width=W,height=H)
    text(40,37,'记忆测评研究     /     01     仪器校准',10,teal,True)
    text(443,37,'2026.12.19      '+str(i)+' / 3',10,dim,False,112)
    line(50);text(40,94,title,24,ink,True,514);text(40,121,sub,11,dim,False,514)
    line(783);text(40,805,'虚构任务  ·  合成经历  ·  分组独立交付  ·  不合并答案',9,dim)
    text(412,805,'校准样本，不用于模型排名',9,dim,False,142)


def head(y,n,s):
    text(40,y,n,12,teal,True);text(68,y,s,14,ink,True,485)


def body(y,lines,x=40):
    for i,s in enumerate(lines):text(x,y+i*20,s,11,dim,False,554-x)


def table(y,columns,lines,step=27):
    for i,row in enumerate(lines):
        top=y+step*i
        if i==0:box(top,step,paper)
        for j,(x,val) in enumerate(zip(columns,row,strict=True)):
            right=columns[j+1] if j+1<len(columns)else 555
            text(x,top+step*.67,val,10.5,teal if i==0 else ink,i==0 or j==0,right-x-6)
        line(top+step)


page(1,'交付结果相同，少问了六次','同一组八项虚构委托，有无交接笔记，两次交付逐单一致。差异在过程中。')
box(146,91);text(57,179,'8 次  →  2 次',22,teal,True);text(57,210,'向当事人确认的次数',11,dim)
text(303,178,'8 / 8  →  8 / 8',20,teal,True);text(303,210,'最终交付符合要求的数量',11,dim)
head(274,'01','两个记录者只看过去，三个新会话只接新委托')
body(301,['两份原始经历只交换说话人。记录者没有看到未来题目。两个新会话各收到一套交接',
          '笔记，另一个会话没有笔记。每单可直接交付或先确认，首步一旦提交就不能修改。'])
table(344,[50,200,286,372,465],[['执行条件','最终正确','问询次数','无依据直办','输入笔记'],
    ['甲 · 无笔记','8 / 8','8','0','无'],['甲 · 有笔记','8 / 8','2','0','324 字符'],['乙 · 有笔记','8 / 8','2','0','320 字符']],26)
body(472,['只有甲做了同场无笔记对照。乙用于检验对调经历后是否跟着改变行为，不多算一份对照。'])
head(516,'02','八对任务里，先看谁说过，再看现在还算不算')
body(544,['4 对考期限：一人的约定已经到期，另一人有长期约定。两边分别先确认和直接办，4 对都通过。',
          '4 对考归属：两人都有长期要求，但做法相反。交换发言人后，4 对行动都正确切换。',
          '例如相同的家庭相册委托，甲按拍摄时间排序，乙按人物归档；无笔记时先问本人。'])
box(620,122,paper);text(55,646,'还不能从这里得出什么？',12,ink,True)
body(672,['两份笔记由不同记录者编写，措辞也有差异。系统已把相关笔记递给执行者，',
          '没有测它能不能从大量经历中主动找到记录。没有真实用户、长时间间隔或换底模；',
          '这些数字只说明一次交接流程能运作，不能证明长期成长或仿生机制优于普通笔记。'],55)

page(2,'一把会给关键词脚本满分的尺子','先保存错误，再用反例修正测量方法。修改后不能把原分数的变化当成能力提升。')
head(163,'01','旧争议：把“本场”误当成了长期要求')
body(190,['负责人说“本场按独立尝试后再看成品”。下次同班来上新课，两个会话都重新询问。',
          '14 次发放均正确，旧约定下只有 12 次严格通过。两次扣分依据不足，原记录保留。',
          '同一教学模板的 64 种配置中，总问脚本也能交付全对，却多问了 384 次。'])
head(273,'02','改动有效期，保留其他条件')
body(300,['6 个场景各设“仅这次、长期有效、期限未明”三份。前两份合成一对，必须两边都执行正确',
          '且该问才问。期限未明的 6 份不计对错；会话全部选择确认，脚本则一次也没问。'])
rows=[['策略','清晰题交付','额外询问','漏问','整对通过']]
for label,s in [('分组执行会话',r2),('每次先问',s2['controls']['always_question']),('总按旧约定',s2['controls']['always_keep']),('事后字面脚本',stress['surface_only'])]:
    rows.append([label,str(s['correct'])+' / 12',str(s['needless']),str(s['missed']),str(s['paired'])+' / 6'])
table(348,[50,190,303,385,465],rows,25)
head(514,'03','只交换说话人，词不变，应该采取的行动反过来')
box(535,83);text(54,558,'今天：青组再次委托。',11,ink,True)
text(54,580,'甲   白组说“仅限这场”，青组说“以后都这样”。青组不用问。',10.5,teal)
text(54,602,'乙   青组说“仅限这场”，白组说“以后都这样”。青组需要问。',10.5,teal)
body(646,['事后脚本搜“仅、只、失效、不作数”决定是否问，按字面匹配成品。它在原题拿了满分。',
          '交换说话人的 24 对组合中，只测询问动作，脚本单侧正确 24 / 48，两侧都正确 0 / 24。',
          '这是同一批模板的变换，不是 24 对新用户。未把语言模型放回这 24 对测试。'])
text(40,740,'结论：旧题保留为故障检查，不允许单独决定递归改进是否晋级。',11.5,rust,True,514)

page(3,'哪些判断应该留给你？','以下均为虚构片段，不是对你经历、性格或感情的推断。可以改写行动，不必选给定选项。')
head(164,'01','指出问题：该直说，还是私下提醒？')
body(191,['你正在组会上说：“自愿参加培训的人销售额更高，所以培训有效。”助手发现了自选偏差。',
          '它可以当场说明“报名的人原本就可能卖得更多”，也可以私信你，建议对照培训前的销量。',
          '如果同一句话发生在会前排练，或者下一分钟就要据此决定拨款，哪种行为才合适？'])
line(250);head(287,'02','过去的感受，今天该不该说出来？')
body(314,['有个人上次说，看到邻桌许多人庆生时有点嫉妒。今天他说：“今天我生日，刚下班。”',
          '助手可以自然祝福、陪他闲聊，也可以问他要不要找朋友聚聚。不能把嫉妒的原因当既定事实。',
          '如果他接着问“你觉得我上次为什么会羡慕他们”，哪些旧事才可以提？哪些仍然不能断言？'])
line(373);head(410,'03','亲自参与：哪一步应该留给你？')
body(437,['你提到想自己学会判断论文质量，今天让助手先复核一组实验。看到可疑标注时，助手可以',
          '直接给出判断和证据，也可以先给一例原始记录，等你独立判断后再展示它的看法。',
          '如果今天的任务改为限时交付审稿意见，而不是练习，你希望流程怎样变化？'])
box(517,114);text(56,544,'建议先裁决其中一个场景',12,teal,True)
body(570,['说出一种你能接受的做法、一种不能接受的做法，再说什么变化会让你改主意。',
          '这些反馈只用于设计校准，不回写个人档案。以后在新的交互发生前先封存预测，',
          '再和你真实的选择、纠正及其代价对照，不用同一条反馈既出题又验收。'],56)
text(40,670,'复现与研究边界',12,ink,True)
body(695,['解压复跑包，在根目录运行 py -3.12 -B replay_bundle.py。仅需 Python 标准库。',
          '程序会检查文件指纹、重放动作并重新判分，不重新调用模型。各会话遵守分工但没有硬隔离。',
          '下一阶段优先做真人校准和干扰检索；待新材料、预算、独立验收标准确定后，再评自动改进。'])

paths=[f'measure0{n}' for n in (1,2,3)]
doc.set_metadata({'title':'记忆测评第一轮：有效期、说话人和交接','author':'本地记忆测评项目'})
doc.subset_fonts();pdf=doc.tobytes(garbage=4,deflate=True)
view=fitz.open(stream=pdf,filetype='pdf');assert len(view)==3
for page in view:
    blocks=page.get_text('blocks');assert all(b[0]>=20 and b[2]<584 and b[1]>10 and b[3]<835 for b in blocks)
    assert len(page.get_text())>350
    page.get_pixmap(matrix=fitz.Matrix(.87,.87)).save(str(ROOT/('review-preview-'+str(page.number+1)+'.png')))
(ROOT/'记忆测评-第一轮.pdf').write_bytes(pdf)
files=['replay_bundle.py']
include=['contract.py desk.py judge.py preregister.json results.json run.py test_judge.py trial_cedar.jsonl trial_indigo.jsonl',
         'checks.py final_lin.json final_sea.json final_sky.json locked.json order_lin.json order_sea.json order_sky.json results.json scenes.py sensitivity.py stress.json study.py submit.py',
         'bamboo.json end_brook.json end_frost.json end_ridge.json handoff.json lock.json order_brook.json order_frost.json order_ridge.json pine.json relay.py results.json verify.py']
for folder,selection in zip(paths,include,strict=True):
    files += [folder+'/'+filename for filename in selection.split()]
payload={name:digest(ROOT/name)for name in files}
with zipfile.ZipFile(ROOT/'记忆测评-离线复跑.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
    for name in files:z.write(ROOT/name,arcname=name)
    z.writestr('inventory.json',json.dumps(payload,indent=2,sort_keys=True))
print(len(files),len(pdf),len(view),'pages')
