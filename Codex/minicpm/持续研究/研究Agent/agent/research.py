"""Bounded adaptive experiments with a durable research history.
Only validation examples are exposed to hypothesis selection.
"""
from .common import *
from .retrieve_dev import Environment,TRACKS,FIELDS,fit_model,learned_scores,summ
from .linker import unpack,similar,alias_options,normalize
from collections import defaultdict,Counter
from functools import lru_cache
import math,sys,traceback
LABELS={'bm':'词项检索与时间重排','dense':'作者 MiniLM 对照','exact':'仅匹配原名','latest':'按关系和常用缩写查最新版本','unique':'跳过有重名风险的简称','blend':'在时间分数中扣除重名惩罚','learned':'从验证集学习如何选版本','fuzzy':'允许姓名拼写或简称变化','relaxed':'允许简称省略句点','dated':'先消除同名歧义再比较日期','evidence':'优先互相印证的别名','inventory':'额外使用作者别名表'}
def shortname(v):
    return LABELS[v['mode']]+' '+', '.join(f'{k}={val}' for k,val in sorted(v.items()) if k!='mode')
def normalize_variant(s):return s.rstrip(' .')
@lru_cache(maxsize=4096)
def expanded_names(name):
    forms=alias_options(name)
    return {normalize_variant(v) for v in forms}|set(forms)
def extend(c,record,cfg):
    rel,subject,_=unpack(record['text'],True)
    original=record['candidates'];found={k for k,*_ in original}
    start=c.lookup[rel,subject][0] if c.lookup[rel,subject] else -1
    other=expanded_names(subject)
    if cfg['mode']=='fuzzy':
        if not hasattr(c,'_all_names'):
            c._all_names=defaultdict(set)
            for d in c.docs:c._all_names[d.rel].add(d.name)
        floor=cfg.get('threshold',.55)
        other=other|{k for k in c._all_names[rel] if similar(subject,k)>=floor}
    elif cfg['mode']=='inventory':
        other=other|c.aliases.get(subject,set())
    for token in sorted(other):
        for idx in c.lookup.get((rel,token),()):
            if idx>=start:found.add(idx)
    return sorted(found,reverse=True)
def choose(c,r,cfg,sc=None):
    k=cfg['mode']
    if k in ('bm','exact','latest','unique','learned','blend'):
        return c.top(r,mode=k,model_scores=sc,guard=cfg.get('guard',1),weight=cfg.get('weight',1.0))
    cand=extend(c,r,cfg)
    if not cand:return c.top(r,mode='latest')
    rel,subject,_=unpack(r['text'],True)
    ranking=cand
    if k in ('dated','evidence'):
        def quality(i):
            rec=c.docs[i];name=rec.name;forms=alias_options(subject)
            peers=[p for p in c.names[rel,name] if p!=subject and p!=name and c.lookup[rel,p][0]<i]
            rivals=len(peers)
            kind=forms.get(name,'variant')
            direct=kind=='exact'
            priority=cfg['strength']*math.log(1+rivals)
            if k=='evidence' and not direct:
                # A collision is less convincing when a different full name uses the same short form
                # and has no competing evidence under any other form.
                competitors=0
                for p in peers:
                    start=c.lookup[rel,p][0]
                    alternatives=sum(1 for token in expanded_names(p) if token not in (p,name) and
                                     any(j>start and j<=i for j in c.lookup.get((rel,token),())))
                    competitors+=int(alternatives==0)
                priority=cfg['strength']*math.log(1+competitors)
            return rec.year-priority+cfg.get('initial',0)*int(kind=='initial'),rec.i
        ranking=sorted(cand,key=quality,reverse=True)
    result=[ranking[0]];block=set(cand)
    for idx in r['bm']:
        if idx not in block:result.append(idx)
        if len(result)==5:break
    if len(result)<5:
        for i in r['bm']:
            if i not in result:result.append(i)
            if len(result)>=5:break
    return result
def evaluate(e,cfg,group):
    if cfg['mode'] in ('dense','bm','exact','latest','unique','learned','blend'):return e.execute(cfg,group)
    if group not in ('fit','select','lockbox'):raise ValueError('validation only')
    c=e.c;ss=[];failed=Counter();examples=[]
    for r in e.items:
        if r['fold']!=group:continue
        ii=choose(c,r,cfg);order=c.identifiers(ii);y=e.gold[r['q']]
        from .retrieve_dev import measure
        m=measure(order,y);ss.append(m)
        if m['current@1']<1:
            reason='omitted' if not any(c.ss[j][0] in y[1] for j in extend(c,r,cfg)) else ('stale' if m['stale_rate'] else 'collision')
            failed[reason]+=1
            if len(examples)<12:examples.append([r['q'],reason])
    return dict(summary=summ(ss),failures=dict(failed),examples=examples)
def priority(record):
    # The lower-priority tie-breaks prefer less cost and simpler configurations.
    d=record['select']['summary'];v=record['cfg']
    cost={'latest':0,'relaxed':1,'dated':2,'evidence':3,'learned':4,'fuzzy':5}.get(v['mode'],6)
    return (int(d['contamination@5']<=.05 and d['current@5']>=.85),d['current@1'],-d['contamination@5'],d['current@5'],-d['stale_rate'],-cost)
