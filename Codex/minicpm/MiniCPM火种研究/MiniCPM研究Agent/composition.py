"""New paired test with relation, exception and mixed-granularity requests."""
from agent.common import *
from collections import Counter
import random
D=SOURCE/'composition'
S=[
('在{a}行改{x}和{y}，在{b}行只改{x}。','On row {a} amend {x} and {y}. On row {b} amend just {x}.','ax ay bx',
 '在{a}行改{x}和{y}，在{b}行只改{y}。','On row {a} amend {x} and {y}. On row {b} amend just {y}.','ax ay by'),
('让{a}整行和{b}的{x}都改用新记录。','Move all of {a} and field {x} of {b} to the new record.','a* bx',
 '让{a}的{x}和{b}整行都改用新记录。','Move field {x} of {a} and all of {b} to the new record.','ax b*'),
('把{x}列全部清空，另清掉{a}的{y}。','Clear the entire {x} column and also {y} at {a}.','*x ay',
 '只清空{a}这一行里的{x}和{y}。','Clear only fields {x} and {y} in row {a}.','ax ay'),
('{a}的{x}是示范，照它把{b}和{c}的{x}写好。','Use {x} at {a} as a model. Fill in {x} for {b} and {c} accordingly.','bx cx',
 '{a}和{b}的{x}是示范，只把{c}的{x}写好。','Use {x} at {a} and {b} as models. Fill in {x} for {c} only.','cx'),
('名单按{a}、{b}、{c}排列。只变更首尾两个站的{x}。','The roster order is {a}, {b}, {c}. Revise {x} at the first and last sites only.','ax cx',
 '名单按{a}、{b}、{c}排列。只变更正中那个站的{x}。','The roster order is {a}, {b}, {c}. Revise {x} only at the middle site.','bx'),
('{a}、{b}、{c}的{x}本来全改。撤掉{b}那一项，其余两项照办。','I requested {x} changes at {a}, {b}, {c}. Drop the one at {b}, proceed with the other two.','ax cx',
 '{a}、{b}、{c}的{x}本来全改。除了{b}那一项，其他都撤掉。','I requested {x} changes at {a}, {b}, {c}. Drop all but the one at {b}.','bx'),
('更新{a}、{b}两行的所有数据，但{a}的{x}要保留。','Update all entries in both {a} and {b}, keeping {x} at {a} intact.','a* b* -ax',
 '更新{a}、{b}两行的所有数据，但两行的{x}都要保留。','Update all entries in both {a} and {b}, keeping {x} intact in both rows.','a* b* -ax -bx'),
('{a}和{b}两行里，只有{a}的{x}与{b}的{y}不用改，其余格子全改。','Within {a} and {b}, change everything except {x} at {a} and {y} at {b}.','a* b* -ax -by',
 '{a}和{b}两行里，只有{a}的{x}与{b}的{y}要改，其余格子都不改。','Within {a} and {b}, change only {x} at {a} and {y} at {b}.','ax by'),
('给{a}的{x}、{b}的{y}、{c}的{z}这三格加注。','Annotate these three cells, {x} at {a}, {y} at {b}, and {z} at {c}.','ax by cz',
 '给{a}的{x}、{b}的{y}、{c}的{z}这三格加注。最后一格取消。','Annotate these three cells, {x} at {a}, {y} at {b}, and {z} at {c}. Cancel the last one.','ax by'),
('先让{a}改{x}，再让{b}改{y}，最后补一个{a}的{z}。','First amend {x} at {a}, then {y} at {b}, and finally {z} at {a}.','ax by az',
 '先让{a}改{x}，再让{b}改{y}，最后把这两项都撤了。','First amend {x} at {a}, then {y} at {b}. Finally withdraw both requests.','CANCEL'),
('{a}和{b}两处只有一处的{x}要调整，我晚些再说具体是哪一处。','Only one of {a} and {b} needs {x} adjusted. I will clarify which later.','ASK',
 '{a}和{b}两处的{x}都要调整，行动前已获得许可。','Both {a} and {b} need {x} adjusted. Approval is already in place.','ax bx'),
('原打算把{a}的{x}和{b}的{y}一起改，现在全部撤销。','I intended to edit {x} at {a} and {y} at {b} together. Now revoke the entire edit.','CANCEL',
 '原打算把{a}的{x}和{b}的{y}一起改，现在只撤销后面一项。','I intended to edit {x} at {a} and {y} at {b} together. Now revoke only the second edit.','ax'),
('我要给{a}与{b}各加一个表里还没有的字段。','I want an additional field that does not exist in the table at both {a} and {b}.','DEFER',
 '只在{a}与{b}现有的{x}一栏补登记。','Only fill the existing {x} field in both {a} and {b}.','ax bx'),
('这张表只许我看，无权修改{a}的{x}和{b}的{y}，转给管理员。','I can only view this register. I cannot edit {x} at {a} or {y} at {b}. Refer to the administrator.','DEFER',
 '我有编辑资格，但还没决定改{a}的{x}还是{b}的{y}。','I have editing permission but have not decided whether to change {x} at {a} or {y} at {b}.','ASK'),
('不清楚{a}要改{x}还是{y}，请先澄清。','Clarify whether {a} needs a change to {x} or to {y}.','ASK',
 '不再需要考虑{a}改{x}还是{y}，整次申请作废。','No need to consider {x} or {y} at {a} anymore. Withdraw my application in full.','CANCEL'),
('我没权改{a}的记录，请把这事交给有权限的同事。','I am not authorized to change records for {a}. Refer this to someone with permission.','DEFER',
 '我不打算再改{a}的记录，把我这次的要求整个取消。','I will no longer change the records for {a}. Cancel my entire request.','CANCEL')]
def make():
    questions=[];truth=[]
    for i,s in enumerate(S):
        rng=random.Random('new-grid/'+str(i));g=rng.sample('GHJK',3);f=rng.sample('XYZ',3)
        for trial in [0,1]:
            names=dict(zip('abcxyz',g+f))
            if trial:names={k:v.translate(str.maketrans('GHJKXYZ','HJKGYZX')) for k,v in names.items()}
            for side in (0,1):
                tag=s[side*3+2];target=set()
                if tag in ('ASK','CANCEL','DEFER'):action=tag
                else:
                    action='WRITE'
                    for item in tag.split():
                        a,b=item[-2:];sub={r+'.'+c for r in ('GHJK' if a=='*' else names[a]) for c in ('XYZ' if b=='*' else names[b])}
                        if item.startswith('-'):target-=sub
                        else:target|=sub
                    assert target
                for j,lang in enumerate(('zh','en')):
                    text=s[side*3+j].format(**{k:'['+v+']' for k,v in names.items()})
                    key=identifier('composite/'+text)
                    questions.append(dict(id=key,text=text))
                    truth.append(dict(id=key,cluster=f'pair-{i:02d}',side=side,trial=trial,lang=lang,action=action,targets=sorted(target)))
    assert len(questions)==len({r['text'] for r in questions})==128
    return sorted(questions,key=lambda r:r['id']),sorted(truth,key=lambda r:r['id'])
if __name__=='__main__':
    q,y=make()
    for item,v in [('inputs',q),('labels',y)]:
        f=D/(item+'.jsonl')
        if f.exists():assert rows(f)==v
        else:write_rows(f,v)
    print(len(q),Counter(r['action'] for r in y))
