"""Official session-level scoring. No answer generation or model-as-judge."""
from extract import ROOT,load,stable,get,sha,salt
from recall import NAMES,rank
from pathlib import Path
import gzip,hashlib,sys,math,random,statistics
K=(1,3,5,10,20)
def dcg(bits):
    return sum(yes/(1 if i==0 else math.log2(i+1)) for i,yes in enumerate(bits))
def measure(d,order):
    # Follow the official evaluator's unusual equal weights for rank 1 and 2.
    ids=d.get('unique',list(range(len(order))))
    rel=set(d['gold']);gold={ids[g] for g in rel};found=[];seen=set()
    for j,i in enumerate(order,1):
        if i in rel and ids[i] not in seen:found.append(j);seen.add(ids[i])
    worst=max(found,default=99999) if len(found)==d['total'] else 99999
    ideal=dcg([1]*min(5,len(rel)))
    ndcg=dcg([int(i in rel) for i in order[:5]])/ideal if ideal else 0
    return dict(ranks=found,worst=worst,ndcg=round(ndcg,8),chars=[sum(d['chars'][i] for i in order[:k]) for k in K],
                positive5=sum(d['x'][i][0]>0 for i in order[:5]),top5=[d['age'][j]+1 for j in order[:5]])
def evaluate(row,policy):
    n=len(row['x'])
    p={k:rank(row['x'],w) for k,w in policy.items() if k!='features'}
    p['recent']=sorted(range(n),key=lambda i:-row['age'][i])
    return dict(id=row['id'],kind=row['kind'],n=n,fold=row['fold'],total=row['total'],
                gold=[row['age'][i]+1 for i in row['gold']],missing=len(row.get('absent',[])),
                arms={key:measure(row,pred) for key,pred in p.items()})
def collapse(z):
    m=len(z)
    flat={}
    for key in z[0]['arms']:
        v=[x['arms'][key] for x in z]
        flat[key]=dict(ok=[sum(y['worst']<=k for y in v) for k in K],
           any=[sum(bool(y['ranks']) and y['ranks'][0]<=k for y in v) for k in K],
           ndcg5=round(statistics.mean(y['ndcg'] for y in v),6),
           chars=[round(statistics.mean(y['chars'][i] for y in v)) for i in range(len(K))],
           zero_padding=sum(y['positive5']<5 for y in v))
    return dict(n=m,mean_records=round(statistics.mean(y['n'] for y in z),1),
        ceiling=[sum(y['total']<=k and not y['missing'] for y in z) for k in K],arms=flat)
def interval(rows,base='base',after='selected',k=5):
    delta=[int(y['arms'][after]['worst']<=k)-int(y['arms'][base]['worst']<=k) for y in rows]
    rng=random.Random(20261215);n=len(rows)
    vals=sorted(sum(rng.choices(delta,k=n))*100/n for i in range(10000))
    a,b=delta.count(1),delta.count(-1)
    p=min(1,2*sum(math.comb(a+b,i) for i in range(min(a,b)+1))/2**(a+b))
    return dict(win=a,loss=b,points=round(100*sum(delta)/n,3),low=round(vals[249],3),high=round(vals[9749],3),mcnemar_p=round(p,8))
def main(root=ROOT):
    manifest=get(root/'retrieval_manifest.json')
    for f,h in get(root/'ranking_lock.json').items():assert sha(root/f)==h,f
    assert manifest['features']==NAMES and manifest['scorer']==sha(root/'recall.py')
    policy=get(root/'ranking.json')
    allrows=[]
    for fold in ('propose','select','test'):
        p=root/(fold+'.json.gz')
        assert hashlib.sha256(gzip.decompress(p.read_bytes())).hexdigest()==manifest['checks'][fold]
        allrows.extend(evaluate(d,policy) for d in load(p))
    assert len({r['id'] for r in allrows})==470 and allrows==sorted(allrows,key=lambda row:salt(row['id']))
    test=allrows[120:];assert len(test)==350 and all(z['fold']=='test' for z in test)
    sets={k:collapse([x for x in allrows if x['fold']==k]) for k in ('propose','select','test')}
    sets['all']=collapse(allrows)
    kinds={k:collapse([x for x in test if x['kind']==k]) for k in sorted({x['kind'] for x in test})}
    depth={str(k):collapse([x for x in test if x['total']==k]) for k in sorted({x['total'] for x in test})}
    comp={k:interval(test,k) for k in ('base','static','fixed')}
    report=dict(k=list(K),sets=sets,kinds=kinds,depth=depth,comparisons=comp,test=test)
    stable(root/'recall_results.json',report)
    stable(root/'recall_dev_results.json',allrows[:120])
    print('TEST',sets['test']);print('DELTA',comp)
    for k,x in kinds.items():print(k,x['n'],x['arms']['base']['ok'][2],x['arms']['selected']['ok'][2])
    print('ALL',sets['all'])
    return report
if __name__=='__main__':main(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT)
