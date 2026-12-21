"""A complete name-reversal query experiment using previously frozen policies."""
from .common import *
set_local(1)
from . import ask_route as ar
from .role_study import vote,FOCUS
from .role_task import R,CONCEPTS,CN
from .linker import _RULES,unpack,normalize,load_public
from .registry import Journal
from collections import defaultdict,Counter
import re,numpy as np
Z=OUT/'mention_chain';TRACK='scale_anchor_free'
METHODS=['joint','negation','model']
FORMS=[
 [('Ignore {a}. Please check the {q} for {b}.','Ignore {b}. Please check the {q} for {a}.'),
  ('忽略 {a}。需要核实的是 {b} 的{q}。','忽略 {b}。需要核实的是 {a} 的{q}。')],
 [('The file mentions {a} and {b}. For the {q}, only the second entry matters.','The file mentions {a} and {b}. For the {q}, only the first entry matters.'),
  ('刚说到 {a} 和 {b}。关于{q}，我只问后者。','刚说到 {a} 和 {b}。关于{q}，我只问前者。')],
 [('The earlier note named {a}. I meant {b}. Please give the {q}.','The earlier note named {b}. I meant {a}. Please give the {q}.'),
  ('原先记的是 {a}。我更正为 {b}，要查的是{q}。','原先记的是 {b}。我更正为 {a}，要查的是{q}。')],
 [('I need the {q} for {b}. Leave {a} unchanged for now.','I need the {q} for {a}. Leave {b} unchanged for now.'),
  ('这次核对 {b} 的{q}。{a} 暂时保留原样。','这次核对 {a} 的{q}。{b} 暂时保留原样。')]]
def spec():
    return {p.relative_to(ROOT).as_posix():sha(p) for p in [Path(__file__),ROOT/'ENDTOEND.md',ROOT/'agent/ask_route.py',ROOT/'agent/role_study.py',
            ROOT/'agent/role_task.py',FOCUS/'frozen.json',ar.VROOT/'lock.json',ar.VROOT/'fit_values.npz',ROOT/'agent/scale_link.py',
            ST/f'statements_{TRACK}_test.jsonl',ST/f'queries_{TRACK}_test.jsonl']}
def build():
    _,queries=load_public(TRACK,'test');group=defaultdict(list);visible=[];labels=[];stats=Counter()
    for i,text in queries:
        k,who,_=unpack(text,True);group[k,who].append(i)
    by=defaultdict(list)
    for (k,name),ids in group.items():
        if len(ids)!=1:stats['collision']+=len(ids);continue
        by[k].append((name,ids[0]))
    for rel in sorted(by):
        group=sorted(by[rel],key=lambda z:identifier('mixed/v1/'+rel+'/'+z[0]))
        if len(group)%2:stats['odd']+=1
        for j in range(0,len(group)-1,2):
            (a,ia),(b,ib)=group[j:j+2]
            if a in b or b in a:stats['nested']+=2;continue
            key=identifier('scope-pair/'+rel+'/'+a+'/'+b);k=int(key,16)%4;stats['pairs']+=1
            for lang,two in enumerate(FORMS[k]):
                q=(CONCEPTS,CN)[lang][R.index(rel)]
                for side,template in enumerate(two):
                    name=identifier('item/'+key+str(side)+str(lang))
                    text=template.format(a=a,b=b,q=q)
                    visible.append(dict(id=name,text=text))
                    labels.append(dict(id=name,uid=key,lang=['en','zh'][lang],form=k,qid=[ib,ia][side]))
    assert stats['pairs']*2+stats['odd']+stats['nested']+stats['collision']==len(queries)
    assert len(visible)==len({v['id'] for v in visible})==4*stats['pairs']
    write_rows(Z/'queries.jsonl.gz',sorted(visible,key=lambda r:r['id']))
    write_rows(Z/'grading.jsonl.gz',sorted(labels,key=lambda r:r['id']))
    save(Z/'lock.json',dict(source=spec(),frozen=now(),counts=dict(stats),queries=sha(Z/'queries.jsonl.gz'),references=sha(Z/'grading.jsonl.gz')))
    print('pair inventory',dict(stats),flush=True)
def names_in(c,text):
    index,sizes=c.question_lookup
    words=ar.tokens(re.sub(r'[\u4e00-\u9fff]+',' ',text))
    taken=set();names=[]
    for length in sizes:
        for i in range(len(words)-length+1):
            term=' '.join(words[i:i+length])
            if term not in index or any(j in taken for j in range(i,i+length)):continue
            opts=sorted({name for rel,name in index[term] if name in text},key=lambda t:(-len(t),t))
            if not opts:continue
            chosen=opts[0];taken.update(range(i,i+length))
            if chosen not in names:names.append(chosen)
    return sorted(names)
