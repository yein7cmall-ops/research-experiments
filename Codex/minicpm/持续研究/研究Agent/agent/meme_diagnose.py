"""After-the-fact sensitivity checks, no selector or new generation."""
from .common import *
from .meme_metric import evaluate,get_reference,TASKS
from .meme_run import HERE
from collections import Counter,defaultdict
import numpy as np
from statistics import mean
def compare(a,b):
    x,y=(z['details'] for z in (a,b))
    assert [r['id'] for r in x]==[r['id'] for r in y]
    groups=defaultdict(Counter);by=defaultdict(Counter);paired=defaultdict(Counter)
    for m,n in zip(x,y,strict=True):
        ep=m['episode'];k=m['task'];delta=m['pass_both']-n['pass_both']
        for label in ('all',ep.split('_')[0]):
            groups[label,k].update(n=1,wins=delta>0,losses=delta<0,net=delta,a=m['pass_both'],b=n['pass_both'])
        by[ep,k].update(n=1,net=delta)
        if k in ('Del','Cas','Abs'):
            r=paired[k]
            r.update(all=1,both_before=bool(m['prior'] and n['prior']),a_before=m['prior'],b_before=n['prior'],
                       a_only_after=m['after'],b_only_after=n['after'])
            if m['prior'] and n['prior']:r.update(shared_a=m['after'],shared_b=n['after'])
    domains=sorted({k for k,t in groups})
    summary={}
    for code in domains:
        cases={t:dict(groups[code,t]) for t in TASKS}
        summary[code]=dict(tasks=cases,macro_a=mean(r['a']/r['n'] for r in cases.values()),macro_b=mean(r['b']/r['n'] for r in cases.values()),
            after=sum(r['n'] for r in cases.values()),net=sum(r['net'] for r in cases.values()))
    ids=sorted({k for k,t in by})
    arr=np.array([[[by[i,t]['net'],by[i,t]['n']] for t in TASKS] for i in ids])
    idx=np.random.default_rng(7719).integers(0,len(ids),size=(5000,len(ids)))
    sampled=arr[idx].sum(1)
    def subset(keys):
        use=[TASKS.index(k) for k in keys]
        runs=(sampled[:,use,0]/sampled[:,use,1]).mean(axis=1)
        return dict(tasks=list(keys),delta=mean(groups['all',k]['net']/groups['all',k]['n'] for k in keys),
                    ci=np.quantile(runs,[.025,.975]).tolist())
    return dict(by_domain=summary,common_before={k:dict(v) for k,v in paired.items()},
        all_tasks=subset(TASKS),without_deletion=subset([k for k in TASKS if k!='Del']),
        plain_memory=subset(['ER','Agg','Tr']),changing_memory=subset(['Cas','Abs','Del']))
def metrics():
    archive=read(HERE/'results.json');src=read(HERE/'complete.json')
    assert src['metrics']==sha(HERE/'results.json')
    scores={};cost={};modes={}
    for item in archive['holdout']:
        path=HERE/'hold/trials'/item['key']/'predictions.jsonl.gz'
        assert sha(path)==item['prediction']
        incoming=rows(path);mode=item['cfg']['mode'];modes[mode]=item['key']
        scores[mode]=evaluate('hold',{r['id']:r for r in incoming},detail=True)
        assert scores[mode]['macro']==item['score']['macro']
        keys={r['prompt_id'] for r in incoming}
        cost[mode]=dict(unique=len(keys),logical=len(incoming),**item['score']['cost'])
    result=compare(scores['temporal'],scores['mix'])
    check=archive['deltas'][modes['mix']]
    assert abs(result['all_tasks']['delta']-check['delta'])<1e-12 and np.allclose(result['all_tasks']['ci'],check['ci'])
    out=dict(source=src['metrics'],methods=modes,cost=cost,temporal_vs_mix=result)
    path=HERE/'sensitivity.json'
    if path.exists():assert read(path)==out
    else:save(path,out)
    print('excluding deletion',result['without_deletion'])
    print('common prior',result['common_before'])
    print('by domain',[(k,round(v['macro_a'],4),round(v['macro_b'],4),v['net']) for k,v in result['by_domain'].items()])
    return out
if __name__=='__main__':metrics()
