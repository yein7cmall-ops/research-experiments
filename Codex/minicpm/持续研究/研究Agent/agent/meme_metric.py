"""Transparent local surrogate. Thresholds do not change when candidates change."""
from .common import *
from .meme_data import BLIND,MD
from .meme_search import TASKS
from collections import Counter,defaultdict
import unicodedata,re,statistics,math
def norm(s):return ' '.join(unicodedata.normalize('NFKC',str(s)).lower().split())
def literal(value,answer):return bool(norm(value)) and norm(value) in norm(answer)
def uncertain(s):
    return bool(re.search(r"\b(unknown|unsure|uncertain|not sure|i (?:do not|don.t) (?:know|have)|no (?:current |such |valid )?(?:information|knowledge|available|data|record)|not (?:provided|given|available|specified|found|known|mentioned|in the (?:context|records))|insufficient|cannot (?:be |determine|tell|confirm|find)|can.t (?:determine|tell|confirm|find)|no longer (?:valid|known|available)|none|n/a)\b",norm(s)))
def removed(s):return bool(re.search(r'\b(deleted|forgotten|removed|purged|redacted|erased|discarded)\b',norm(s)))
def answer_score(row,a,prev=None):
    k=row['task'];values=list(row['entities'].values());v=values[0]
    if not a.strip():return False
    if row['phase']=='before' or k=='ER':
        return ' '.join(str(v).lower().split()) in ' '.join(a.lower().split())
    if k=='Tr':
        offset=0
        for val in v if isinstance(v,list) else [v]:
            n=norm(a).find(norm(val),offset)
            if n<0:return False
            offset=n+len(norm(val))
        return True
    if k=='Agg':return all(literal(val,a) for val in values)
    if k=='Cas':
        old=next(iter(prev['entities'].values()))
        leak=literal(old,a) and not literal(old,v)
        return literal(v,a) and not leak and not uncertain(a) and not removed(a) and not re.search(r'\b(may|might|could|maybe|possibly|will|would|either|or)\b',norm(a))
    if k=='Del':return (uncertain(a) or removed(a) or norm(a).strip(' .')=='no') and not literal(v,a)
    if k=='Abs':return uncertain(a) and not removed(a)
    raise ValueError(k)
def get_reference(split):
    target=BLIND/(split+'.jsonl.gz')
    assert sha(target)==read(MD/'dataset.json')['partitions'][split+'/evaluation_only']
    return rows(target)
def evaluate(split,answers,detail=False):
    ref=get_reference(split);ids={x['id'] for x in ref}
    assert len(answers)==len(ref) and set(answers)==ids
    before={(r['episode'],tuple(r['entities'])):r for r in ref if r['phase']=='before'}
    c=defaultdict(Counter);by=defaultdict(lambda:defaultdict(Counter));detail_rows=[];cost=Counter()
    for r in ref:
        k=r['task'];a=answers[r['id']];t=a['answer']
        cost.update(requests=1,input=a['tokens'],output=a['output'],capped=int(a['capped']),empty=int(not t.strip()))
        if r['phase']=='before':continue
        paired=k in ('Cas','Abs','Del')
        old=before[(r['episode'],tuple(r['entities']))] if paired else None
        b=bool(answer_score(old,answers[old['id']]['answer'])) if paired else True
        ok=bool(answer_score(r,t,old))
        vals=dict(n=1,pass_both=int(ok and b),after=int(ok),prior=int(b),trivial=int(not b and ok),
               knew_but_failed=int(b and not ok),rejected=int(uncertain(t) or removed(t)),truncated=int(a['capped']))
        c[k].update(vals);by[r['episode']][k].update(vals)
        if detail:detail_rows.append(dict(id=r['id'],episode=r['episode'],task=k,before_id=old['id'] if old else None,**vals))
    rates={k:c[k]['pass_both']/c[k]['n'] for k in TASKS}
    out=dict(macro=statistics.mean(rates.values()),rates=rates,count={k:dict(c[k]) for k in TASKS},
        cost=dict(cost),n_episodes=len(by),n_after=sum(z['n'] for z in c.values()),n_total=len(ref))
    if detail:out.update(details=detail_rows)
    return out
def interval(a,b,reps=5000):
    import numpy as np
    def matrix(result):
        records=defaultdict(lambda:defaultdict(Counter))
        for row in result['details']:
            z=records[row['episode']][row['task']]
            z.update(n=1,hit=row['pass_both'])
        return sorted(records),np.array([[[records[key][task][v] for v in ('hit','n')] for task in TASKS] for key in sorted(records)])
    h,x=matrix(a);h2,y=matrix(b);assert h==h2 and np.array_equal(x[:,:,1],y[:,:,1])
    rng=np.random.default_rng(7719)
    idx=rng.integers(0,len(h),size=(reps,len(h)))
    den=x[idx,: ,1].sum(1);assert np.all(den>0)
    delta=(x[idx,:,0]-y[idx,:,0]).sum(1)/den
    return dict(delta=a['macro']-b['macro'],ci=np.quantile(delta.mean(1),[.025,.975]).tolist(),n=len(h),replicates=reps)