def proposals(history):
    # All alternatives are registered before test access. Outcomes determine their order and whether to extend a family.
    baseline=[dict(mode='bm',guard=d) for d in (0,2,3,4,6,10)]+[dict(mode='dense',arm=a) for a in ('cosine','time_rerank')]+[dict(mode='exact'),dict(mode='latest')]
    seen={digest(x['cfg']) for x in history}
    for p in baseline:
        if digest(p) not in seen:return p,'建立同语料、同问题的基准'
    latest=next(r for r in history if r['cfg']['mode']=='latest')
    failures=latest['fit']['failures']
    pool=[]
    if failures.get('omitted',0) or latest['select']['failures'].get('omitted',0):
        pool.append((dict(mode='relaxed'),'标准化缩写末尾的标点，检查漏掉的别名'))
    if failures.get('stale',0) or failures.get('collision',0):
        for mode in ['unique','blend','dated','evidence']:
            if mode=='unique':pool.append((dict(mode=mode,guard=1),'直接拒绝指向多个实体的简称，测量漏查代价'))
            elif mode=='blend':pool.append((dict(mode=mode,weight=1.),'比较时间与同名歧义的冲突'))
            else:
                for s in (.5,1.5,4.):
                    pool.append((dict(mode=mode,strength=s,initial=.25),'根据重名情况决定何时信任较晚的简称'))
    for method,z in [('linear',1),('forest',2),('trees',5)]:
        pool.append((dict(mode='learned',method=method,strength=z),'用拟合分区学习别名、时间与上文特征的权重'))
    for t in [.65,.5,.35]:
        pool.append((dict(mode='fuzzy',threshold=t),'用字符相似度处理未收录的写法，检查误合并'))
    for v,why in pool:
        if digest(v) not in seen:return v,why
    # Refine the best feasible model in the admissible neighborhood exactly once.
    seed_history=[r for r in history if r['cfg'].get('refine') is None and r['cfg']['mode'] in ('dated','evidence','fuzzy','learned','blend')]
    if seed_history:
        b=max(seed_history,key=priority)
        if priority(b)[:2]>=priority(latest)[:2]:
            for offset in (-.15,.15):
                v=dict(b['cfg']);v['refine']=True
                if v['mode']=='fuzzy':v['threshold']=v['threshold']+offset
                elif v['mode']=='learned':v['weighted']=offset>0;v['seed']=301 if offset>0 else 63
                elif v['mode']=='blend':v['weight']+=offset
                else:v['initial']+=offset
                if digest(v) not in seen:return v,'只在最好的候选附近做一次小幅变动，验证敏感性'
    return None,None
def one(e,cfg,why):
    a=time.monotonic()
    fit=evaluate(e,cfg,'fit');select=evaluate(e,cfg,'select')
    return dict(cfg=cfg,why=why,fit=fit,select=select,elapsed=time.monotonic()-a,done=now())
def best(history):
    return max(history,key=priority)
def progress(history):
    b=best(history);m=b['select']['summary']
    return dict(name=shortname(b['cfg']),n=len(history),accuracy=m['current@1'],coverage=m['current@5'],conflicts=m['contamination@5'],n_queries=m['n'])
def sources():
    return {f.relative_to(ROOT).as_posix():sha(f) for f in [ROOT/'PLAN.md',ROOT/'agent/linker.py',ROOT/'agent/retrieve_dev.py',ROOT/'agent/common.py',ROOT/'agent/research.py',ST/'evaluate.py',ST/'baseline.py',ST/'trivial_baselines.py',ST/'manifest.json']}
def run_dev(track,stop_time,hook=None):
    path=OUT/'dev'/track;path.mkdir(parents=True,exist_ok=True)
    if (OUT/'freeze'/'policy.json').is_file():raise RuntimeError('No tuning after freeze')
    e=Environment(track)
    mf=path/'inputs.json';meta=dict(sources=sources(),files={p.name:sha(p) for p in ST.glob('*_'+track+'_val.jsonl') if p.name.split('_')[0] in ['statements','queries','key']})
    if mf.exists() and read(mf)!=meta:raise RuntimeError('Development changed, start separate version')
    save(mf,meta)
    hist=rows(path/'history.jsonl') if (path/'history.jsonl').exists() else []
    while not check_stop(stop_time):
        cfg,why=proposals(hist)
        if cfg is None:break
        x=one(e,cfg,why);x['ordinal']=len(hist)+1
        v=best(hist) if hist else None
        x['new_best']=v is None or priority(x)>priority(v)
        hist.append(x);write_rows(path/'history.jsonl',hist)
        if hook:hook(track,x,progress(hist))
        print(track,x['ordinal'],shortname(cfg),round(x['select']['summary']['current@1'],4),x['new_best'],flush=True)
    if proposals(hist)[0] is not None:return None
    b=best(hist);eligible=[r for r in hist if r['cfg']['mode']=='bm']
    bm=max(eligible,key=lambda r:r['select']['summary']['current@1'])
    summary=dict(winner=b['cfg'],bm=bm['cfg'],latest=dict(mode='latest'),trials=len(hist),dev=progress(hist),history_sha=sha(path/'history.jsonl'))
    save(path/'choice.json',summary);return summary
if __name__=='__main__':run_dev(TRACKS[0],time.time()+3600)

