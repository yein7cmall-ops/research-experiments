from extract import ROOT,stable,get,sha,DATA_HASH,salt
from dense import Dense,digest,users,qtext
from dense_fit import rank_scores
from recall import compile_session,clean,matrix
from packed_turns import reduced,pack,prompt
from qa_run import digest as key
import json,sys,time
from pathlib import Path
def make(src,dest=ROOT):
    import numpy as np
    assert sha(src)==DATA_HASH
    rows=json.loads(src.read_text('utf8'))
    rr=get(dest/'dense_results.json')['rows'];lookup={z['id']:z for z in rr if z['fold']=='test'};assert len(lookup)==350
    qs=sorted([r for r in rows if r['question_id'] in lookup or r['question_id'].endswith('_abs')],key=lambda r:salt(r['question_id']))
    vectors=np.load(dest/'features_bge.npy',allow_pickle=False);indices=get(dest/'feature_keys.json')
    absent=[r for r in qs if r['question_id'].endswith('_abs')]
    missing={}
    for r in absent:
        for s in [qtext(r['question'])]+[t for d in r['haystack_sessions'] for t in users(d)]:
            if digest(s) not in indices:missing[digest(s)]=s
    print('extra vectors',len(missing))
    model=Dense(dest/'encoder');new=model.encode(list(missing.values()))
    for i,k in enumerate(missing):indices[k]=len(vectors)+i
    vectors=np.vstack([vectors,new]);program=get(dest/'hybrid_policy.json')['selected']
    del model
    prompts={};route={}
    for r in qs:
        uid=r['question_id'];q=r['question'];ss=r['haystack_sessions'];dates=r['haystack_dates'];dt=r['question_date']
        enc=vectors[indices[digest(qtext(q))]];scores=[]
        for s in ss:
            hits=vectors[[indices[digest(t)] for t in users(s)]]@enc
            scores.append([round(float(v),7) for v in hits])
        if uid in lookup:
            picks=[k-1 for k in lookup[uid]['arms']['selected']['top5']]
        else:
            docs=[compile_session(clean(s)) for s in ss];ix=sorted(range(len(ss)),key=lambda i:docs[i][-1])
            x=matrix(q,[docs[i] for i in ix])
            picks=[ix[j] for j in rank_scores(x,[max(scores[i]) for i in ix],program)[:5]]
        excerpts={'hybrid':pack(q,ss,dates,picks),'focused':reduced(q,ss,dates,picks,scores)}
        route[uid]=dict(ids=picks,keys={})
        for k,v in excerpts.items():
            body=prompt(q,dt,v);dig=key(body);prompts[dig]=body;route[uid]['keys'][k]=dig
    stable(dest/'qa2_prompts.json',prompts);stable(dest/'qa2_route.json',route)
    stable(dest/'qa2_lock.json',{k:sha(dest/k) for k in ('qa2_plan.json','qa2_prompts.json','qa2_route.json','qa2_inputs.py','qa2_run.py','qa2_score.py','qa_lock.json','dense_results.json','packed_turns.py')})
    print('ready:',len(prompts),'prompts',len(route),'questions',sum((dest/'qa_cache'/(k+'.json')).exists() for k in prompts),'reusable')
if __name__=='__main__':make(Path(sys.argv[1]))
