from dense_fit import readfold,get,stable,sha,ROOT,mix,order,measure
from report_recall import collapse,interval
def main(root=ROOT):
    for k,h in get(root/'dense_lock.json').items():assert sha(root/k)==h
    for k,h in get(root/'hybrid_lock.json').items():assert sha(root/k)==h
    recipes=get(root/'hybrid_policy.json');cache=[]
    for fold in ('propose','select','test'):
        rows=readfold(fold,root)
        for d,v in rows:
            arms={k:measure(d,order(mix(v,recipe))) for k,recipe in recipes.items()}
            z=dict(id=d['id'],kind=d['kind'],n=len(d['age']),total=d['total'],fold=fold,arms=arms,missing=len(d.get('absent',[])))
            cache.append(z)
    test=cache[120:];assert len(test)==350
    eligible={x['id'] for x in get(root/'overlap.json')['rows'] if x['eligible']}
    old={r['id']:r for r in get(root/'recall_results.json')['test']}
    for r in test:assert r['arms']['lexical']==old[r['id']]['arms']['selected']
    kinds={k:collapse([r for r in test if r['kind']==k]) for k in sorted({d['kind'] for d in test})}
    summary=dict(all=collapse(cache),test=collapse(test),clean=collapse([r for r in test if r['id'] in eligible]),kinds=kinds,
                 compare={k:interval(test,k) for k in ('lexical','fixed','dense')},rows=cache)
    stable(root/'dense_results.json',summary)
    print('350',summary['test'],'delta',summary['compare']);print('470',summary['all']['arms']['selected'])
    print('clean',summary['clean']['arms']['selected'])
if __name__=='__main__':main()
