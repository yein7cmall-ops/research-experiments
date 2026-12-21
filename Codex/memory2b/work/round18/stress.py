"""Interference stress test. Preserve the existing sessions, independently add public distractors."""
import os
os.environ['OMP_NUM_THREADS']='1';os.environ['OPENBLAS_NUM_THREADS']='1';os.environ['MKL_NUM_THREADS']='1'
from pathlib import Path
from extract import ROOT,salt,get,stable,sha,DATA_HASH
from dense import digest,users,qtext
from dense_fit import mix,order,vectors
from recall import clean,compile_session,matrix,policy
import sys,json,time,random,statistics
from collections import Counter
def run(src,root=ROOT):
    import numpy as np
    assert sha(src)==DATA_HASH
    source=get(root/'dense_results.json')['rows'][120:]
    lexical=get(root/'recall_results.json')['test']
    assert len(source)==len(lexical)==350
    cfg=get(root/'hybrid_policy.json')['selected']
    lock=stable(root/'stress_lock.json',{n:sha(root/n) for n in ('stress_plan.json','stress.py','dense_lock.json','hybrid_policy.json','ranking.json','dense_results.json')})
    lookup=get(root/'feature_keys.json');enc=np.load(root/'features_bge.npy',allow_pickle=False,mmap_mode='r')
    rows=sorted([r for r in json.loads(src.read_text('utf8')) if not r['question_id'].endswith('_abs')],key=lambda z:salt(z['question_id']))
    distractors={};used=set()
    for r in rows:
        golden=set(r['answer_session_ids'])
        for uid,session in zip(r['haystack_session_ids'],r['haystack_sessions'],strict=True):
            s=clean(session);key=digest(s)
            if uid in golden:used.add(key)
            else:distractors[key]=s
    allkeys=sorted(set(distractors)-used,key=lambda h:salt('stresspool/'+h));keys=allkeys[:2500]
    def doc(s):
        c=compile_session(s);idx=[lookup[digest(t)] for t in users(s)]
        return c,idx
    compiled={k:doc(distractors[k]) for k in keys}
    print('eligible',len(allkeys),'fixed pool',len(compiled),flush=True)
    values=[];beg=time.perf_counter()
    for j,(r,hy,le) in enumerate(zip(rows[120:],source,lexical,strict=True),1):
        uid=r['question_id'];assert uid==hy['id']==le['id']
        tags=r['haystack_session_ids'];gold=set(r['answer_session_ids']);n=len(tags)
        assert n<=100
        full=[doc(clean(s)) for s in r['haystack_sessions']]
        seen={p[0][-1] for p in full}
        orderkeys=[k for k in keys if k not in seen]
        rng=random.Random(salt('stress-order/'+uid));rng.shuffle(orderkeys)
        full.extend(compiled[k] for k in orderkeys[:500-n]);assert len(full)==500
        q=r['question'];query=enc[lookup[digest(qtext(q))]];sim=[]
        for c,idx in full:sim.append(round(float(np.max(enc[idx]@query)),7))
        stats={}
        for size in (n,100,250,500):
            ix=sorted(range(size),key=lambda i:full[i][0][-1])
            features=matrix(q,[full[i][0] for i in ix]);v=vectors(features,[sim[i] for i in ix])
            metrics={}
            for name,formula in [('bm25',['base']),('lexical',['lexical']),('hybrid',cfg)]:
                ranking=order(mix(v,formula));hits={};cost=0
                for pos,k in enumerate(ranking,1):
                    original=ix[k]
                    if original<n and tags[original] in gold:hits.setdefault(tags[original],pos)
                assert len(hits)==len(gold)
                metrics[name]=max(hits.values())
            if size==n:
                assert metrics['hybrid']==hy['arms']['selected']['worst'] and metrics['lexical']==le['arms']['selected']['worst'] and metrics['bm25']==le['arms']['base']['worst'],(uid,metrics)
            stats['original' if size==n else str(size)]=metrics
        values.append(dict(id=uid,n=n,kind=r['question_type'],depth=stats))
        if j%50==0:print(j,'/',len(source),round(time.perf_counter()-beg,2),flush=True)
    def stats(items):
        out={}
        for depth in ('original','100','250','500'):
            out[depth]={}
            for k in ('bm25','lexical','hybrid'):
                z=[r['depth'][depth][k] for r in items]
                out[depth][k]=dict(n=len(z),k5=sum(x<=5 for x in z),k20=sum(x<=20 for x in z),
                        mrr_last=round(statistics.mean(1/x for x in z),6))
        return out
    data=dict(pool=len(keys),candidate_count=len(allkeys),lock=lock,overall=stats(values),
              by_kind={k:stats([r for r in values if r['kind']==k]) for k in sorted({r['kind'] for r in values})},rows=values)
    stable(root/'stress_results.json',data);print(data['overall'])
if __name__=='__main__':run(Path(sys.argv[1]))
