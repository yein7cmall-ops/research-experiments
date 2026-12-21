"""Refit the actual search algorithms, hiding one whole type from both search and selection."""
from pathlib import Path
from collections import Counter,defaultdict
import gzip,json,hashlib,time,statistics,sys,math,os
from extract import stable,get,sha,load,emit
from learn import optimize
from dense_fit import combine,mix,order,qmetric
from report_recall import measure
HERE=Path(__file__).resolve().parent
def fmt_key(s):return hashlib.sha256(s.encode('utf8')).digest()
def sets(row):
    return set(row['full']+row['user']),{row[b][i] for i in row['gold'] for b in ('full','user')}
def summary(rows):
    alltext=set();support=set();questions=set()
    for row in rows:
        a,b=sets(row)
        alltext.update(a);support.update(b);questions.add(row['qhash'])
    return alltext,support,questions
def clean(row,ref):
    a,b=sets(row)
    return a.isdisjoint(ref[1]) and b.isdisjoint(ref[0]) and row['qhash'] not in ref[2]
def split(rows,kind,seed):
    test=[r for r in rows if r['kind']==kind]
    block=summary(test)
    pool=[r for r in rows if r['kind']!=kind and clean(r,block)]
    pool.sort(key=lambda r:fmt_key('generalize/19/'+str(seed)+'/'+kind+'/'+r['id']))
    train=[dict(x,fold='propose') for x in pool[:80]]
    st=summary(train);dev=[dict(x,fold='select') for x in pool[80:] if clean(x,st)][:40]
    assert len(train)==80 and len(dev)==40 and len({r['id'] for r in train+dev+test})==120+len(test)
    assert all(clean(r,block) and r['kind']!=kind for r in train+dev)
    assert all(clean(r,st) for r in dev)
    return train,dev,test,dict(eligible=len(pool),overlap_background=len(summary(train+dev)[0]&block[0]),
                              shared_support=len(summary(train+dev)[1]&block[0])+len(summary(train+dev)[0]&block[1]))
def lexical(row,w):
    return [sum(a*b for a,b in zip(xx,w,strict=True)) for xx in row['x']]
def vec(row,w):
    x=row['x']
    return dict(base=[z[0] for z in x],lexical=lexical(row,w),dense=row['dense'],
                user=[z[1] for z in x],role=[z[17] for z in x],turn=[z[9] for z in x])
def fit_fusion(tr,va,w):
    # This is the round-18 dense_fit.fit search. Use fold-specific lexical vectors throughout.
    tr=[(r,vec(r,w)) for r in tr];va=[(r,vec(r,w)) for r in va]
    choices=[['lexical']]
    for step in range(3):
        prev=choices[-1];before=qmetric(tr,prev);candidates=[]
        for feat in (['dense'] if step==0 else ['dense','base','lexical','user','turn','role']):
            for offset in (0,4,12,40):
                for weight in range(1,11):
                    recipe=prev+[[feat,offset,weight/10]]
                    candidates.append(dict(q=qmetric(tr,recipe),mix=recipe))
        best=max(candidates,key=lambda item:item['q'])
        if best['q']<=before:break
        choices.append(best['mix'])
    scores=[(qmetric(va,recipe),qmetric(tr,recipe),-i) for i,recipe in enumerate(choices)]
    return choices[-max(scores)[2]]
def fit(tr,va):
    a=optimize(tr,va,True);b=optimize(tr,va,False)
    return dict(w=a['policy'],random=b['policy'],recipe=fit_fusion(tr,va,a['policy']),
          chosen=a['round'],static_chosen=b['round'])
def test_one(x,params):
    v=vec(x,params['w']);r=lexical(x,params['random']);recipe=params['recipe']
    methods=dict(bm25=v['base'],dense=v['dense'],half=combine(v['base'],v['dense'],0,.5),
               lexical=v['lexical'],random=r,hybrid=mix(v,recipe),
               replace_bm=mix(dict(v,lexical=v['base']),recipe),replace_random=mix(dict(v,lexical=r),recipe))
    ranks={k:measure(x,order(z))['worst'] for k,z in methods.items()}
    return dict(id=x['id'],kind=x['kind'],old=x['fold'],ranks=ranks)
