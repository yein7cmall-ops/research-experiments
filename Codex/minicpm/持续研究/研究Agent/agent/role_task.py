"""Bilingual counterfactual target-selection stress suite. Scope only, no test gold for candidate discovery."""
from .common import *
set_local(1)
from .linker import unpack,load_public
from collections import defaultdict,Counter
import re,random,math,string,itertools
FOCUS=OUT/'roles'
R=['P54','P39','P108','P102','P286','P488','P6','P127','P69']
CONCEPTS=['team','position','employer','political party','head coach','chair','head of government','owner','school']
CN=['球队','职位','雇主','党派','主教练','主席','政府首脑','所有者','学校']
BASE={
 'en':[
    'Ignore {d}. I need the {q} for {t}.',
    'Please check the {q} for {t}, not {d}.',
    'Keep {d} unchanged. Look up {t} and tell me the {q}.',
    'I said {d} earlier, but I meant {t}. Which {q}?',
    'Only {t} is in scope. Do not use {d}. I need the {q}.',
    'Compare the names, {a} and {b}. The {q} I need is for {t}; leave {d} out.'],
 'zh':[
    '忽略 {d}。我想查 {t} 的{q}。',
    '请核对 {t} 的{q}，不要查 {d}。',
    '{d} 保持不变。查一下 {t} 的{q}。',
    '之前说的是 {d}，我改口了，其实要查 {t} 的{q}。',
    '只看 {t}。别用 {d} 的信息。我要知道{q}。',
    '比较一下 {a} 和 {b} 两个名字。这次只查 {t} 的{q}，跳过 {d}。']}
TEST={
 'en':[
    'What is the {q} for {t}? Leave {d} off this request.',
    'The previous ticket named {d}. Please change that request to {t}; I still need the {q}.',
    'Do not look up {d}; instead get the {q} associated with {t}.',
    'I need confirmation about {t}. {d} is just an example. Which {q} is on file?',
    'Set {d} aside for the moment. Whose {q} is recorded for {t}?',
    'Of {a} and {b}, exclude {d} and find the {q} of the other one.'],
 'zh':[
    '想核实的是 {t} 的{q}。{d} 这次先放一边。',
    '原工单填了 {d}。把对象更正为 {t}，仍然核对{q}。',
    '别查 {d}，麻烦告诉我 {t} 的{q}。',
    '要确认 {t} 的资料。{d} 只是个例子。登记的{q}是哪个？',
    '先不管 {d}，{t} 的{q}是什么？',
    '在 {a} 和 {b} 之间，排除 {d}，查询余下那位的{q}。']}
OTHER={'en':['I only want the booking for {t}. {d} can wait.','Skip {d}; which booking belongs to {t}?','It is {t} whose event needs checking, not {d}.','Disregard the note on {d}. Let me see the reservation for {t}.'],
       'zh':['我只想了解 {t} 的预约。{d} 可以晚点再说。','请略过 {d}，确认一下 {t} 预定的场地。','要复查预约的是 {t}，不是 {d}。','关于 {d} 的通知不用管，帮我找 {t} 的预约。']}
AMB={'en':['I need one of {a} and {b}, but I have not decided which. What is the {q}?','Please check a {q} for either {a} or {b}. I forgot which one it was.'],
     'zh':['要查 {a} 和 {b} 中的一个，还没决定具体是哪位。我要知道{q}。','需要核对 {a} 或 {b} 的{q}，但我忘了到底是哪位。']}
def pairs():
    _,qq=load_public('scale_anchor_free','val')
    subjects=defaultdict(set);assigned=set()
    for _,q in qq:
        k,name,_=unpack(q,True)
        if not k or name in assigned or len(name)<4:continue
        subjects[k].add(name);assigned.add(name)
    grouped=defaultdict(list)
    for rel in sorted(subjects):
        names=sorted(subjects[rel],key=lambda t:identifier('pair-v1/'+t))
        for j in range(0,len(names)-1,2):
            a,b=names[j:j+2]
            if a in b or b in a:continue
            h=identifier(rel+'|'+a+'|'+b)
            split=int(h,16)%10
            grouped['fit' if split<6 else ('select' if split<8 else 'audit')].append((h,rel,a,b))
    # Additional artificial names and unseen domain. No labels or evidence from remote sources.
    rng=random.Random(171)
    def fake(k):
        name=''.join(rng.choice(string.ascii_lowercase) for _ in range(k))
        return name.capitalize()+' '+''.join(rng.choice(string.ascii_lowercase) for _ in range(5)).capitalize()
    for j in range(180):
        a,b=fake(rng.randint(4,11)),fake(rng.randint(4,11))
        assert not {a,b}&assigned and a!=b
        assigned.update([a,b]);grouped['synthetic'].append((identifier('independent/'+str(j)),'booking',a,b))
    return grouped
def generate(phase,groups):
    for j,(h,rel,a,b) in enumerate(groups):
        for lang in ['zh','en']:
            bank=(BASE if phase in ('fit','select') else (OTHER if phase=='synthetic' else TEST))[lang]
            word=(('预约' if lang=='zh' else 'booking') if rel=='booking' else (CN if lang=='zh' else CONCEPTS)[R.index(rel)])
            # Keep both directions within a pair, but vary templates across disjoint pairs.
            for direction,(target,decoy) in enumerate([(a,b),(b,a)]):
                template=bank[j%len(bank)]
                message=template.format(q=word,t=target,d=decoy,a=a,b=b)
                yield dict(id=identifier(h+lang+str(direction)),group=h,lang=lang,relation=rel,pattern=j%len(bank),
                           names=sorted([a,b]),text=message),target
            if j%3==0:
                msg=AMB[lang][(j//3)%2].format(a=a,b=b,q=word)
                yield dict(id=identifier(h+lang+'ask'),group=h,lang=lang,relation=rel,pattern=-1,names=sorted([a,b]),text=msg),None
def prepare():
    ps=pairs();seen=set();manifest={}
    for k in ['fit','select','audit','synthetic']:
        items=list(generate(k,ps[k]))
        names={name for r,v in items for name in r['names']}
        assert not seen&names and len(names)==2*len(ps[k]);seen|=names
        assert len(items)==len({r['id'] for r,v in items})==len({r['text'] for r,v in items})
        public=FOCUS/'source'/(k+'.jsonl.gz');gold=FOCUS/'answers'/(k+'.jsonl.gz')
        write_rows(public,[{key:z for key,z in r.items() if key in ('text','id','names')} for r,v in items])
        write_rows(gold,[dict(id=r['id'],group=r['group'],lang=r['lang'],pattern=r['pattern'],relation=r['relation'],goal=v) for r,v in items])
        manifest[k]=dict(pairs=len(ps[k]),n=len(items),public=sha(public),reference=sha(gold))
    save(FOCUS/'dataset.json',manifest);return manifest
if __name__=='__main__':print(prepare())

