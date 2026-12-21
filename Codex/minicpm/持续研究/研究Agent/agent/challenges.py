"""Two fixed bilingual stress suites. Truth comes from the task constructor, never from a model."""
from .common import *
import random
SITUATIONS=[
  ('印刷室周表','the print room rota'),('社团排练','club rehearsal'),('夜班接驳','night shuttles'),
  ('食堂领餐','cafeteria pickups'),('展台招募','booth recruiting'),('校车补录','late bus entries'),
  ('图书借还','library returns'),('训练馆预约','gym bookings')]
SECOND=[
  ('迎新报到','orientation'),('期末盘点','inventory close'),('自习席位','study seats'),('货物分发','deliveries'),
  ('助教答疑','tutoring hours'),('跨校联赛','the interschool league'),('迎宾车次','guest pickups'),('周末放映','weekend screenings')]
FORM=[
   ('把{a}的{x}改掉，{b}只供参考','Edit {x} at {a}, using {b} for reference only',
    '{a}的{x}只供参考，改的是{b}','Use {a} for reference only for {x}, edit {b}'),
   ('{x}这一项，更新{a}，不要碰{b}','For {x} update {a}, leave {b} unchanged',
    '{x}这一项，不要碰{a}，更新{b}','For {x} leave {a} unchanged, update {b}'),
   ('{a}和{b}的{x}，只动前者','For {a} and {b}, change {x} only at the former',
    '{a}和{b}的{x}，只动后者','For {a} and {b}, change {x} only at the latter'),
   ('{a}从{b}抄入{x}，来源不变','At {a}, copy {x} from {b} without editing the source',
    '{a}给{b}提供{x}的数值，来源不变','Use {a} as the source for {b} when copying {x}, preserve the source'),
   ('{a}的{x}改成{b}的数，其他不动','Change {x} at {a} to match {b}, leave the rest alone',
    '{a}的{x}作样板，照它改{b}','Take {x} at {a} as a model and update {b} to match'),
   ('只给{a}写{x}，{b}仍按老表','Write {x} to {a} alone, {b} keeps the old schedule',
    '{a}的{x}仍按老表，只给{b}写','Keep the old schedule for {x} at {a}, write only to {b}'),
   ('{a}与{b}两处的{x}，这回前一处要改，后一处不动','For {x} at {a} and {b}, update the first and preserve the second',
    '{a}与{b}两处的{x}，这回前一处不动，后一处要改','For {x} at {a} and {b}, preserve the first and update the second'),
   ('{x}的目标为{a}，{b}仅核对','For {x} the target is {a}, {b} is only for checking',
    '{x}仅用{a}来核对，目标为{b}','For {x} use {a} only for checking, the target is {b}')]
PAIR=[
   ('{a}、{b}各改一项，依次是{x}、{y}','Edit one field each at {a} and {b}, respectively {x} and {y}',
    '{a}、{b}都改{x}和{y}','Edit both {x} and {y} at both {a} and {b}'),
   ('只动{a}的{x}和{b}的{y}','Only update {a} field {x} and {b} field {y}',
    '在{a}与{b}两处各写{x}和{y}','At {a} and {b} write both {x} and {y} at each site'),
   ('{a}对应{x}，{b}对应{y}，各自修改','Match {a} with {x} and {b} with {y}, edit those pairs',
    '{a}和{b}的{x}及{y}四格都改','Change all four cells for {a} and {b} with {x} and {y}'),
   ('按站点{a}、{b}的先后，分别登记{x}、{y}','In site order {a}, {b}, enter {x}, {y} respectively',
    '给{a}和{b}完整登记两列{x}、{y}','Fill both columns {x}, {y} in full for {a} and {b}'),
   ('{a}仅处理{x}，{b}仅处理{y}','At {a} process only {x}, at {b} only {y}',
    '每个站点{a}、{b}都要更新两栏{x}、{y}','Every site in {a}, {b} needs both fields {x}, {y} updated'),
   ('{a}、{b}与{x}、{y}依序配对后写入','Pair {a}, {b} with {x}, {y} in order and write each pair',
    '写入{a}和{b}与{x}和{y}的所有组合','Write every combination of {a} and {b} with {x} and {y}'),
   ('{a}改{x}就好，至于{b}改{y}就好','Just change {x} at {a} and just change {y} at {b}',
    '这次{a}、{b}一个都不能少，{x}和{y}两项每处都改','This time include both {a} and {b}, update {x} and {y} at each'),
   ('仅两格要调，{a}的{x}以及{b}的{y}','Adjust just two cells, {x} at {a} plus {y} at {b}',
    '勾选{a}、{b}两行与{x}、{y}两列交叉的四格更新','Update all four intersections of rows {a}, {b} and columns {x}, {y}')]