def resolve(c,text,model,arm):
    if arm=='joint':return ar.ask(c,text,'joint')
    t=normalize(text);names=names_in(c,t)
    if len(names)!=2:return ar.ask(c,text,'joint')
    who=vote(t,names,model if arm=='model' else dict(kind='negation'))
    if not who:return ar.ask(c,text,'joint')
    rels=[k for k,n in c.question_lookup[0][ar.signature(who)] if n==who]
    if not rels:return ar.ask(c,text,'joint')
    rel=max(sorted(rels),key=lambda k:ar.relscore(t,who,k))
    return _RULES[rel][0].format(who)
def predict():
    if (Z/'submitted.json').exists():return
    if not (Z/'lock.json').is_file():build()
    lock=read(Z/'lock.json')
    assert lock['source']==spec() and lock['queries']==sha(Z/'queries.jsonl.gz')
    data=rows(Z/'queries.jsonl.gz')
    assert all(set(r)=={'text','id'} for r in data)
    docs=rows(ST/f'statements_{TRACK}_test.jsonl')
    public=sorted([(r['id'],r['text'],int(r['year']),float(r['t'])) for r in docs],key=lambda z:z[3])
    corpus=ar.prepare(public);model=read(FOCUS/'frozen.json')['model'];mdl,specs=ar.local_model()
    unique={};ids={}
    for arm in METHODS:
        rec=[]
        for r in data:
            t=resolve(corpus,r['text'],model,arm);k=digest(t);unique[k]=t;rec.append((r['id'],k))
        ids[arm]=rec
        print('resolved',arm,len(rec),len(unique),flush=True)
    q=sorted(unique.items());rankings={}
    for j in range(0,len(q),650):
        if (OUT/'STOP').is_file():raise InterruptedError('stop requested')
        subset=q[j:j+650];p=Z/'chunks'/(digest(subset)[:18]+'.jsonl.gz')
        if not p.exists():write_rows(p,ar.predict(corpus,subset,'original',mdl,specs))
        saved=rows(p);assert [(v['query_id'],v['recovered']) for v in saved]==subset
        rankings.update({v['query_id']:v['ranking'] for v in saved})
        print('ranked',len(rankings),len(q),flush=True)
    files={}
    for arm,idx in ids.items():
        path=Z/(arm+'.jsonl.gz')
        write_rows(path,[dict(id=i,ranking=rankings[k]) for i,k in idx]);files[arm]=sha(path)
    save(Z/'submitted.json',dict(when=now(),source=sha(Z/'lock.json'),answers=files,n=len(unique)))
def grade():
    from .scale_study import load_truth
    lock=read(Z/'lock.json');seal=read(Z/'submitted.json')
    assert lock['source']==spec() and seal['source']==sha(Z/'lock.json') and sha(Z/'queries.jsonl.gz')==lock['queries']
    assert lock['references']==sha(Z/'grading.jsonl.gz')
    y=load_truth(TRACK,'test');answers=rows(Z/'grading.jsonl.gz')
    records={};scores={};valid={a for a,*_ in load_public(TRACK,'test')[0]}
    for arm,h in seal['answers'].items():
        p=Z/(arm+'.jsonl.gz');assert sha(p)==h
        pred=rows(p);assert len(pred)==len(answers)
        grouped=defaultdict(Counter);pairs=defaultdict(list);acc=defaultdict(list)
        for v,r in zip(pred,answers,strict=True):
            assert v['id']==r['id'] and len(set(v['ranking']))==len(v['ranking'])==5 and set(v['ranking'])<=valid
            anyfact,cur,*_=y[r['qid']];hit=v['ranking'][0] in cur;old=v['ranking'][0] in anyfact-cur
            acc[r['uid']].append(int(hit));keys=['all',r['lang'],'case'+str(r['form'])]
            for key in keys:
                grouped[key].update(n=1,right=hit,stale=old)
                pairs[key,r['uid'],r['lang']].append(hit)
        for (key,_,lang),bits in pairs.items():
            assert len(bits)==2;grouped[key].update(pair_n=1,both=all(bits))
        scores[arm]={k:dict(v) for k,v in grouped.items()};records[arm]=acc
    comparisons={};rng=np.random.default_rng(1234);ids=sorted(records['joint'])
    idx=rng.integers(0,len(ids),size=(5000,len(ids)))
    for mode in ['joint','negation']:
        x=np.array([sum(records['model'][i])-sum(records[mode][i]) for i in ids])/4.
        comparisons[mode]=dict(n=len(ids),delta=float(x.mean()),ci=np.quantile(x[idx].mean(1),[.025,.975]).tolist())
    result=dict(sealed=sha(Z/'submitted.json'),metrics=scores,paired=comparisons,exclusions=lock['counts'])
    file=Z/'results.json'
    if file.is_file():assert read(file)==result
    else:save(file,result)
    print('end-to-end',[(k,v['all']) for k,v in scores.items()],comparisons,flush=True)
    return result
if __name__=='__main__':
    low_priority()
    with single_lock(Z/'session.lock'):predict();grade()
