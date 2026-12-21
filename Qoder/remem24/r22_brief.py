"""Single-page stage report built from R21/R22 metrics. No personal, credential or public benchmark data."""
from pathlib import Path
import json,fitz,hashlib,zipfile,io
import numpy as np

R=Path('runs');load=lambda s:json.loads((R/s).read_bytes())

def report():
    t=load('R21/amd15/metrics.json');c=load('R22/stronger_controls.json')['scores'];b=load('R22/exact.json');a=load('R22/amd15/metrics.json');old=t['arms']
    assert t['passed'] and not a['passed'] and b['prior']['2']['wrong_rule']==192
    doc=fitz.open();p=doc.new_page(width=610,height=840);black='#132B37';teal='#006D66';blue='#28566B';red='#A14828';muted='#445E6C';light='#E3ECEC'
    def rgb(s):return tuple(int(s[i:i+2],16)/255 for i in (1,3,5))
    def box(x,y,w,h,color):p.draw_rect((x,y,x+w,y+h),color=None,fill=rgb(color),overlay=True)
    for font,ff in [('CN','msyh.ttc'),('BN','msyhbd.ttc')]:p.insert_font(fontname=font,fontfile='C:/Windows/Fonts/'+ff)
    def tx(x,y,text,sz=10,col=black,bold=False,end=581):
        f='BN' if bold else 'CN';w=p.insert_text((x,y),text,fontsize=sz,fontname=f,color=rgb(col));assert w>0
        spans=p.get_text('dict')['blocks'][-1]['lines'][-1]['spans'];assert max(s['bbox'][2]for s in spans)<end+1,(text,spans[-1]['bbox'])
    box(0,0,610,7,teal);tx(32,36,'智能体记忆研究   /   R21—R22    ·    机制验证',10,teal,True);tx(443,36,'2026.12.18    /    01',10,muted)
    tx(32,76,'三次反馈能让助手学会什么？',23,black,True)
    tx(32,103,'在只有一个条件决定操作时，提取这个条件优于直接追加记录。',12,black,True)
    tx(32,123,'更强的字词匹配也能取得相近成绩。涉及多个条件时，三次反馈不足以确定规则。',10.6,muted)
    box(32,141,546,1,light);tx(32,164,'01    重述迁移：五个新组合必须全部答对',12,teal,True)
    tx(32,185,'同一个任务有三项独立条件，每项有两种状态。系统先选三种组合，用户只确认操作，不说明理由。',9.6)
    tx(32,202,'将每条描述换一种说法，再测没拿过反馈的五种组合。40 份材料各有 3 条规则，反转代号不重复计数。',9.6)
    tx(32,229,'处理方式',9,muted,True);tx(233,229,'全对的规则数（共 120 条）',9,muted,True);tx(477,229,'答对次数 / 600',9,muted,True)
    bars=[('旧领域记录',old['prior']['complete'],old['prior']['cases']),('直接追加三条反馈',old['append']['complete'],old['append']['cases']),('提取条件后用 15B 判断',old['learned']['complete'],old['learned']['cases']),('提取条件后逐句匹配（事后）',c['evidence_only']['complete'],c['evidence_only']['hits'])]
    for j,(title,full,hits) in enumerate(bars):
        y=253+25*j;color=[muted,blue,teal,red][j];tx(32,y,title,10.1,color,j>=2);box(233,y-8,163,8,light);box(233,y-8,163*full/120,8,color);tx(409,y,str(full),10.5,color,True);tx(500,y,str(hits),10.5,color,True)
    box(32,345,546,66,'#F0F6F5');tx(43,364,'提取条件相对追加记录：+62.5 个百分点，同时 95% 区间为 +54.2 至 +70.0。',10.1,teal,True)
    tx(43,382,'新组合里改对 171 次、改错 3 次。旧组合换说法后，两者都答对 356/360，各有 4 次独自答对。',9.4)
    tx(43,399,'与事后逐句匹配相比，15B 低 2.5 个百分点，探索性区间跨零。不能把收益归因于模型规模。',9.4)
    tx(32,441,'02    反例：只记住“已经审批”可能导致提前发布',12,red,True)
    tx(32,463,'假设只有审批通过且到了生效日才能发布。已有三次反馈可以同时支持两条相互冲突的规则：',9.8)
    tx(43,485,'已审批即发布',10.3,blue,True);tx(182,485,'或',9.6,muted);tx(212,485,'已审批且到了生效日才发布',10.3,teal,True)
    tx(32,507,'只有补问“已审批，但日期还没到”这类分歧案例，才能识别漏掉的条件。',10)
    tx(32,530,'穷举 30 种双条件规则和 8 种取样设计：旧算法有 192/240 次写错规则，另 48 次放弃判断。',9.75)
    tx(32,547,'允许最多两项条件起作用时，38 种可能规则最多问 6 次即可分清。允许任意三项交互时则可能要问全 8 次。',9.45)
    tx(32,580,'03    升级规则推断后，仍要验证能否读懂新表述',12,teal,True)
    tx(32,602,'给出 320 条重述，让模型一次选出三项条件的联合状态。15B 选对 61 条，逐句一一匹配选对 316 条。',9.65)
    tx(32,620,'将相同状态用于 30 种双条件规则，未问操作全部正确的次数分别为 374/1,200 和 1,184/1,200。',9.65)
    tx(32,638,'这是同一批材料的反复模拟，不是 1,200 个独立任务。规则推断正确，并不保证助手能读对自然语言。',9.65)
    box(32,658,546,1,light);tx(32,684,'结论边界',10.2,black,True)
    tx(32,704,'合成材料，显式提供分句和候选场景，反馈无噪声。旧主题经过多轮诊断，重述由独立会话生成，未经人工盲审。',9.05,muted)
    tx(32,721,'R21 按 40 份材料、四个来源分层配对重抽 20,000 次。事后更强对照未参与预设门槛。不是公开榜单成绩。',9.05,muted)
    tx(32,749,'设备与复核',10.2,black,True)
    tx(32,768,'AMD Radeon gfx1100 48GB  ·  MiniCPM5-15B-A2.5B，BF16  ·  权重冻结，云端不接收新任务答案。',9.3,muted)
    tx(32,786,'复算入口：python replay22.py   /   包含脱敏合成材料、实验协议、结果封存和逐项计分。',9.3,muted)
    box(32,803,546,1,light);tx(32,822,'阶段报告   /   受控条件下的反馈学习，不代表真实用户部署效果',8.9,teal,True)
    doc.subset_fonts();body=doc.tobytes(garbage=4,deflate=True);doc.close();check=fitz.open(stream=body,filetype='pdf');txt=check[0].get_text();assert '116' in txt and '119' in txt and '结论边界' in txt
    for name,contents in [('R21-R22-stage.pdf',body),('R21-R22-stage.png',check[0].get_pixmap(matrix=fitz.Matrix(1.12,1.12)).tobytes('png'))]:
        p=R/name
        if not p.exists():p.write_bytes(contents)
    print('report',len(body),len(txt))
if __name__=='__main__':report()
