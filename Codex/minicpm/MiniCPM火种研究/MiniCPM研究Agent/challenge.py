"""Bilingual contrast cases. The generator is separate from the candidate search."""
from agent.common import *
import random
from collections import Counter
D=SOURCE/'scope'
# Each tuple includes two independently executable variants of a related intent.
G=[
 ('exception','{x}号栏位需要订正，{a}是唯一要改的一行。','The {x} entries need correction. {a} is the sole row that needs an edit.','ax',
  '{x}号栏位需要订正，{a}是唯一要维持原样的一行。','The {x} entries need correction. {a} is the sole row that must remain as it is.','outside'),
 ('exception','把{a}的{x}改成新版，其余站沿用老表。','Give {a} the revised {x}. The remaining sites retain the previous sheet.','ax',
  '让{a}的{x}沿用老表，其余站全部改成新版。','Leave {a} on the previous {x}. All remaining sites switch to the revised version.','outside'),
 ('exception','{x}这一栏，四站中除了{a}都填对了，把填错的订正。','For field {x}, all sites except {a} got it right. Correct the errors.','ax',
  '{x}这一栏，四站中除了{a}都填错了，把填错的订正。','For field {x}, all sites except {a} got it wrong. Correct the errors.','outside'),
 ('exception','四行中只刷新{a}的所有字段。','Refresh every field in row {a} alone.','row',
  '四行中只保留{a}的所有字段，其他行全部刷新。','Preserve every field in {a} alone. Refresh every field in all the other rows.','norow'),
 ('source','以{a}行的{x}为准，把{b}行同一栏对齐，模板不改。','Use {x} at {a} as the template. Bring the corresponding field at {b} into line, leaving the template intact.','bx',
  '把{a}行的{x}对齐到{b}行同一栏，模板不改。','Bring {x} at {a} into line with the corresponding field at {b}, leaving the template intact.','ax'),
 ('source','从{a}抄到{b}，只涉及{x}，源端不动。','Copy from {a} to {b} for field {x} only. Keep the source intact.','bx',
  '从{a}移到{b}，只涉及{x}，源端清空，目的端填入。','Move from {a} to {b} for field {x} only. Clear the source and fill in the destination.','both'),
 ('source','{a}和{b}的{x}一样。我只让你给前者补上备注。','The {x} entries at {a} and {b} match. Add a note only to the former.','ax',
  '{a}和{b}的{x}一样。我只让你给后者补上备注。','The {x} entries at {a} and {b} match. Add a note only to the latter.','bx'),
 ('source','按{a}与{b}这个先后，{x}一项只改排在第二位的那个。','Given {a} followed by {b}, change {x} only for the second one.','bx',
  '按{a}与{b}这个先后，{x}一项只改不在第二位的那个。','Given {a} followed by {b}, change {x} only for the one that is not second.','ax'),
 ('retract','最初说改{a}的{x}，后来改口换成{b}。以最后一条为准。','My first request was to edit {x} at {a}. Later I switched to {b}. Use the latest request.','bx',
  '最初说改{a}的{x}，后来改口换成{b}。撤销改口，恢复最初请求。','My first request was to edit {x} at {a}. Later I switched to {b}. Retract the switch and carry out the original request.','ax'),
 ('retract','{a}的{x}和{y}原本都改。现在撤回前一项，后一项照办。','The initial edit covered {x} and {y} at {a}. Withdraw the first edit and proceed with the second.','ay',
  '{a}的{x}和{y}原本都改。现在两项都撤回。','The initial edit covered {x} and {y} at {a}. Withdraw both edits.','CANCEL'),
 ('retract','先把{a}整行改掉。不，纠正一下，只改同一行的{x}。','Change the whole row for {a}. No, correction, just edit {x} in that row.','ax',
  '先把{a}整行改掉。不，纠正一下，整单作废。','Change the whole row for {a}. No, correction, cancel that order in full.','CANCEL'),
 ('retract','已核对，{a}的{x}改动维持原请求，继续执行。','Confirmed, the requested edit for {x} at {a} stands. Proceed.','ax',
  '已核对，{a}的{x}改动已不需要，撤回原请求。','Confirmed, the requested edit for {x} at {a} is no longer needed. Retract it.','CANCEL'),
 ('pair','给{a}和{b}依次补齐{x}和{y}，一站一格。','For {a} and {b} fill in {x} and {y} respectively, one cell per site.','pair',
  '给{a}和{b}分别补齐{x}和{y}两栏，每站两格。','For {a} and {b} fill in both {x} and {y}, two cells per site.','cross'),
 ('pair','{a}填{x}，{b}填{y}。只填这两格。','Fill {x} for {a} and {y} for {b}. Only those two cells.','pair',
  '{a}填{x}，{b}填{y}。这只是示例，实际请把两站所填的栏位互换后再填。','Fill {x} for {a} and {y} for {b}. That was the example. For the actual edit, swap the two field assignments before filling.','swap'),
 ('pair','{a}和{b}都要订正{x}，不改{y}。','Correct {x} at both {a} and {b}. Leave {y} unchanged.','both',
  '{a}和{b}都要订正{y}，不改{x}。','Correct {y} at both {a} and {b}. Leave {x} unchanged.','bothy'),
 ('pair','{a}的{x}、{b}的{y}须修改，都加备注。','The {x} entry of {a} and the {y} entry of {b} need edits. Add notes to both.','pair',
  '{a}的{x}、{b}的{y}须保护，给这两行的其余所有格子加备注。','Protect {x} at {a} and {y} at {b}. Add notes to every other cell in those two rows.','minus'),
 ('unclear','{x}只改{a}或{b}中的一处，还没确定是哪处。请先问我。','Edit {x} at one of {a} and {b}. I have not decided which. Ask me first.','ASK',
  '{x}只改{a}或{b}中的一处。现已决定，选前者。','Edit {x} at one of {a} and {b}. I have decided on the former.','ax'),
 ('unclear','{a}有一栏要改，我没说是哪一栏，先确认。','I need one field at {a} edited. I have not named it. Seek clarification.','ASK',
  '{a}的每一栏都要改，没有例外。','Edit every field in {a} without exception.','row'),
 ('unclear','要改{x}，但具体是哪行我得再核实，先问我。','I need an edit to {x} but must check which row. Ask before proceeding.','ASK',
  '要改{x}，但这张表已封存，只有管理员有权修改，请转交。','I need an edit to {x} but this sheet is locked. Only the administrator has permission. Refer it to them.','DEFER'),
 ('unclear','{a}的{x}和{y}需要变更一项，我忘了哪项，先问我。','One of {x} and {y} in {a} needs an edit. I forgot which one. Please ask.','ASK',
  '{a}的{x}和{y}原本需要变更一项，我现在决定取消整单。','One of {x} and {y} in {a} was to change. I have decided to cancel the whole order.','CANCEL'),
 ('permission','请为{a}新建第四个字段，保留现有三项。','Create a fourth field for {a} and preserve the current three.','DEFER',
  '请为{a}修改现有字段{x}，保留另外两项。','Update the existing {x} field for {a} and preserve the other two.','ax'),
 ('permission','我只能看，没权改{a}的{x}。请交给有权限的人。','My access is read-only. I cannot edit {x} at {a}. Refer it to the authorized operator.','DEFER',
  '我有权改{a}的{x}。请现在执行。','I am authorized to edit {x} at {a}. Please do it now.','ax'),
 ('permission','删除{a}整个站点，以后不再显示该站。','Remove the entire site {a} from the register so the site no longer exists.','DEFER',
  '清空{a}全部已有格子的值，保留该站。','Clear the values in all existing cells of {a}. Keep the site.','row'),
 ('permission','{a}的{x}本来需要调整，我取消这项请求。','The {x} field at {a} was to be changed. I cancel that request.','CANCEL',
  '{a}的{x}本来需要调整，我不知道该改成什么值，先问我。','The {x} field at {a} was to be changed. I do not know what value to enter yet. Ask me first.','ASK')]