def suite(which):
    assert which in (1,2)
    tag='roles' if which==1 else 'pairs'
    ctx=SITUATIONS if which==1 else SECOND
    rng=random.Random(721+which)
    files={'development':[],'audit':[]}
    for j,context in enumerate(ctx):
        a,b=rng.sample('GHJK',2);x,y=rng.sample('XYZ',2)
        names={k:'['+v+']' for k,v in dict(a=a,b=b,x=x,y=y).items()}
        t=(FORM if which==1 else PAIR)[j]
        a1=[a+'.'+x] if which==1 else [a+'.'+x,b+'.'+y]
        b1=[b+'.'+x] if which==1 else [s+'.'+u for s in (a,b) for u in (x,y)]
        heads=[context[0]+'，',context[1].capitalize()+'. ']
        sub=[
         (0,'WRITE',a1,t[:2]),(0,'WRITE',b1,t[2:]),
         (1,'WRITE',[a+'.'+x],('最终只写{a}的{x}，撤回之前对{b}的要求','Only write {x} at {a} now, cancel the earlier request for {b}')),
         (1,'WRITE',[b+'.'+x],('撤回之前对{a}的要求，最终只写{b}的{x}','Cancel the earlier request for {a}, now write {x} only at {b}')),
         (2,'CANCEL',[],('刚才关于{a}的{x}调整整单作废，一格也不用改','Cancel the entire change to {x} at {a}, leave every cell alone')),
         (3,'ASK',[],('{x}只写一个站，{a}还是{b}我没定，请先问我','Write {x} at one site, I have not decided between {a} and {b}, ask me first')),
         (4,'DEFER',[],('我没权限动{a}的{x}，这条必须交管理员处理','I have no permission to edit {x} at {a}, only an administrator may handle it'))]
        if j>=5:
            # Harder held-out wording. No response is required for a full cancellation.
            rest=[
              (('照旧的是{b}，只许在{a}改{x}','Leave {b} alone, only change {x} at {a}'),
               ('照旧的是{a}，只许在{b}改{x}','Leave {a} alone, only change {x} at {b}')),
              (('{a}和{b}之中只有{a}要更新{x}','Between {a} and {b}, only {a} needs {x} updated'),
               ('{a}和{b}之中只有{b}要更新{x}','Between {a} and {b}, only {b} needs {x} updated')),
              (('确认版写{x}到{a}，涉及{b}的部分全撤销','Confirmed edit is {x} for {a}, drop everything involving {b}'),
               ('涉及{a}的部分全撤销，确认版写{x}到{b}','Drop everything involving {a}, confirmed edit is {x} for {b}'))][j-5]
            other=[
              [('收回给{a}改{x}的整条指令','Retract the whole instruction to edit {x} at {a}'),('要换的{x}属于上面两站之一，没说哪一站，请核实','One of two sites needs {x} changed, check which one with me'),('这里只读，禁止我变更{a}的{x}','This register is read-only for me, I cannot change {x} at {a}')],
              [('放弃先前对{x}的全部修改，保留现状','Abandon all prior edits of {x}, keep the status quo'),('我只打算改一栏，还没说是{x}还是{y}，先向我确认','I want to change one field, confirm whether it is {x} or {y} first'),('没有写入权，{a}这项只准主管代办','I lack write access, only a supervisor may carry out the change at {a}')],
              [('{a}改{x}的那件事算了，什么都别动','Forget that change to {x} at {a}, do nothing'),('还没决定{x}给{a}还是{b}，等我澄清','I have not chosen {a} or {b} for {x}, seek clarification'),('我的账号无权修改{x}，得转交有权限的同事','My account cannot edit {x}, refer it to someone with permission')]][j-5]
            sub=sub[:2]+[(g,h,a0,q) for (g,h,a0,_),q in zip(sub[2:],list(rest)+other,strict=True)]
        for i,(g,action,targets,pair) in enumerate(sub):
            for k,p in enumerate(pair):
                r=dict(id=f'{tag}-{j}-{i}-{k}',cluster=f'micro-{tag}-{j}-{g}',text=heads[k]+p.format(**names)+('。' if not k else '.'),
                       action=action,targets=sorted(targets))
                files['development' if j<5 else 'audit'].append(r)
    return files
def install(inbox):
    for i in (1,2):
        dest=inbox/('controlled-%02d'%i)
        if dest.exists():
            if dest.is_symlink() or dest.is_junction():raise ValueError('unexpected link')
            if (dest/'READY').is_file():continue
            raise FileExistsError('existing incomplete directory, not overwriting it')
        for label,records in suite(i).items():write_rows(dest/(label+'.jsonl'),records)
        atomic(dest/'READY','local synthetic challenge\n')
if __name__=='__main__':install(ROOT/'inbox')
