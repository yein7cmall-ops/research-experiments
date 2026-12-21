"""Sensitivity to familiar question strings and shortcuts. No new predictions or selection."""
from .common import *
from .meme_metric import evaluate,get_reference,answer_score,TASKS
from .meme_run import HERE
from collections import Counter,defaultdict
from statistics import mean
import numpy as np
def run():
    dev=get_reference('dev');hold=get_reference('hold')
    assert not {s['episode'] for s in dev}&{s['episode'] for s in hold}
    strings={r['query'] for r in dev}
    first={r['id']:r for r in hold}
    rows_by={};comps={};audit=read(HERE/'results.json')
    for r in audit['holdout']:
        method=r['cfg']['mode'];p=HERE/'hold/trials'/r['key']/'predictions.jsonl.gz';assert sha(p)==r['prediction']
        data={u['id']:u for u in rows(p)}
        rows_by[method]={u['id']:u for u in evaluate('hold',data,True)['details']}
    involved=defaultdict(Counter);episode=defaultdict(Counter);refusal={}
    for i,a in rows_by['temporal'].items():
        m=rows_by['mix'][i];q=first[i]
        assert a['episode']==m['episode'] and q['phase']=='after'
        group='seen' if q['query'] in strings else 'novel'
        for code in [q['task'],'all']:
            involved[group,code].update(n=1,temporal=a['pass_both'],mix=m['pass_both'])
        episode[group,q['episode']].update(n=1,net=a['pass_both']-m['pass_both'])
    for response in ('UNKNOWN','No.','This information was deleted.'):
        results=defaultdict(Counter)
        for i,a in rows_by['temporal'].items():
            q=first[i]
            if q['task'] not in ('Del','Abs','Cas'):continue
            old=first[a['before_id']]
            v=answer_score(q,response,old)
            results[q['task']].update(n=1,accepted=bool(v),given_temporal_prior=bool(v and a['prior']))
        refusal[response]={k:dict(v) for k,v in results.items()}
    comparisons={}
    rng=np.random.default_rng(6712)
    for group in ['novel','seen']:
        z=np.array([[e['n'],e['net']] for (k,uid),e in sorted(episode.items()) if k==group])
        sample=z[rng.integers(0,len(z),size=(5000,len(z)))].sum(1)
        stats={k:dict(n) for (g,k),n in involved.items() if g==group}
        r=stats['all'];comparisons[group]=dict(by_task=stats,n_episodes=len(z),delta=(r['temporal']-r['mix'])/r['n'],
             ci=np.quantile(sample[:,1]/sample[:,0],[.025,.975]).tolist())
        print(group,r,comparisons[group]['delta'],comparisons[group]['ci'],len(z))
    assert sum(a['by_task']['all']['n'] for a in comparisons.values())==545
    result=dict(by_phrase=comparisons,constant_after=refusal,source=sha(HERE/'results.json'))
    file=HERE/'wording.json'
    if file.is_file():assert read(file)==result
    else:save(file,result)
    print('constant UNKNOWN',refusal['UNKNOWN'])
    return result
if __name__=='__main__':run()