def metrics(pred):
    names=list(pred[0]['ranks'])
    out={k:sum(x['ranks'][k]<=5 for x in pred) for k in names}
    diff={}
    for a,b in [('hybrid','bm25'),('hybrid','dense'),('hybrid','half'),('hybrid','replace_bm'),('hybrid','replace_random'),('lexical','random')]:
        win=sum(d['ranks'][a]<=5<d['ranks'][b] for d in pred)
        loss=sum(d['ranks'][b]<=5<d['ranks'][a] for d in pred)
        diff[a+'-'+b]=[win,loss]
        assert win-loss==out[a]-out[b]
    return dict(n=len(pred),counts=out,paired=diff)
def wrote():
    rows=get(HERE/'v2_results.json')['rows']
    groups=defaultdict(dict)
    for r in rows:
        assert r['kind'] not in groups[r['group']]
        groups[r['group']][r['kind']]=r
    assert len(rows)==180 and len(groups)==30 and all(len(g)==6 for g in groups.values())
    result={}
    for arm in ('base','guard','special'):
        details={}
        for k,g in sorted(groups.items()):
            hit={t:int(x['gold']==x[arm]) for t,x in g.items()}
            details[k]=dict(**hit,pair=hit['other_exact']*hit['other_paraphrase'],all=int(all(hit.values())),
                            consistent=int(g['other_exact'][arm]==g['other_paraphrase'][arm]),total=sum(hit.values()))
        counts={k:sum(v[k] for v in details.values()) for k in next(iter(details.values()))}
        counts.update(wrong_write=sum(x[arm]=='WRITE' and x['gold']!='WRITE' for x in rows),
            missed=sum(x[arm]!='WRITE' and x['gold']=='WRITE' for x in rows))
        result[arm]=dict(counts=counts,detail=details)
    return result
def main():
    if not __debug__:raise RuntimeError('Do not run with -O')
    rec=get(HERE/'input_receipt.json')
    for k,v in rec['originals'].items():
        if k.endswith('.py'):assert sha(HERE/k)==v
    assert hashlib.sha256(gzip.decompress((HERE/'features.json.gz').read_bytes())).hexdigest()==rec['data']
    rows=load(HERE/'features.json.gz')
    plan=stable(HERE/'audit_final_lock.json',{p:sha(HERE/p) for p in ['plan.json','audit.py','input_receipt.json','features.json.gz','v2_results.json']})
    kinds=sorted({x['kind'] for x in rows})
    assert len(rows)==470 and len(kinds)==6
    results=[]
    for seed in range(5):
        folds={};allpred=[]
        for kind in kinds:
            train,dev,test,meta=split(rows,kind,seed)
            params=fit(train,dev)
            pred=[test_one(x,params) for x in test]
            folds[kind]=dict(params=params,summary=metrics(pred),block=meta,
               train=[x['id'] for x in train],validation=[x['id'] for x in dev])
            allpred.extend(pred)
            print(seed,kind,meta['eligible'],params['recipe'],folds[kind]['summary']['counts'],flush=True)
        assert len(allpred)==len({x['id'] for x in allpred})==470
        report=dict(seed=seed,folds=folds,primary=metrics(allpred),previous350=metrics([x for x in allpred if x['old']=='test']),rows=allpred)
        stable(HERE/f'repeat{seed}.json',report)
        results.append(report['primary']);print('COMPLETE',seed,report['primary'],flush=True)
    stable(HERE/'result.json',dict(lock=plan,repeat=results,writing=wrote()))
    print('Writing', {a:v['counts'] for a,v in wrote().items()})
if __name__=='__main__':main()
