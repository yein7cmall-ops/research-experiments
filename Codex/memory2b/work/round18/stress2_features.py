"""Fixed public support with independent injected donor pools for each fold."""
import os
os.environ['OMP_NUM_THREADS']='1';os.environ['OPENBLAS_NUM_THREADS']='1';os.environ['MKL_NUM_THREADS']='1'
from pathlib import Path
from extract import ROOT,salt,get,stable,sha,DATA_HASH,emit
from dense import digest,users,qtext
from dense_fit import vectors
from recall import clean,compile_session,matrix
import random,time,sys,json
def make(src,root=ROOT):
    import numpy as np
    assert sha(src)==DATA_HASH
    config=stable(root/'stress2_lock.json',{k:sha(root/k) for k in ('stress2_plan.json','stress2_features.py','stress2_fit.py','stress2_report.py','hybrid_policy.json','ranking.json')})
    rows=sorted([r for r in json.loads(src.read_text('utf8')) if not r['question_id'].endswith('_abs')],key=lambda z:salt(z['question_id']))
    per={};good=set();idx=get(root/'feature_keys.json');enc=np.load(root/'features_bge.npy',allow_pickle=False,mmap_mode='r')
    for x in rows:
        gold=set(x['answer_session_ids'])
        for sid,ss in zip(x['haystack_session_ids'],x['haystack_sessions'],strict=True):
            s=clean(ss);h=digest(s)
            if sid in gold:good.add(h)
            else:per[h]=s
    keys=sorted(set(per)-good,key=lambda h:salt('stresspool/'+h))
    def cache(s):return compile_session(s),[idx[digest(t)] for t in users(s)]
    log={}
    for region,part,offset in [('propose',rows[:80],2500),('select',rows[80:120],5000),('test',rows[120:],7500)]:
        pool=keys[offset:offset+2500];compiled={k:cache(per[k]) for k in pool}
        assert len(compiled)==2500
        samples=[];start=time.perf_counter()
        for j,x in enumerate(part,1):
            ids=x['haystack_session_ids'];q=x['question'];gold=set(x['answer_session_ids']);n=len(ids)
            support=[i for i,s in enumerate(ids) if s in gold]
            ref=x['question_id'];docs=[cache(clean(s)) for s in x['haystack_sessions']];seen={d[0][-1] for d in docs}
            extra=[k for k in pool if k not in seen]
            rng=random.Random(salt('rsi2-fresh/'+ref));rng.shuffle(extra)
            N=1000 if region=='test' else 500
            docs.extend(compiled[k] for k in extra[:N-n]);assert len(docs)==N
            query=enc[idx[digest(qtext(q))]];sim=[round(float(np.max(enc[ii]@query)),7) for _,ii in docs]
            for size in ([500,1000] if N==1000 else [500]):
                ix=sorted(range(size),key=lambda k:docs[k][0][-1])
                a=matrix(q,[docs[i][0] for i in ix])
                v=vectors(a,[sim[i] for i in ix])
                rel=[p for p,i in enumerate(ix) if i in support]
                assert {ids[ix[pos]] for pos in rel}==gold
                # Synthetic noise hashes are not stored as answer keys.
                keydict={sid:l for l,sid in enumerate(sorted(gold))}
                labels={str(pos):keydict[ids[ix[pos]]] for pos in rel}
                samples.append(dict(id=ref,kind=x['question_type'],size=size,rel=labels,fold=region,
                     scores={k:[round(val,8) for val in col] for k,col in v.items()}))
            if j%40==0:print(region,j,round(time.perf_counter()-start,2),flush=True)
        log[region]=emit(root/('s2_'+region+'.json.gz'),samples)
        print(region,'saved',len(samples),flush=True)
    stable(root/'stress2_manifest.json',dict(plan=config,content=log))
if __name__=='__main__':make(Path(sys.argv[1]))