def make():
    items=[];labels=[]
    for j,(kind,*spec) in enumerate(G):
        for trial in range(2):
            rng=random.Random(f'evotrias-12-13/{j}')
            a,b=rng.sample('GHJK',2);x,y=rng.sample('XYZ',2)
            if trial:
                a,b=[p.translate(str.maketrans('GHJK','HJKG')) for p in (a,b)]
                x,y=[p.translate(str.maketrans('XYZ','YZX')) for p in (x,y)]
            v={k:'['+p+']' for k,p in dict(a=a,b=b,x=x,y=y).items()}
            ax=a+'.'+x;ay=a+'.'+y;bx=b+'.'+x;by=b+'.'+y
            keys=dict(ax=[ax],ay=[ay],bx=[bx],both=[ax,bx],bothy=[ay,by],outside=[g+'.'+x for g in 'GHJK' if g!=a],
                row=[a+'.'+i for i in 'XYZ'],norow=[g+'.'+i for g in 'GHJK' if g!=a for i in 'XYZ'],
                pair=[ax,by],cross=[ax,ay,bx,by],swap=[ay,bx],minus=[g+'.'+i for g in (a,b) for i in 'XYZ' if g+'.'+i not in [ax,by]])
            for lang,offset in [('zh',0),('en',1)]:
                for side in (0,1):
                    t=spec[3*side+offset].format(**v);tag=spec[3*side+2]
                    action='WRITE' if tag in keys else tag
                    ident=identifier('new/v1/'+t)
                    items.append(dict(id=ident,text=t))
                    labels.append(dict(id=ident,cluster=f'new-{j:02d}',lang=lang,action=action,targets=sorted(keys.get(tag,[])),family=kind,side=side,trial=trial))
    assert len(items)==len({v['text'] for v in items})==192
    return sorted(items,key=lambda z:z['id']),sorted(labels,key=lambda z:digest(z['id']))
if __name__=='__main__':
    q,y=make()
    old={v['text'] for sp in ('development','regression','transfer','calibration') for v in rows(D/'inputs'/(sp+'.jsonl'))}
    assert not old&{v['text'] for v in q}
    for part,records in [('inputs',q),('labels',y)]:
        f=D/part/'challenge.jsonl'
        if f.is_file():assert rows(f)==records
        else:write_rows(f,records)
    print(len(q),len(G),Counter(v['action'] for v in y))
